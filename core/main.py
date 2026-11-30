"""Servidor HTTP / SSE de Kikos AI (FastAPI).

Incluye:
  - Seguridad por defecto: CORS restringido, cabeceras CSP/nosniff/DENY, rate-limit en /login
  - Autenticación JWT + pantalla de configuración inicial (sin credenciales hardcodeadas)
  - API completa CRUD de proyectos, subproyectos y conversaciones (SQLite WAL)
  - Streaming SSE en tiempo real (`/api/chat/stream`) + compatibilidad `/route`
  - Auto-descubrimiento de modelos gratuitos (`/api/models`)
  - Agente local sandboxed con aprobaciones humanas (`/api/approvals`, `/api/system/info`)
"""
from __future__ import annotations

import json
import logging
from typing import Any, Dict, List, Optional

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from core.agent_tools import AgentToolchain
from core.auth import AuthManager
from core.chat_store import ChatStore
from core.config import Settings
from core.errors import ApiError
from core.gateway import Gateway
from core.memory_manager import MemoryManager
from core.orchestrator import Orchestrator
from core.security import LoginRateLimiter, SecurityHeadersMiddleware
from core.service import KikosService
from router.model_registry import ModelRegistry
from router.smart_router import SmartRouter

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")


class LoginRequest(BaseModel):
    username: str
    password: str


class ChangePasswordRequest(BaseModel):
    current_password: str
    new_password: str


class NameRequest(BaseModel):
    name: str


class TitleRequest(BaseModel):
    title: Optional[str] = None


class ChatPayload(BaseModel):
    prompt: str = ""
    mode: str = "pensativo"
    model: str = "auto"
    workspace: str = "default"
    agent_mode: bool = False
    regenerate: bool = False
    conversation_id: Optional[int] = None
    subproject_id: Optional[int] = None
    attachments: Optional[List[Dict[str, Any]]] = None
    images: Optional[List[Dict[str, Any]]] = None
    image_data: Optional[str] = None


