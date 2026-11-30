"""Orquestador asíncrono de Kikos AI: Smart Router + Pool de modelos gratis + Agente con herramientas."""
from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass, field
from typing import AsyncIterator, List, Optional

from core.agent_tools import (
    AGENT_SYSTEM_ADDENDUM,
    AgentToolchain,
    PendingApproval,
    parse_fallback_tool_call,
)
from core.gateway import Gateway, GatewayError, USER_MESSAGES
from router.model_registry import ModelRegistry, ModelTarget
from router.smart_router import SmartRouter

log = logging.getLogger("kikos.orchestrator")

MAX_AGENT_STEPS = 5

_ERROR_PRIORITY = [
    "no_models", "gateway_down", "provider_auth", "rate_limited", "too_long", "timeout",
    "model_unavailable", "invalid_response", "bad_request", "provider_error",
]


@dataclass
class Generation:
    reply: str
    model: str
    provider: str
    task: str
    confidence: float
    mode: str
    latency_ms: int
    fallback: bool
    attempts: List[dict] = field(default_factory=list)
    scores: dict = field(default_factory=dict)
    tool_events: List[dict] = field(default_factory=list)
    approvals: List[dict] = field(default_factory=list)
    redactions: int = 0


class AllModelsFailed(Exception):
    def __init__(self, code: str, attempts: List[dict]):
        super().__init__(code)
        self.code = code
        self.attempts = attempts

    @property
    def user_message(self) -> str:
        text = USER_MESSAGES.get(self.code, USER_MESSAGES["provider_error"])
        tried = len(self.attempts)
        if tried > 1:
            text += f" (Se probaron {tried} modelos gratuitos.)"
        return text


