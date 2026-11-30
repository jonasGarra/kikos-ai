"""Registro híbrido y auto-descubrimiento de modelos gratuitos para Kikos AI.

Descubre modelos disponibles automáticamente en:
  1. OmniRoute (si está levantado en local/Docker)
  2. OpenRouter (:free / coste 0, si OPENROUTER_API_KEY está configurada)
  3. Groq (tier gratuito ultrarrápido, si GROQ_API_KEY está configurada)
  4. Google Gemini OpenAI-compatible (tier gratuito, si GEMINI_API_KEY está configurada)
  5. Cerebras (tier gratuito, si CEREBRAS_API_KEY está configurada)
  6. Ollama local (si responde en OLLAMA_URL)

Incluye Circuit Breaker por modelo: si un modelo gratis devuelve 429/5xx, entra en
cooldown automático y el orquestador rota al siguiente modelo sano.
"""
from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Set

import httpx

from core.config import Settings

log = logging.getLogger("kikos.registry")

DISCOVERY_TTL_SECONDS = 300

_AUDIO_OR_EMBED_KEYWORDS = (
    "whisper", "tts", "embed", "embedding", "moderation", "guard", "rerank", "dall-e", "imagen", "veo", "aqa",
)


@dataclass
class ModelTarget:
    uid: str                            # ej. "groq:llama-3.3-70b-versatile"
    provider: str                       # "omniroute" | "openrouter" | "groq" | "gemini" | "cerebras" | "ollama"
    model_id: str                       # ID exacto que espera el endpoint
    display_name: str
    chat_url: str
    api_key: str = ""
    extra_headers: Dict[str, str] = field(default_factory=dict)
    capabilities: Set[str] = field(default_factory=lambda: {"general"})
    context_length: int = 32768
    priority: int = 50                  # mayor = mejor calidad/preferencia
    is_free: bool = True
    is_local: bool = False
    # Estado de salud (Circuit Breaker)
    fail_count: int = 0
    cooldown_until: float = 0.0
    last_error: str = ""
    avg_latency_ms: Optional[int] = None

    def is_healthy(self, now: Optional[float] = None) -> bool:
        now = time.monotonic() if now is None else now
        return now >= self.cooldown_until

    def cooldown_remaining(self, now: Optional[float] = None) -> int:
        now = time.monotonic() if now is None else now
        return max(0, int(self.cooldown_until - now))

    def to_public_dict(self) -> dict:
        now = time.monotonic()
        return {
            "id": self.uid,
            "provider": self.provider,
            "model_id": self.model_id,
            "name": self.display_name,
            "capabilities": sorted(self.capabilities),
            "context_length": self.context_length,
            "priority": self.priority,
            "is_free": self.is_free,
            "is_local": self.is_local,
            "healthy": self.is_healthy(now),
            "cooldown_seconds": self.cooldown_remaining(now),
            "fail_count": self.fail_count,
            "last_error": self.last_error,
            "avg_latency_ms": self.avg_latency_ms,
        }


