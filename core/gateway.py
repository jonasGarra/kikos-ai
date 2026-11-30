"""Cliente asíncrono multi-proveedor compatible con OpenAI Chat Completions.

Soporta:
  - OmniRoute, OpenRouter (:free), Groq, Google Gemini, Cerebras y Ollama local
  - Streaming SSE en tiempo real (`stream_complete`)
  - Function / Tool Calling (`tools` + `tool_calls`)
  - Redacción automática de secretos (DLP) antes de cualquier envío externo
"""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from typing import AsyncIterator, Dict, List, Optional, Tuple

import httpx

from core.security import SecretRedactor
from router.model_registry import ModelTarget

log = logging.getLogger("kikos.gateway")

USER_MESSAGES = {
    "gateway_down": "No se puede conectar con los proveedores de modelos. Comprueba OmniRoute o tu conexión.",
    "timeout": "El modelo ha tardado demasiado en responder. Inténtalo de nuevo o prueba el modo Rápido.",
    "provider_auth": "El proveedor rechazó la API key. Revisa tu archivo .env.",
    "rate_limited": "Se alcanzó el límite gratuito del proveedor. Kikos rotará automáticamente al siguiente modelo disponible.",
    "model_unavailable": "El modelo seleccionado no está disponible ahora mismo.",
    "provider_error": "El proveedor devolvió un error temporal. Inténtalo de nuevo en unos segundos.",
    "invalid_response": "El modelo devolvió una respuesta vacía o no interpretable.",
    "too_long": "La conversación o los archivos son demasiado largos para este modelo.",
    "bad_request": "El modelo rechazó la petición.",
    "no_models": "No hay ningún modelo gratuito configurado o accesible. Levanta OmniRoute o añade una API key gratuita (OPENROUTER_API_KEY, GROQ_API_KEY o GEMINI_API_KEY) en .env.",
}


class GatewayError(Exception):
    """Fallo al pedir una respuesta. `fatal` = no tiene sentido probar otro modelo."""

    def __init__(self, code: str, detail: str = "", fatal: bool = False):
        super().__init__(code + ": " + detail)
        self.code = code
        self.detail = detail
        self.fatal = fatal

    @property
    def user_message(self) -> str:
        return USER_MESSAGES.get(self.code, USER_MESSAGES["provider_error"])


@dataclass
class CompletionResult:
    content: str = ""
    tool_calls: List[dict] = field(default_factory=list)
    redactions: int = 0


