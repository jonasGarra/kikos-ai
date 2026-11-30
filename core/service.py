"""Casos de uso de Kikos AI (proyectos, chats, streaming SSE, modelos gratis y agente)."""
from __future__ import annotations

import asyncio
import functools
import inspect
import logging
import re
import sqlite3
from typing import AsyncIterator, Callable, List, Optional

from core.agent_tools import AgentToolchain
from core.chat_store import ChatStore
from core.config import IMAGE_TYPES, TEXT_EXTENSIONS, Settings
from core.errors import ApiError
from core.gateway import Gateway
from core.memory_manager import MemoryManager, ScopeContext
from core.orchestrator import AllModelsFailed, Generation, Orchestrator
from router.model_registry import ModelRegistry
from router.smart_router import MODES

log = logging.getLogger("kikos.service")

_IMAGE_DATA_URL = re.compile(r"data:image/(?:" + "|".join(IMAGE_TYPES) + r");base64,[A-Za-z0-9+/=]+")
_HTTP_STATUS_BY_CODE = {"gateway_down": 503, "no_models": 503, "timeout": 504, "too_long": 413}


def api_guard(fn):
    """Convierte fallos inesperados en un error genérico limpio sin filtrar detalles internos."""
    def failure(exc: Exception) -> ApiError:
        if isinstance(exc, sqlite3.Error):
            log.exception("Error de almacenamiento")
            return ApiError(500, "storage_error", "No se pudo acceder al almacenamiento de conversaciones.")
        log.exception("Error inesperado")
        return ApiError(500, "internal", "Ha ocurrido un error interno. Inténtalo de nuevo.")

    if inspect.iscoroutinefunction(fn):
        @functools.wraps(fn)
        async def async_wrapper(*args, **kwargs):
            try:
                return await fn(*args, **kwargs)
            except ApiError:
                raise
            except Exception as exc:
                raise failure(exc)
        return async_wrapper

    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except ApiError:
            raise
        except Exception as exc:
            raise failure(exc)
    return wrapper


def _optional_id(value, field: str) -> Optional[int]:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise ApiError(400, "invalid_request", f"El campo {field} no es válido.")
    return value