def _infer_capabilities(model_id: str, provider: str, ctx_len: int = 32768) -> tuple[Set[str], int]:
    """Clasifica automáticamente capacidades y prioridad de un modelo según su identificador."""
    m = model_id.lower()
    caps: Set[str] = {"general", "tools"}
    priority = 50

    if provider == "omniroute":
        # Los combos de OmniRoute llevan el nombre explícito de la especialidad
        for known in ("coding", "reasoning", "research", "documents", "vision", "writing",
                      "translation", "data", "creative", "long-context", "fast", "premium", "general"):
            if known in m:
                caps.add(known.replace("-", "_"))
        priority = 72
        if "premium" in m:
            priority = 85
        elif "fast" in m:
            priority = 65
        return caps, priority

    # Clasificación por familia de modelo
    if any(k in m for k in ("coder", "codestral", "devstral", "qwen3-coder", "deepseek-v3", "sonnet", "gpt-oss")):
        caps.add("coding")
        priority += 16
    if any(k in m for k in ("r1", "qwq", "thinking", "reason", "o1", "o3", "2.5-pro", "2.5-flash", "deepseek-r1")):
        caps.add("reasoning")
        priority += 18
    if any(k in m for k in ("flash", "mini", "8b", "7b", "9b", "instant", "lite", "nano", "haiku", "gemma-2-9b", "gemma-3-12b")):
        caps.add("fast")
        priority += 5
    if any(k in m for k in ("70b", "72b", "120b", "405b", "235b", "pro", "v3", "r1", "llama-4", "maverick", "scout")):
        caps.update({"coding", "reasoning", "writing", "research"})
        priority += 20
    if any(k in m for k in ("vision", "vl", "gemini-", "llama-4", "gemma-3", "pixtral", "4o")):
        caps.add("vision")
    if ctx_len >= 65536 or "gemini-" in m or "qwen" in m or "llama-4" in m:
        caps.add("long_context")

    # Bonus por baja latencia de proveedores rápidos
    if provider in ("groq", "cerebras"):
        caps.add("fast")
        priority += 8
    elif provider == "gemini":
        priority += 12
    elif provider == "ollama":
        priority += 2

    return caps, priority


def _is_chat_model(model_id: str) -> bool:
    low = model_id.lower()
    return not any(bad in low for bad in _AUDIO_OR_EMBED_KEYWORDS)


def _is_openrouter_free(item: dict) -> bool:
    mid = str(item.get("id", ""))
    if mid.endswith(":free"):
        return True
    pricing = item.get("pricing") or {}
    try:
        p_in = float(pricing.get("prompt", "1"))
        p_out = float(pricing.get("completion", "1"))
        return p_in == 0.0 and p_out == 0.0
    except (TypeError, ValueError):
        return False