class Orchestrator:
    def __init__(
        self,
        router: SmartRouter,
        gateway: Gateway,
        registry: ModelRegistry,
        agent: Optional[AgentToolchain] = None,
        total_timeout: float = 150,
    ):
        self.router = router
        self.gateway = gateway
        self.registry = registry
        self.agent = agent
        self.total_timeout = total_timeout

    async def _pick_chain(
        self,
        classify_text: str,
        mode: str,
        has_image: bool,
        input_length: int,
        previous_task: Optional[str],
        has_attachments: bool,
        preferred_model: Optional[str],
    ):
        await self.registry.ensure_fresh()
        decision = self.router.plan(
            classify_text,
            mode=mode,
            input_length=input_length,
            has_image=has_image,
            previous_task=previous_task,
            has_attachments=has_attachments,
        )
        long_context = input_length > self.router.long_context_chars
        targets = self.registry.select_chain(
            task=decision.task,
            mode=decision.mode,
            has_image=has_image,
            long_context=long_context,
            preferred_model=preferred_model,
            legacy_combos=decision.chain,
        )
        return decision, targets

    async def stream_generate(
        self,
        classify_text: str,
        messages: List[dict],
        mode: str,
        username: str = "admin",
        has_image: bool = False,
        input_length: int = 0,
        previous_task: Optional[str] = None,
        has_attachments: bool = False,
        preferred_model: Optional[str] = None,
        agent_mode: bool = False,
    ) -> AsyncIterator[dict]:
        """Genera una respuesta con streaming SSE, fallback entre modelos gratis y bucle de agente."""
        decision, targets = await self._pick_chain(
            classify_text, mode, has_image, input_length, previous_task, has_attachments, preferred_model
        )
        if not targets:
            raise AllModelsFailed("no_models", [])

        started = time.monotonic()
        deadline = started + self.total_timeout
        use_agent = bool(agent_mode and self.agent is not None)
        tools_schema = self.agent.available_schemas() if use_agent and self.agent else None

        working_messages = [dict(m) for m in messages]
        if use_agent and working_messages and working_messages[0].get("role") == "system":
            working_messages[0] = {
                "role": "system",
                "content": str(working_messages[0].get("content") or "") + AGENT_SYSTEM_ADDENDUM,
            }

        attempts: List[dict] = []
        errors: List[GatewayError] = []
        tool_events: List[dict] = []
        approvals: List[dict] = []
        total_redactions = 0
        chosen_target: Optional[ModelTarget] = None

        async def call_with_fallback(step_messages: List[dict], allow_stream_tokens: bool, step_tools: Optional[List[dict]]):
            nonlocal chosen_target, total_redactions
            # Si ya elegimos un modelo que funcionó en un paso previo del agente, lo ponemos primero
            ordered = list(targets)
            if chosen_target and chosen_target in ordered:
                ordered.remove(chosen_target)
                ordered.insert(0, chosen_target)

            for target in ordered:
                remaining = deadline - time.monotonic()
                if attempts and remaining <= 1:
                    break
                step_start = time.monotonic()
                yield {"type": "route", "model": target.uid, "display_name": target.display_name, "provider": target.provider, "task": decision.task, "mode": decision.mode}
                try:
                    if allow_stream_tokens:
                        final_content = ""
                        final_tool_calls: List[dict] = []
                        async for ev in self.gateway.stream_complete(
                            target, step_messages, read_timeout=max(remaining, 2), tools=step_tools
                        ):
                            if ev["type"] == "redaction":
                                total_redactions += ev["count"]
                                yield ev
                            elif ev["type"] == "token":
                                yield ev
                            elif ev["type"] == "done":
                                final_content = ev["content"]
                                final_tool_calls = ev["tool_calls"]
                        elapsed = int((time.monotonic() - step_start) * 1000)
                        self.registry.record_success(target.uid, elapsed)
                        attempts.append({"model": target.uid, "provider": target.provider, "ok": True, "latency_ms": elapsed})
                        chosen_target = target
                        yield {"type": "_step_done", "content": final_content, "tool_calls": final_tool_calls}
                        return
                    else:
                        res = await self.gateway.complete_async(
                            target, step_messages, read_timeout=max(remaining, 2), tools=step_tools
                        )
                        if res.redactions:
                            total_redactions += res.redactions
                            yield {"type": "redaction", "count": res.redactions}
                        elapsed = int((time.monotonic() - step_start) * 1000)
                        self.registry.record_success(target.uid, elapsed)
                        attempts.append({"model": target.uid, "provider": target.provider, "ok": True, "latency_ms": elapsed})
                        chosen_target = target
                        yield {"type": "_step_done", "content": res.content, "tool_calls": res.tool_calls}
                        return
                except GatewayError as exc:
                    log.warning("Fallo en '%s': %s (%s)", target.uid, exc.code, exc.detail[:160])
                    self.registry.record_failure(target.uid, exc.code)
                    attempts.append({"model": target.uid, "provider": target.provider, "ok": False, "error": exc.code})
                    errors.append(exc)
                    if exc.fatal:
                        break
                    continue

            codes = {e.code for e in errors} or {"timeout"}
            code = next((c for c in _ERROR_PRIORITY if c in codes), "provider_error")
            raise AllModelsFailed(code, attempts)

        # ---------- Modo sin agente: streaming directo de tokens ----------
        if not use_agent:
            final_reply = ""
            async for ev in call_with_fallback(working_messages, allow_stream_tokens=True, step_tools=None):
                if ev["type"] == "_step_done":
                    final_reply = ev["content"]
                else:
                    yield ev
            assert chosen_target is not None
            gen = Generation(
                reply=final_reply,
                model=chosen_target.uid,
                provider=chosen_target.provider,
                task=decision.task,
                confidence=decision.confidence,
                mode=decision.mode,
                latency_ms=int((time.monotonic() - started) * 1000),
                fallback=any(not a["ok"] for a in attempts),
                attempts=attempts,
                scores=decision.scores,
                redactions=total_redactions,
            )
            yield {"type": "generation", "generation": gen}
            return

        # ---------- Modo Agente (estilo Claude Code / Antigravity) ----------
        assert self.agent is not None
        final_reply = ""
        for step in range(MAX_AGENT_STEPS):
            is_last_step = step == MAX_AGENT_STEPS - 1
            step_content = ""
            step_tool_calls: List[dict] = []

            async for ev in call_with_fallback(
                working_messages,
                allow_stream_tokens=is_last_step,
                step_tools=None if is_last_step else tools_schema,
            ):
                if ev["type"] == "_step_done":
                    step_content = ev["content"]
                    step_tool_calls = ev["tool_calls"]
                else:
                    yield ev

            # Soporte fallback si el modelo devolvió ```kikos-tool {...}``` en texto plano
            if not step_tool_calls and not is_last_step:
                fb = parse_fallback_tool_call(step_content)
                if fb is not None:
                    fb_name, fb_args = fb
                    step_tool_calls = [
                        {
                            "id": f"fb_call_{step}",
                            "type": "function",
                            "function": {"name": fb_name, "arguments": json.dumps(fb_args, ensure_ascii=False)},
                        }
                    ]

            if not step_tool_calls:
                final_reply = step_content
                if not is_last_step and final_reply:
                    # Emitimos la respuesta final en bloques pequeños para una experiencia fluida
                    yield {"type": "token", "text": final_reply}
                break

            # Añadimos el mensaje del asistente que solicitó herramientas
            working_messages.append(
                {
                    "role": "assistant",
                    "content": step_content or "",
                    "tool_calls": step_tool_calls,
                }
            )

            had_approval = False
            for tc in step_tool_calls:
                fn = tc.get("function") or {}
                t_name = str(fn.get("name") or "")
                raw_args = fn.get("arguments") or "{}"
                try:
                    t_args = json.loads(raw_args) if isinstance(raw_args, str) else (raw_args or {})
                except ValueError:
                    t_args = {}

                yield {"type": "tool_start", "tool": t_name, "args": t_args}
                result_obj, pending_approval = self.agent.execute_tool(username, t_name, t_args)
                if result_obj.get("redactions"):
                    total_redactions += int(result_obj["redactions"])
                    yield {"type": "redaction", "count": int(result_obj["redactions"])}

                t_summary = {
                    "tool": t_name,
                    "args": t_args,
                    "status": result_obj.get("status", "ok"),
                    "summary": result_obj.get("summary") or result_obj.get("path") or result_obj.get("error") or "ok",
                }
                tool_events.append(t_summary)
                yield {"type": "tool_result", **t_summary}

                if isinstance(pending_approval, PendingApproval):
                    had_approval = True
                    ap_dict = pending_approval.to_public_dict()
                    approvals.append(ap_dict)
                    yield {"type": "approval_required", "approval": ap_dict}

                working_messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": tc.get("id") or f"call_{step}",
                        "name": t_name,
                        "content": json.dumps(result_obj, ensure_ascii=False)[:14000],
                    }
                )

            if had_approval:
                # Dejamos que el modelo redacte una explicación clara y espere a que el usuario apruebe
                working_messages.append(
                    {
                        "role": "user",
                        "content": (
                            "Se ha creado una solicitud de aprobación pendiente en la interfaz del usuario. "
                            "Explica brevemente qué cambio o comando propones y espera a que el usuario lo apruebe o rechace."
                        ),
                    }
                )
                async for ev in call_with_fallback(working_messages, allow_stream_tokens=True, step_tools=None):
                    if ev["type"] == "_step_done":
                        final_reply = ev["content"]
                    else:
                        yield ev
                break

        assert chosen_target is not None
        gen = Generation(
            reply=final_reply,
            model=chosen_target.uid,
            provider=chosen_target.provider,
            task=decision.task,
            confidence=decision.confidence,
            mode=decision.mode,
            latency_ms=int((time.monotonic() - started) * 1000),
            fallback=any(not a["ok"] for a in attempts),
            attempts=attempts,
            scores=decision.scores,
            tool_events=tool_events,
            approvals=approvals,
            redactions=total_redactions,
        )
        yield {"type": "generation", "generation": gen}

    async def generate_async(
        self,
        classify_text: str,
        messages: List[dict],
        mode: str,
        username: str = "admin",
        has_image: bool = False,
        input_length: int = 0,
        previous_task: Optional[str] = None,
        has_attachments: bool = False,
        preferred_model: Optional[str] = None,
        agent_mode: bool = False,
    ) -> Generation:
        result: Optional[Generation] = None
        async for ev in self.stream_generate(
            classify_text=classify_text,
            messages=messages,
            mode=mode,
            username=username,
            has_image=has_image,
            input_length=input_length,
            previous_task=previous_task,
            has_attachments=has_attachments,
            preferred_model=preferred_model,
            agent_mode=agent_mode,
        ):
            if ev["type"] == "generation":
                result = ev["generation"]
        if result is None:
            raise AllModelsFailed("invalid_response", [])
        return result