def create_app(settings: Optional[Settings] = None) -> FastAPI:
    settings = settings or Settings.from_env()

    store = ChatStore(settings.db_path, settings.workspaces_dir)
    memory = MemoryManager(
        base_path=settings.workspaces_dir,
        max_context_chars=settings.context_max_chars,
        max_file_bytes=settings.context_max_file_bytes,
        history_max_messages=settings.history_max_messages,
        history_max_chars=settings.history_max_chars,
    )
    registry = ModelRegistry(settings)
    gateway = Gateway(
        url=settings.gateway_url,
        api_key=settings.gateway_api_key,
        connect_timeout=settings.connect_timeout,
        read_timeout=settings.read_timeout,
    )
    agent = (
        AgentToolchain(
            allowed_paths=settings.agent_allowed_paths,
            audit_log_path=settings.audit_log_path,
            allow_write=settings.agent_allow_write,
            allow_shell=settings.agent_allow_shell,
        )
        if settings.agent_enabled
        else None
    )
    router = SmartRouter()
    orchestrator = Orchestrator(
        router=router,
        gateway=gateway,
        registry=registry,
        agent=agent,
        total_timeout=settings.total_timeout,
    )
    service = KikosService(settings, store, memory, orchestrator, gateway, registry, agent)
    auth = AuthManager(
        secret_key=settings.secret_key,
        db_path=settings.users_db_path,
        bootstrap_user=settings.admin_user,
        bootstrap_pass=settings.admin_pass,
    )
    limiter = LoginRateLimiter(max_attempts=8, window_seconds=300)

    app = FastAPI(title="Kikos AI", version="2.0.0")
    app.state.settings = settings
    app.state.service = service
    app.state.auth = auth
    app.state.registry = registry
    app.state.agent = agent

    # Seguridad HTTP: cabeceras + CORS estricto desde Settings
    app.add_middleware(SecurityHeadersMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.allowed_origins),
        allow_credentials=False,
        allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type"],
    )

    @app.exception_handler(ApiError)
    async def api_error_handler(_request: Request, exc: ApiError):
        return JSONResponse(status_code=exc.status, content=exc.to_dict())

    def _client_ip(request: Request) -> str:
        return request.client.host if request.client else "unknown"

    async def get_current_user(authorization: Optional[str] = Header(None)) -> str:
        if not settings.auth_required:
            return "local"
        if not authorization or not authorization.startswith("Bearer "):
            raise HTTPException(status_code=401, detail="No autorizado")
        token = authorization[7:].strip()
        user = auth.verify_token(token)
        if not user:
            raise HTTPException(status_code=401, detail="Token expirado o inválido")
        return user

    # ---------- Autenticación ----------
    @app.get("/api/auth/status")
    async def auth_status():
        return {"auth_required": settings.auth_required, "needs_setup": auth.needs_setup()}

    @app.post("/api/auth/setup")
    async def auth_setup(body: LoginRequest, request: Request):
        ip = _client_ip(request)
        ok, retry = limiter.check_allowed(ip)
        if not ok:
            raise HTTPException(status_code=429, detail=f"Demasiados intentos. Espera {retry}s.")
        try:
            username = auth.create_initial_admin(body.username, body.password)
        except PermissionError as exc:
            limiter.record_failure(ip)
            raise HTTPException(status_code=403, detail=str(exc))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        limiter.record_success(ip)
        return {"status": "success", "username": username, "token": auth.create_token(username)}

    @app.post("/login")
    async def login(body: LoginRequest, request: Request):
        ip = _client_ip(request)
        ok, retry = limiter.check_allowed(ip)
        if not ok:
            raise HTTPException(
                status_code=429,
                detail=f"Demasiados intentos fallidos. Espera {retry} segundos.",
                headers={"Retry-After": str(retry)},
            )
        if auth.needs_setup():
            raise HTTPException(status_code=409, detail="Configuración inicial requerida.")
        if auth.authenticate_user(body.username, body.password):
            limiter.record_success(ip)
            return {"status": "success", "username": body.username.strip(), "token": auth.create_token(body.username.strip())}
        limiter.record_failure(ip)
        raise HTTPException(status_code=401, detail="Credenciales incorrectas")

    @app.get("/api/auth/me")
    async def auth_me(user: str = Depends(get_current_user)):
        return {"username": user}

    @app.post("/api/auth/change-password")
    async def change_password(body: ChangePasswordRequest, user: str = Depends(get_current_user)):
        try:
            auth.change_password(user, body.current_password, body.new_password)
        except PermissionError as exc:
            raise HTTPException(status_code=401, detail=str(exc))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        return {"status": "success"}

    # ---------- Salud, Modelos Gratuitos y Sistema ----------
    @app.get("/api/health")
    async def health(_user: str = Depends(get_current_user)):
        return await service.health()

    @app.get("/api/models")
    async def get_models(_user: str = Depends(get_current_user)):
        return await service.list_models(refresh=False)

    @app.post("/api/models/refresh")
    async def refresh_models(_user: str = Depends(get_current_user)):
        return await service.list_models(refresh=True)

    @app.get("/api/system/info")
    async def system_info(_user: str = Depends(get_current_user)):
        return service.system_info()

    # ---------- Agente y Aprobaciones ----------
    @app.get("/api/agent/config")
    async def agent_config(_user: str = Depends(get_current_user)):
        return service.agent_config()

    @app.get("/api/agent/audit")
    async def agent_audit(limit: int = 40, _user: str = Depends(get_current_user)):
        return service.agent_audit(limit=limit)

    @app.get("/api/approvals")
    async def list_approvals(user: str = Depends(get_current_user)):
        return service.list_approvals(user)

    @app.post("/api/approvals/{approval_id}/approve")
    async def approve_action(approval_id: str, user: str = Depends(get_current_user)):
        return service.approve_action(approval_id, user)

    @app.post("/api/approvals/{approval_id}/reject")
    async def reject_action(approval_id: str, user: str = Depends(get_current_user)):
        return service.reject_action(approval_id, user)

    # ---------- Workspaces, Proyectos, Subproyectos y Conversaciones ----------
    @app.get("/workspaces")
    async def get_workspaces(_user: str = Depends(get_current_user)):
        return service.workspaces()

    @app.get("/api/tree")
    async def get_tree(_user: str = Depends(get_current_user)):
        return service.tree()

    @app.post("/api/projects")
    async def create_project(body: NameRequest, _user: str = Depends(get_current_user)):
        return service.create_project(body.name)

    @app.patch("/api/projects/{project_id}")
    async def rename_project(project_id: int, body: NameRequest, _user: str = Depends(get_current_user)):
        return service.rename_project(project_id, body.name)

    @app.delete("/api/projects/{project_id}")
    async def delete_project(project_id: int, _user: str = Depends(get_current_user)):
        return service.delete_project(project_id)

    @app.post("/api/projects/{project_id}/subprojects")
    async def create_subproject(project_id: int, body: NameRequest, _user: str = Depends(get_current_user)):
        return service.create_subproject(project_id, body.name)

    @app.patch("/api/subprojects/{subproject_id}")
    async def rename_subproject(subproject_id: int, body: NameRequest, _user: str = Depends(get_current_user)):
        return service.rename_subproject(subproject_id, body.name)

    @app.delete("/api/subprojects/{subproject_id}")
    async def delete_subproject(subproject_id: int, _user: str = Depends(get_current_user)):
        return service.delete_subproject(subproject_id)

    @app.post("/api/subprojects/{subproject_id}/conversations")
    async def create_conversation(subproject_id: int, body: Optional[TitleRequest] = None, _user: str = Depends(get_current_user)):
        return service.create_conversation(subproject_id, body.title if body else None)

    @app.get("/api/conversations/{conversation_id}")
    async def get_conversation(conversation_id: int, _user: str = Depends(get_current_user)):
        return service.get_conversation(conversation_id)

    @app.patch("/api/conversations/{conversation_id}")
    async def rename_conversation(conversation_id: int, body: TitleRequest, _user: str = Depends(get_current_user)):
        return service.rename_conversation(conversation_id, body.title or "")

    @app.delete("/api/conversations/{conversation_id}")
    async def delete_conversation(conversation_id: int, _user: str = Depends(get_current_user)):
        return service.delete_conversation(conversation_id)

    # ---------- Chat (síncrono + SSE streaming) ----------
    @app.post("/route")
    async def route_chat(payload: ChatPayload, request: Request, user: str = Depends(get_current_user)):
        async def is_disconnected():
            return await request.is_disconnected()
        return await service.send(payload.model_dump(), is_disconnected, username=user)

    @app.post("/api/chat/stream")
    async def stream_chat(payload: ChatPayload, request: Request, user: str = Depends(get_current_user)):
        async def is_disconnected():
            return await request.is_disconnected()

        async def event_stream():
            async for event in service.stream_send(payload.model_dump(), is_disconnected, username=user):
                yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"

        return StreamingResponse(
            event_stream(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    # ---------- Frontend estático / PWA ----------
    if settings.frontend_dir.is_dir():
        app.mount("/", StaticFiles(directory=str(settings.frontend_dir), html=True), name="web")

    return app


app = create_app()