class Gateway:
    def __init__(self, url: str, api_key: str = "", connect_timeout: float = 5, read_timeout: float = 90):
        self.url = url
        self.api_key = api_key
        self.connect_timeout = connect_timeout
        self.read_timeout = read_timeout

    @staticmethod
    def _headers_for(target: ModelTarget) -> dict:
        headers = {"Content-Type": "application/json"}
        if target.api_key:
            headers["Authorization"] = f"Bearer {target.api_key}"
        if target.extra_headers:
            headers.update(target.extra_headers)
        return headers

    def _default_target(self, model: str) -> ModelTarget:
        return ModelTarget(
            uid=f"omniroute:{model}",
            provider="omniroute",
            model_id=model,
            display_name=model,
            chat_url=self.url,
            api_key=self.api_key,
            is_local=True,
        )

    @staticmethod
    def _error_from_status(status: int, body: str) -> GatewayError:
        snippet = (body or "")[:500]
        if status in (401, 403):
            return GatewayError("provider_auth", f"HTTP {status} {snippet}")
        if status == 404:
            return GatewayError("model_unavailable", f"HTTP 404 {snippet}")
        if status == 413:
            return GatewayError("too_long", f"HTTP 413 {snippet}", fatal=True)
        if status == 429:
            return GatewayError("rate_limited", f"HTTP 429 {snippet}")
        if status >= 500:
            return GatewayError("provider_error", f"HTTP {status} {snippet}")
        lowered = snippet.lower()
        if "tool" in lowered and ("not support" in lowered or "unsupported" in lowered):
            return GatewayError("tools_unsupported", f"HTTP {status} {snippet}")
        if "model" in lowered or "combo" in lowered:
            return GatewayError("model_unavailable", f"HTTP {status} {snippet}")
        if "context" in lowered or "too long" in lowered or "maximum context" in lowered:
            return GatewayError("too_long", f"HTTP {status} {snippet}")
        return GatewayError("bad_request", f"HTTP {status} {snippet}")

    async def complete_async(
        self,
        target: ModelTarget,
        messages: List[dict],
        read_timeout: Optional[float] = None,
        tools: Optional[List[dict]] = None,
    ) -> CompletionResult:
        safe_messages, redactions = SecretRedactor.redact_messages(messages)
        if redactions:
            log.warning("DLP: se enmascararon %d secreto(s) antes de enviar a %s", redactions, target.uid)

        payload: Dict[str, object] = {"model": target.model_id, "messages": safe_messages}
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"

        timeout = httpx.Timeout(
            connect=self.connect_timeout,
            read=read_timeout or self.read_timeout,
            write=15.0,
            pool=5.0,
        )
        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                response = await client.post(target.chat_url, json=payload, headers=self._headers_for(target))
        except (httpx.ConnectTimeout, httpx.ConnectError) as exc:
            raise GatewayError("gateway_down", str(exc))
        except httpx.TimeoutException as exc:
            raise GatewayError("timeout", str(exc))
        except httpx.HTTPError as exc:
            raise GatewayError("provider_error", str(exc))

        if response.status_code != 200:
            err = self._error_from_status(response.status_code, response.text)
            # Si el proveedor concreto no soporta `tools`, reintentamos sin herramientas nativas
            if err.code == "tools_unsupported" and tools:
                return await self.complete_async(target, messages, read_timeout=read_timeout, tools=None)
            raise err

        try:
            data = response.json()
            msg = data["choices"][0]["message"]
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise GatewayError("invalid_response", "respuesta sin 'choices': " + repr(exc))

        content = msg.get("content") or ""
        if isinstance(content, list):
            content = "".join(p.get("text", "") for p in content if isinstance(p, dict))
        tool_calls = msg.get("tool_calls") or []

        if not content.strip() and not tool_calls:
            raise GatewayError("invalid_response", "contenido vacío")

        return CompletionResult(content=content, tool_calls=tool_calls, redactions=redactions)

    async def stream_complete(
        self,
        target: ModelTarget,
        messages: List[dict],
        read_timeout: Optional[float] = None,
        tools: Optional[List[dict]] = None,
    ) -> AsyncIterator[dict]:
        """Streaming SSE: emite {'type': 'redaction'|'token'|'done', ...}."""
        safe_messages, redactions = SecretRedactor.redact_messages(messages)
        if redactions:
            log.warning("DLP: se enmascararon %d secreto(s) antes de enviar a %s", redactions, target.uid)
            yield {"type": "redaction", "count": redactions}

        payload: Dict[str, object] = {
            "model": target.model_id,
            "messages": safe_messages,
            "stream": True,
        }
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"

        timeout = httpx.Timeout(
            connect=self.connect_timeout,
            read=read_timeout or self.read_timeout,
            write=15.0,
            pool=5.0,
        )

        full_text: List[str] = []
        tool_call_chunks: Dict[int, dict] = {}

        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                async with client.stream(
                    "POST", target.chat_url, json=payload, headers=self._headers_for(target)
                ) as response:
                    if response.status_code != 200:
                        raw_err = (await response.aread()).decode("utf-8", errors="replace")
                        err = self._error_from_status(response.status_code, raw_err)
                        if err.code == "tools_unsupported" and tools:
                            async for ev in self.stream_complete(target, messages, read_timeout=read_timeout, tools=None):
                                yield ev
                            return
                        raise err

                    content_type = response.headers.get("content-type", "").lower()
                    # Algunos proveedores devuelven JSON completo aunque se pida stream
                    if "application/json" in content_type:
                        data = json.loads((await response.aread()).decode("utf-8", errors="replace"))
                        msg = data["choices"][0]["message"]
                        text = msg.get("content") or ""
                        if isinstance(text, list):
                            text = "".join(p.get("text", "") for p in text if isinstance(p, dict))
                        if text:
                            yield {"type": "token", "text": text}
                        yield {
                            "type": "done",
                            "content": text,
                            "tool_calls": msg.get("tool_calls") or [],
                            "redactions": redactions,
                        }
                        return

                    async for line in response.aiter_lines():
                        if not line or not line.startswith("data:"):
                            continue
                        data_str = line[5:].strip()
                        if data_str == "[DONE]":
                            break
                        try:
                            chunk = json.loads(data_str)
                        except ValueError:
                            continue
                        choices = chunk.get("choices") or []
                        if not choices:
                            continue
                        delta = choices[0].get("delta") or {}
                        token_piece = delta.get("content")
                        if token_piece:
                            full_text.append(token_piece)
                            yield {"type": "token", "text": token_piece}

                        for tc in delta.get("tool_calls") or []:
                            idx = int(tc.get("index", 0))
                            acc = tool_call_chunks.setdefault(
                                idx,
                                {"id": tc.get("id") or f"call_{idx}", "type": "function", "function": {"name": "", "arguments": ""}},
                            )
                            if tc.get("id"):
                                acc["id"] = tc["id"]
                            fn = tc.get("function") or {}
                            if fn.get("name"):
                                acc["function"]["name"] += fn["name"]
                            if fn.get("arguments"):
                                acc["function"]["arguments"] += fn["arguments"]
        except (httpx.ConnectTimeout, httpx.ConnectError) as exc:
            raise GatewayError("gateway_down", str(exc))
        except httpx.TimeoutException as exc:
            raise GatewayError("timeout", str(exc))
        except GatewayError:
            raise
        except httpx.HTTPError as exc:
            raise GatewayError("provider_error", str(exc))

        joined = "".join(full_text)
        assembled_tools = [tool_call_chunks[i] for i in sorted(tool_call_chunks)]
        if not joined.strip() and not assembled_tools:
            raise GatewayError("invalid_response", "contenido vacío")

        yield {
            "type": "done",
            "content": joined,
            "tool_calls": assembled_tools,
            "redactions": redactions,
        }