class KikosService:
    def __init__(
        self,
        settings: Settings,
        store: ChatStore,
        memory: MemoryManager,
        orchestrator: Orchestrator,
        gateway: Gateway,
        registry: ModelRegistry,
        agent: Optional[AgentToolchain] = None,
    ):
        self.settings = settings
        self.store = store
        self.memory = memory
        self.orchestrator = orchestrator
        self.gateway = gateway
        self.registry = registry
        self.agent = agent

    # ---------- estado, modelos gratis y sistema ----------
    @api_guard
    async def health(self) -> dict:
        await self.registry.ensure_fresh()
        s = self.settings
        models = self.registry.list_models()
        healthy_count = sum(1 for m in models if m["healthy"])
        return {
            "status": "ok",
            "auth_required": s.auth_required,
            "agent_enabled": bool(s.agent_enabled and self.agent is not None),
            "models_total": len(models),
            "models_healthy": healthy_count,
            "providers": self.registry.provider_summary(),
            "limits": {
                "text_extensions": list(TEXT_EXTENSIONS),
                "image_types": list(IMAGE_TYPES),
                "max_text_attachments": s.max_text_attachments,
                "max_text_attachment_kb": s.max_text_attachment_chars // 1000,
                "max_images": s.max_images,
                "max_image_mb": round(s.max_image_chars * 3 / 4 / 1000000, 1),
                "max_prompt_chars": s.max_prompt_chars,
            },
        }

    @api_guard
    async def list_models(self, refresh: bool = False) -> dict:
        await self.registry.ensure_fresh(force=refresh)
        return {
            "models": self.registry.list_models(),
            "providers": self.registry.provider_summary(),
        }

    @api_guard
    def system_info(self) -> dict:
        if self.agent is None:
            raise ApiError(403, "agent_disabled", "El agente del sistema está desactivado.")
        return self.agent.get_system_info()

    @api_guard
    def agent_config(self) -> dict:
        if self.agent is None:
            return {"enabled": False, "allowed_paths": [], "tools": []}
        return {"enabled": self.settings.agent_enabled, **self.agent.config_summary()}

    @api_guard
    def agent_audit(self, limit: int = 40) -> dict:
        if self.agent is None:
            return {"events": []}
        return {"events": self.agent.recent_audit(limit=min(max(limit, 1), 100))}

    @api_guard
    def list_approvals(self, username: str) -> dict:
        if self.agent is None:
            return {"approvals": []}
        return {"approvals": self.agent.list_approvals(username)}

    @api_guard
    def approve_action(self, approval_id: str, username: str) -> dict:
        if self.agent is None:
            raise ApiError(403, "agent_disabled", "El agente del sistema está desactivado.")
        try:
            return {"status": "success", "approval": self.agent.approve(approval_id, username)}
        except KeyError as exc:
            raise ApiError(404, "not_found", str(exc))
        except PermissionError as exc:
            raise ApiError(403, "forbidden", str(exc))
        except ValueError as exc:
            raise ApiError(400, "invalid_state", str(exc))

    @api_guard
    def reject_action(self, approval_id: str, username: str) -> dict:
        if self.agent is None:
            raise ApiError(403, "agent_disabled", "El agente del sistema está desactivado.")
        try:
            return {"status": "success", "approval": self.agent.reject(approval_id, username)}
        except KeyError as exc:
            raise ApiError(404, "not_found", str(exc))
        except ValueError as exc:
            raise ApiError(400, "invalid_state", str(exc))

    @api_guard
    def workspaces(self) -> dict:
        return {"workspaces": self.memory.get_available_workspaces()}

    @api_guard
    def tree(self) -> dict:
        try:
            self.memory.sync_with_store(self.store)
        except Exception:
            log.exception("No se pudieron sincronizar las carpetas de memoria")
        return {"projects": self.store.tree()}

    # ---------- proyectos, subproyectos y conversaciones ----------
    @api_guard
    def create_project(self, name: str) -> dict:
        project = self.store.create_project(name)
        self.memory.ensure_workspace(project["slug"])
        # Creamos un subproyecto inicial para poder chatear al instante
        sub = self.store.create_subproject(project["id"], "Chat principal")
        self.memory.ensure_workspace(sub["project_slug"], sub["slug"])
        return {
            "id": project["id"],
            "name": project["name"],
            "default_subproject": {"id": sub["id"], "name": sub["name"]},
        }

    @api_guard
    def rename_project(self, project_id: int, name: str) -> dict:
        return self.store.rename_project(project_id, name)

    @api_guard
    def delete_project(self, project_id: int) -> dict:
        info = self.store.delete_project(project_id)
        self.memory.archive_workspace(info["slug"])
        return {"status": "success"}

    @api_guard
    def create_subproject(self, project_id: int, name: str) -> dict:
        sub = self.store.create_subproject(project_id, name)
        self.memory.ensure_workspace(sub["project_slug"], sub["slug"])
        return {"id": sub["id"], "name": sub["name"], "project_id": project_id}

    @api_guard
    def rename_subproject(self, subproject_id: int, name: str) -> dict:
        return self.store.rename_subproject(subproject_id, name)

    @api_guard
    def delete_subproject(self, subproject_id: int) -> dict:
        info = self.store.delete_subproject(subproject_id)
        self.memory.archive_workspace(info["project_slug"], info["slug"])
        return {"status": "success"}

    @api_guard
    def create_conversation(self, subproject_id: int, title: Optional[str] = None) -> dict:
        return self.store.create_conversation(subproject_id, title)

    @api_guard
    def get_conversation(self, conversation_id: int) -> dict:
        conversation = self.store.get_conversation(conversation_id)
        scope = self.store.get_scope(conversation["subproject_id"])
        return {
            "conversation": conversation,
            "scope": {
                "project_id": scope["project_id"],
                "project_name": scope["project_name"],
                "subproject_id": scope["subproject_id"],
                "subproject_name": scope["sub_name"],
            },
            "messages": self.store.messages(conversation_id),
        }

    @api_guard
    def rename_conversation(self, conversation_id: int, title: str) -> dict:
        return self.store.rename_conversation(conversation_id, title)

    @api_guard
    def delete_conversation(self, conversation_id: int) -> dict:
        self.store.delete_conversation(conversation_id)
        return {"status": "success"}

    # ---------- validación ----------
    def _validate_files(self, raw) -> List[dict]:
        s = self.settings
        if raw in (None, []):
            return []
        if not isinstance(raw, list) or len(raw) > s.max_text_attachments:
            raise ApiError(400, "invalid_request", f"Se admiten como máximo {s.max_text_attachments} archivos de texto.")
        files = []
        for item in raw:
            if not isinstance(item, dict) or not isinstance(item.get("name"), str) or not isinstance(item.get("content"), str):
                raise ApiError(400, "invalid_request", "Un archivo adjunto no es válido.")
            name = re.sub(r"[\x00-\x1f\x7f]", "", re.split(r"[\\/]", item["name"])[-1]).strip()[:100] or "archivo"
            ext = "." + name.rsplit(".", 1)[-1].lower() if "." in name else ""
            if ext not in TEXT_EXTENSIONS:
                raise ApiError(
                    400,
                    "unsupported_file",
                    f"Archivo no compatible: {name}. Tipos admitidos: {', '.join(TEXT_EXTENSIONS)} e imágenes.",
                )
            content = item["content"]
            if len(content) > s.max_text_attachment_chars:
                raise ApiError(
                    413,
                    "file_too_large",
                    f"El archivo {name} es demasiado grande (máximo {s.max_text_attachment_chars // 1000} KB).",
                )
            files.append({"name": name, "kind": "text", "size": len(content.encode("utf-8")), "content": content})
        return files

    def _validate_images(self, raw, legacy) -> List[dict]:
        s = self.settings
        items = []
        if legacy:
            items.append({"name": "imagen", "data": legacy})
        if raw:
            if not isinstance(raw, list):
                raise ApiError(400, "invalid_request", "Las imágenes no son válidas.")
            items += raw
        if len(items) > s.max_images:
            raise ApiError(400, "invalid_request", f"Se admiten como máximo {s.max_images} imágenes por mensaje.")
        images = []
        for item in items:
            if not isinstance(item, dict) or not isinstance(item.get("data"), str):
                raise ApiError(400, "invalid_request", "Una imagen adjunta no es válida.")
            name = re.sub(r"[\x00-\x1f\x7f]", "", re.split(r"[\\/]", str(item.get("name") or "imagen"))[-1]).strip()[:100] or "imagen"
            data = item["data"]
            if len(data) > s.max_image_chars:
                raise ApiError(413, "file_too_large", f"La imagen {name} es demasiado grande.")
            if not _IMAGE_DATA_URL.fullmatch(data):
                raise ApiError(400, "unsupported_file", f"Imagen no compatible: {name}.")
            images.append({"name": name, "kind": "image", "size": len(data) * 3 // 4, "data": data})
        return images

    def _validate_send(self, payload: dict) -> dict:
        s = self.settings
        prompt = payload.get("prompt") or ""
        if not isinstance(prompt, str):
            raise ApiError(400, "invalid_request", "El mensaje no es válido.")
        prompt = prompt.strip()
        if len(prompt) > s.max_prompt_chars:
            raise ApiError(413, "prompt_too_long", f"El mensaje supera los {s.max_prompt_chars} caracteres.")
        mode = payload.get("mode") or "pensativo"
        if mode not in MODES:
            raise ApiError(400, "invalid_request", "El modo elegido no es válido.")
        workspace = payload.get("workspace") or "default"
        if not isinstance(workspace, str) or len(workspace) > 130:
            raise ApiError(400, "invalid_request", "El espacio de trabajo no es válido.")
        preferred_model = payload.get("model") or "auto"
        if not isinstance(preferred_model, str) or len(preferred_model) > 120:
            preferred_model = "auto"

        data = {
            "prompt": prompt,
            "mode": mode,
            "workspace": workspace,
            "model": preferred_model,
            "agent_mode": bool(payload.get("agent_mode")) and s.agent_enabled,
            "regenerate": bool(payload.get("regenerate")),
            "conversation_id": _optional_id(payload.get("conversation_id"), "conversation_id"),
            "subproject_id": _optional_id(payload.get("subproject_id"), "subproject_id"),
            "files": self._validate_files(payload.get("attachments")),
            "images": self._validate_images(payload.get("images"), payload.get("image_data")),
        }
        if data["regenerate"] and data["conversation_id"] is None:
            raise ApiError(400, "invalid_request", "Para regenerar hay que indicar la conversación.")
        if not data["regenerate"] and not (prompt or data["files"] or data["images"]):
            raise ApiError(400, "empty_message", "Escribe un mensaje o adjunta un archivo.")
        return data

    def _load_context(self, scope: Optional[dict], workspace: str, conversation_id: Optional[int], warnings: list):
        context, recap_rows = ScopeContext(), []
        try:
            if scope is not None:
                if not scope["is_general"]:
                    context = self.memory.get_scope_context(scope["project_slug"], scope["sub_slug"])
                    recap_rows = self.store.recap(scope["subproject_id"], conversation_id)
            elif workspace != "default":
                segments = workspace.split("/")
                if len(segments) > 2 or not self.memory.valid_workspace(workspace):
                    raise ApiError(400, "invalid_workspace", "El espacio de trabajo no es válido.")
                context = self.memory.get_scope_context(segments[0], segments[1] if len(segments) == 2 else None)
        except ApiError:
            raise
        except Exception:
            log.exception("Error de memoria: se responde sin contexto")
            warnings.append("memory")
            context, recap_rows = ScopeContext(), []
        return context, recap_rows

    def _prepare_turn(self, payload: dict):
        data = self._validate_send(payload)
        store = self.store
        conversation_id, scope = data["conversation_id"], None
        if conversation_id is not None:
            scope = store.get_conversation_scope(conversation_id)
        elif data["subproject_id"] is not None:
            scope = store.get_scope(data["subproject_id"])
            conversation_id = store.create_conversation(data["subproject_id"])["id"]

        stored_attachments = data["files"] + [
            {"name": i["name"], "kind": "image", "size": i["size"]} for i in data["images"]
        ]
        user_public, old_assistant, images = None, None, [i["data"] for i in data["images"]]
        if conversation_id is None:
            history = [{"role": "user", "content": data["prompt"], "attachments": stored_attachments, "meta": {}}]
        else:
            history = store.messages(conversation_id, with_content=True)
            if data["regenerate"]:
                if history and history[-1]["role"] == "assistant":
                    old_assistant = history.pop()
                if not history or history[-1]["role"] != "user":
                    raise ApiError(400, "invalid_request", "No hay ningún mensaje del usuario que regenerar.")
                images = []
            else:
                user_public = store.add_message(
                    conversation_id, "user", data["prompt"], attachments=stored_attachments or None
                )
                store.maybe_autotitle(
                    conversation_id,
                    data["prompt"] or (stored_attachments[0]["name"] if stored_attachments else ""),
                )
                history.append({
                    "role": "user",
                    "content": data["prompt"],
                    "attachments": stored_attachments,
                    "meta": {},
                })

        warnings: list = []
        context, recap_rows = self._load_context(scope, data["workspace"], conversation_id, warnings)
        messages = self.memory.build_messages(
            history, context.text, self.memory.format_recap(recap_rows), images or None
        )
        last_user = history[-1]
        classify_text = (
            last_user["content"] + " " + " ".join(a["name"] for a in last_user.get("attachments") or [])
        ).strip()
        previous_task = next(
            (m["meta"].get("task") for m in reversed(history[:-1]) if m["role"] == "assistant" and m.get("meta")),
            None,
        )
        input_length = sum(
            len(m["content"]) if isinstance(m["content"], str)
            else sum(len(p.get("text", "")) for p in m["content"] if p.get("type") == "text")
            for m in messages
        )
        has_text_files = any(a.get("kind") == "text" for a in last_user.get("attachments") or [])

        return {
            "data": data,
            "conversation_id": conversation_id,
            "scope": scope,
            "user_public": user_public,
            "old_assistant": old_assistant,
            "images": images,
            "warnings": warnings,
            "context": context,
            "recap_rows": recap_rows,
            "messages": messages,
            "classify_text": classify_text,
            "previous_task": previous_task,
            "input_length": input_length,
            "has_text_files": has_text_files,
        }

    def _finalize_turn(self, prep: dict, generation: Generation) -> dict:
        store = self.store
        conversation_id = prep["conversation_id"]
        scope = prep["scope"]
        data = prep["data"]
        meta = {
            "task": generation.task,
            "model": generation.model,
            "provider": generation.provider,
            "mode": generation.mode,
            "confidence": generation.confidence,
            "latency_ms": generation.latency_ms,
            "fallback": generation.fallback,
            "attempts": generation.attempts,
            "context_files": prep["context"].files,
            "recap_messages": len(prep["recap_rows"]),
            "tool_events": generation.tool_events,
            "approvals": generation.approvals,
            "redactions": generation.redactions,
            "warnings": prep["warnings"],
        }
        result = {
            "status": "success",
            "workspace": (scope["project_slug"] + "/" + scope["sub_slug"]) if scope else data["workspace"],
            "model": generation.model,
            "provider": generation.provider,
            "reply": generation.reply,
            "meta": meta,
        }
        if conversation_id is not None:
            if prep["old_assistant"] is not None:
                store.delete_message(prep["old_assistant"]["id"])
            result["message"] = store.add_message(conversation_id, "assistant", generation.reply, meta=meta)
            result["conversation"] = store.get_conversation(conversation_id)
            if prep["user_public"] is not None:
                result["user_message"] = prep["user_public"]
        return result

    @api_guard
    async def send(self, payload: dict, is_disconnected: Callable, username: str = "admin") -> dict:
        prep = self._prepare_turn(payload)
        data = prep["data"]
        try:
            generation = await self.orchestrator.generate_async(
                classify_text=prep["classify_text"],
                messages=prep["messages"],
                mode=data["mode"],
                username=username,
                has_image=bool(prep["images"]),
                input_length=prep["input_length"],
                previous_task=prep["previous_task"],
                has_attachments=prep["has_text_files"],
                preferred_model=data["model"],
                agent_mode=data["agent_mode"],
            )
        except AllModelsFailed as exc:
            extra = {"attempts": exc.attempts}
            if prep["conversation_id"] is not None:
                extra["conversation"] = self.store.get_conversation(prep["conversation_id"])
            if prep["user_public"] is not None:
                extra["user_message"] = prep["user_public"]
            raise ApiError(_HTTP_STATUS_BY_CODE.get(exc.code, 502), exc.code, exc.user_message, extra)

        if await is_disconnected():
            raise ApiError(499, "client_closed", "Petición cancelada.")
        return self._finalize_turn(prep, generation)

    async def stream_send(
        self, payload: dict, is_disconnected: Callable, username: str = "admin"
    ) -> AsyncIterator[dict]:
        """Flujo SSE: emite eventos estructurados (init, route, tool_*, approval_required, token, done, error)."""
        try:
            prep = self._prepare_turn(payload)
        except ApiError as exc:
            yield {"type": "error", **exc.to_dict()}
            return

        init_payload: dict = {"type": "init"}
        if prep["conversation_id"] is not None:
            init_payload["conversation"] = self.store.get_conversation(prep["conversation_id"])
        if prep["user_public"] is not None:
            init_payload["user_message"] = prep["user_public"]
        yield init_payload

        data = prep["data"]
        try:
            generation: Optional[Generation] = None
            async for ev in self.orchestrator.stream_generate(
                classify_text=prep["classify_text"],
                messages=prep["messages"],
                mode=data["mode"],
                username=username,
                has_image=bool(prep["images"]),
                input_length=prep["input_length"],
                previous_task=prep["previous_task"],
                has_attachments=prep["has_text_files"],
                preferred_model=data["model"],
                agent_mode=data["agent_mode"],
            ):
                if await is_disconnected():
                    return
                if ev["type"] == "generation":
                    generation = ev["generation"]
                else:
                    yield ev

            if generation is None:
                yield {"type": "error", "code": "invalid_response", "message": "No se generó respuesta."}
                return
            result = self._finalize_turn(prep, generation)
            yield {"type": "done", **result}
        except AllModelsFailed as exc:
            yield {"type": "error", "code": exc.code, "message": exc.user_message, "attempts": exc.attempts}
        except Exception:
            log.exception("Error inesperado en streaming SSE")
            yield {"type": "error", "code": "internal", "message": "Ha ocurrido un error interno durante el streaming."}