class ModelRegistry:
    """Mantiene el pool dinámico de modelos gratuitos descubiertos y su salud."""

    def __init__(self, settings: Settings, ttl_seconds: int = DISCOVERY_TTL_SECONDS):
        self.settings = settings
        self.ttl_seconds = ttl_seconds
        self._targets: Dict[str, ModelTarget] = {}
        self._provider_status: Dict[str, dict] = {}
        self._last_refresh: float = 0.0
        self._lock = asyncio.Lock()

    def _merge_targets(self, discovered: List[ModelTarget]) -> None:
        """Actualiza el catálogo preservando el estado del Circuit Breaker de modelos existentes."""
        new_map: Dict[str, ModelTarget] = {}
        for t in discovered:
            prev = self._targets.get(t.uid)
            if prev is not None:
                t.fail_count = prev.fail_count
                t.cooldown_until = prev.cooldown_until
                t.last_error = prev.last_error
                t.avg_latency_ms = prev.avg_latency_ms
            new_map[t.uid] = t
        self._targets = new_map

    async def ensure_fresh(self, force: bool = False) -> None:
        now = time.monotonic()
        if not force and self._targets and (now - self._last_refresh) < self.ttl_seconds:
            return
        async with self._lock:
            now = time.monotonic()
            if not force and self._targets and (now - self._last_refresh) < self.ttl_seconds:
                return
            await self._discover_all()
            self._last_refresh = time.monotonic()

    async def _discover_all(self) -> None:
        timeout = httpx.Timeout(connect=3.0, read=6.0, write=4.0, pool=4.0)
        async with httpx.AsyncClient(timeout=timeout) as client:
            tasks = [
                self._discover_omniroute(client),
                self._discover_openrouter(client),
                self._discover_groq(client),
                self._discover_gemini(client),
                self._discover_cerebras(client),
                self._discover_ollama(client),
            ]
            results = await asyncio.gather(*tasks, return_exceptions=True)

        discovered: List[ModelTarget] = []
        for res in results:
            if isinstance(res, list):
                discovered.extend(res)
        self._merge_targets(discovered)
        log.info(
            "Auto-descubrimiento completado: %d modelos gratuitos activos (%s)",
            len(self._targets),
            {k: v.get("count", 0) for k, v in self._provider_status.items()},
        )

    async def _discover_omniroute(self, client: httpx.AsyncClient) -> List[ModelTarget]:
        chat_url = self.settings.gateway_url
        if not chat_url:
            self._provider_status["omniroute"] = {"configured": False, "reachable": False, "count": 0}
            return []
        models_url = chat_url.replace("/chat/completions", "/models")
        headers = {}
        if self.settings.gateway_api_key:
            headers["Authorization"] = f"Bearer {self.settings.gateway_api_key}"
        try:
            resp = await client.get(models_url, headers=headers)
            if resp.status_code != 200:
                self._provider_status["omniroute"] = {
                    "configured": True, "reachable": True, "count": 0, "error": f"HTTP {resp.status_code}"
                }
                return []
            items = resp.json().get("data", [])
            targets: List[ModelTarget] = []
            for item in items:
                mid = item.get("id")
                if not mid:
                    continue
                caps, prio = _infer_capabilities(mid, "omniroute")
                targets.append(
                    ModelTarget(
                        uid=f"omniroute:{mid}",
                        provider="omniroute",
                        model_id=mid,
                        display_name=f"OmniRoute · {mid}",
                        chat_url=chat_url,
                        api_key=self.settings.gateway_api_key,
                        capabilities=caps,
                        priority=prio,
                        is_free=True,
                        is_local=True,
                    )
                )
            self._provider_status["omniroute"] = {"configured": True, "reachable": True, "count": len(targets)}
            return targets
        except Exception as exc:
            self._provider_status["omniroute"] = {"configured": True, "reachable": False, "count": 0, "error": str(exc)[:120]}
            return []

    async def _discover_openrouter(self, client: httpx.AsyncClient) -> List[ModelTarget]:
        api_key = self.settings.openrouter_api_key
        if not api_key:
            self._provider_status["openrouter"] = {"configured": False, "reachable": False, "count": 0}
            return []
        try:
            resp = await client.get(
                "https://openrouter.ai/api/v1/models",
                headers={"Authorization": f"Bearer {api_key}"},
            )
            if resp.status_code != 200:
                self._provider_status["openrouter"] = {
                    "configured": True, "reachable": False, "count": 0, "error": f"HTTP {resp.status_code}"
                }
                return []
            items = resp.json().get("data", [])
            targets: List[ModelTarget] = []
            for item in items:
                mid = str(item.get("id", ""))
                if not mid or not _is_openrouter_free(item) or not _is_chat_model(mid):
                    continue
                ctx = int(item.get("context_length") or 32768)
                caps, prio = _infer_capabilities(mid, "openrouter", ctx)
                arch = item.get("architecture") or {}
                if "image" in str(arch.get("input_modalities", "")).lower():
                    caps.add("vision")
                name = str(item.get("name") or mid).replace(" (free)", "").strip()
                targets.append(
                    ModelTarget(
                        uid=f"openrouter:{mid}",
                        provider="openrouter",
                        model_id=mid,
                        display_name=f"{name} (Free)",
                        chat_url="https://openrouter.ai/api/v1/chat/completions",
                        api_key=api_key,
                        extra_headers={"HTTP-Referer": "https://github.com/jonasGarra/kikos-ai", "X-Title": "Kikos AI"},
                        capabilities=caps,
                        context_length=ctx,
                        priority=prio,
                        is_free=True,
                    )
                )
            # Nos quedamos con los 25 mejores modelos gratis para mantener el pool limpio y ágil
            targets.sort(key=lambda t: (-t.priority, -t.context_length, t.model_id))
            targets = targets[:25]
            self._provider_status["openrouter"] = {"configured": True, "reachable": True, "count": len(targets)}
            return targets
        except Exception as exc:
            self._provider_status["openrouter"] = {"configured": True, "reachable": False, "count": 0, "error": str(exc)[:120]}
            return []

    async def _discover_groq(self, client: httpx.AsyncClient) -> List[ModelTarget]:
        api_key = self.settings.groq_api_key
        if not api_key:
            self._provider_status["groq"] = {"configured": False, "reachable": False, "count": 0}
            return []
        try:
            resp = await client.get(
                "https://api.groq.com/openai/v1/models",
                headers={"Authorization": f"Bearer {api_key}"},
            )
            if resp.status_code != 200:
                self._provider_status["groq"] = {
                    "configured": True, "reachable": False, "count": 0, "error": f"HTTP {resp.status_code}"
                }
                return []
            items = resp.json().get("data", [])
            targets: List[ModelTarget] = []
            for item in items:
                mid = str(item.get("id", ""))
                if not mid or not _is_chat_model(mid) or item.get("active") is False:
                    continue
                ctx = int(item.get("context_window") or 32768)
                caps, prio = _infer_capabilities(mid, "groq", ctx)
                targets.append(
                    ModelTarget(
                        uid=f"groq:{mid}",
                        provider="groq",
                        model_id=mid,
                        display_name=f"Groq · {mid}",
                        chat_url="https://api.groq.com/openai/v1/chat/completions",
                        api_key=api_key,
                        capabilities=caps,
                        context_length=ctx,
                        priority=prio,
                        is_free=True,
                    )
                )
            targets.sort(key=lambda t: (-t.priority, t.model_id))
            self._provider_status["groq"] = {"configured": True, "reachable": True, "count": len(targets)}
            return targets
        except Exception as exc:
            self._provider_status["groq"] = {"configured": True, "reachable": False, "count": 0, "error": str(exc)[:120]}
            return []

    async def _discover_gemini(self, client: httpx.AsyncClient) -> List[ModelTarget]:
        api_key = self.settings.gemini_api_key
        if not api_key:
            self._provider_status["gemini"] = {"configured": False, "reachable": False, "count": 0}
            return []
        try:
            resp = await client.get(
                "https://generativelanguage.googleapis.com/v1beta/openai/models",
                headers={"Authorization": f"Bearer {api_key}"},
            )
            if resp.status_code != 200:
                self._provider_status["gemini"] = {
                    "configured": True, "reachable": False, "count": 0, "error": f"HTTP {resp.status_code}"
                }
                return []
            items = resp.json().get("data", [])
            targets: List[ModelTarget] = []
            for item in items:
                raw_id = str(item.get("id", ""))
                mid = raw_id.replace("models/", "")
                if not mid.startswith("gemini-") or not _is_chat_model(mid):
                    continue
                if any(skip in mid for skip in ("exp-image", "live", "native-audio", "tts", "robotics")):
                    continue
                caps, prio = _infer_capabilities(mid, "gemini", 1_000_000)
                targets.append(
                    ModelTarget(
                        uid=f"gemini:{mid}",
                        provider="gemini",
                        model_id=mid,
                        display_name=f"Gemini · {mid}",
                        chat_url="https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
                        api_key=api_key,
                        capabilities=caps,
                        context_length=1_000_000,
                        priority=prio,
                        is_free=True,
                    )
                )
            targets.sort(key=lambda t: (-t.priority, t.model_id))
            targets = targets[:12]
            self._provider_status["gemini"] = {"configured": True, "reachable": True, "count": len(targets)}
            return targets
        except Exception as exc:
            self._provider_status["gemini"] = {"configured": True, "reachable": False, "count": 0, "error": str(exc)[:120]}
            return []

    async def _discover_cerebras(self, client: httpx.AsyncClient) -> List[ModelTarget]:
        api_key = self.settings.cerebras_api_key
        if not api_key:
            self._provider_status["cerebras"] = {"configured": False, "reachable": False, "count": 0}
            return []
        try:
            resp = await client.get(
                "https://api.cerebras.ai/v1/models",
                headers={"Authorization": f"Bearer {api_key}"},
            )
            if resp.status_code != 200:
                self._provider_status["cerebras"] = {
                    "configured": True, "reachable": False, "count": 0, "error": f"HTTP {resp.status_code}"
                }
                return []
            items = resp.json().get("data", [])
            targets: List[ModelTarget] = []
            for item in items:
                mid = str(item.get("id", ""))
                if not mid or not _is_chat_model(mid):
                    continue
                caps, prio = _infer_capabilities(mid, "cerebras", 65536)
                targets.append(
                    ModelTarget(
                        uid=f"cerebras:{mid}",
                        provider="cerebras",
                        model_id=mid,
                        display_name=f"Cerebras · {mid}",
                        chat_url="https://api.cerebras.ai/v1/chat/completions",
                        api_key=api_key,
                        capabilities=caps,
                        context_length=65536,
                        priority=prio,
                        is_free=True,
                    )
                )
            self._provider_status["cerebras"] = {"configured": True, "reachable": True, "count": len(targets)}
            return targets
        except Exception as exc:
            self._provider_status["cerebras"] = {"configured": True, "reachable": False, "count": 0, "error": str(exc)[:120]}
            return []

    async def _discover_ollama(self, client: httpx.AsyncClient) -> List[ModelTarget]:
        base = self.settings.ollama_url
        if not base:
            self._provider_status["ollama"] = {"configured": False, "reachable": False, "count": 0}
            return []
        try:
            resp = await client.get(f"{base}/v1/models")
            if resp.status_code != 200:
                self._provider_status["ollama"] = {"configured": True, "reachable": False, "count": 0}
                return []
            items = resp.json().get("data", [])
            targets: List[ModelTarget] = []
            for item in items:
                mid = str(item.get("id", ""))
                if not mid or not _is_chat_model(mid):
                    continue
                caps, prio = _infer_capabilities(mid, "ollama", 32768)
                targets.append(
                    ModelTarget(
                        uid=f"ollama:{mid}",
                        provider="ollama",
                        model_id=mid,
                        display_name=f"Ollama Local · {mid}",
                        chat_url=f"{base}/v1/chat/completions",
                        api_key="",
                        capabilities=caps,
                        context_length=32768,
                        priority=prio,
                        is_free=True,
                        is_local=True,
                    )
                )
            self._provider_status["ollama"] = {"configured": True, "reachable": True, "count": len(targets)}
            return targets
        except Exception:
            self._provider_status["ollama"] = {"configured": True, "reachable": False, "count": 0}
            return []

    # ---------- Circuit Breaker ----------
    def record_success(self, uid: str, latency_ms: int) -> None:
        t = self._targets.get(uid)
        if not t:
            return
        t.fail_count = 0
        t.cooldown_until = 0.0
        t.last_error = ""
        if t.avg_latency_ms is None:
            t.avg_latency_ms = latency_ms
        else:
            t.avg_latency_ms = int(0.7 * t.avg_latency_ms + 0.3 * latency_ms)

    def record_failure(self, uid: str, error_code: str) -> None:
        t = self._targets.get(uid)
        if not t:
            return
        t.fail_count += 1
        t.last_error = error_code
        # Backoff progresivo: 60s -> 180s -> 600s (y más corto si fue un timeout puntual)
        if error_code == "rate_limited":
            cooldown = min(600, 60 * (3 ** min(t.fail_count - 1, 2)))
        elif error_code in ("provider_auth", "model_unavailable"):
            cooldown = 600
        elif error_code == "timeout":
            cooldown = 45
        else:
            cooldown = min(300, 30 * (2 ** min(t.fail_count - 1, 3)))
        t.cooldown_until = time.monotonic() + cooldown

    # ---------- Selección y cadena de fallback ----------
    def list_models(self) -> List[dict]:
        return [
            t.to_public_dict()
            for t in sorted(self._targets.values(), key=lambda x: (-int(x.is_healthy()), -x.priority, x.provider, x.model_id))
        ]

    def provider_summary(self) -> Dict[str, dict]:
        return dict(self._provider_status)

    def get(self, uid: str) -> Optional[ModelTarget]:
        return self._targets.get(uid)

    def register_custom_targets(self, targets: Sequence[ModelTarget]) -> None:
        """Útil para pruebas unitarias o inyección manual de targets."""
        self._merge_targets(list(targets))
        self._last_refresh = time.monotonic()

    def select_chain(
        self,
        task: str,
        mode: str = "pensativo",
        has_image: bool = False,
        long_context: bool = False,
        preferred_model: Optional[str] = None,
        legacy_combos: Optional[Sequence[str]] = None,
        max_candidates: int = 6,
    ) -> List[ModelTarget]:
        """Construye una cadena ordenada de modelos gratuitos sanos para intentar con fallback."""
        now = time.monotonic()
        all_targets = list(self._targets.values())
        if not all_targets:
            # Respaldo de compatibilidad con OmniRoute si aún no respondió /v1/models
            combos = list(legacy_combos or ["general", "fast"])
            return [
                ModelTarget(
                    uid=f"omniroute:{c}",
                    provider="omniroute",
                    model_id=c,
                    display_name=f"OmniRoute · {c}",
                    chat_url=self.settings.gateway_url,
                    api_key=self.settings.gateway_api_key,
                    capabilities={c, "general"},
                    is_free=True,
                    is_local=True,
                )
                for c in combos
            ]

        healthy = [t for t in all_targets if t.is_healthy(now)]
        pool = healthy if healthy else sorted(all_targets, key=lambda t: t.cooldown_until)

        if has_image:
            vision_pool = [t for t in pool if "vision" in t.capabilities]
            if vision_pool:
                pool = vision_pool

        def score(t: ModelTarget) -> tuple:
            s = t.priority
            if task in t.capabilities:
                s += 28
            if long_context and ("long_context" in t.capabilities or t.context_length >= 65536):
                s += 22
            if mode == "rapido":
                if "fast" in t.capabilities:
                    s += 30
                if t.avg_latency_ms and t.avg_latency_ms < 2500:
                    s += 12
            elif mode == "ultra":
                if "reasoning" in t.capabilities or "premium" in t.capabilities:
                    s += 28
                if t.context_length >= 100000:
                    s += 10
            else:  # pensativo
                if task in t.capabilities:
                    s += 15
                if "reasoning" in t.capabilities or "coding" in t.capabilities:
                    s += 10
            # Preferencia suave por OmniRoute si el combo exacto existe
            if t.provider == "omniroute" and legacy_combos and t.model_id in legacy_combos:
                idx = legacy_combos.index(t.model_id)
                s += max(0, 35 - idx * 8)
            return (-s, t.fail_count, t.avg_latency_ms or 99999, t.uid)

        ranked = sorted(pool, key=score)

        # Diversificamos proveedores en la cadena para que un rate-limit en un proveedor salte a otro
        chain: List[ModelTarget] = []
        used_uids: Set[str] = set()

        if preferred_model and preferred_model != "auto":
            chosen = self._targets.get(preferred_model)
            if chosen:
                chain.append(chosen)
                used_uids.add(chosen.uid)

        seen_providers: Set[str] = {c.provider for c in chain}
        # Primera pasada: mejor modelo de cada proveedor distinto
        for t in ranked:
            if len(chain) >= max_candidates:
                break
            if t.uid in used_uids:
                continue
            if t.provider not in seen_providers:
                chain.append(t)
                used_uids.add(t.uid)
                seen_providers.add(t.provider)

        # Segunda pasada: completar hasta max_candidates con los siguientes mejor valorados
        for t in ranked:
            if len(chain) >= max_candidates:
                break
            if t.uid not in used_uids:
                chain.append(t)
                used_uids.add(t.uid)

        return chain
