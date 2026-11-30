"""Pruebas end-to-end de la API FastAPI (auth, CORS, headers, CRUD SQLite WAL, SSE y agente)."""
import json
import sqlite3
from pathlib import Path
from typing import AsyncIterator, List, Optional

import httpx
import pytest

from core.config import Settings
from core.gateway import CompletionResult
from core.main import create_app
from router.model_registry import ModelTarget


def _build_test_app(tmp_path: Path):
    settings = Settings(
        base_dir=tmp_path,
        data_dir=tmp_path / "data",
        secret_key="s" * 32,
        admin_user="",
        admin_pass="",
        gateway_url="http://127.0.0.1:8001/v1/chat/completions",
        gateway_api_key="",
        openrouter_api_key="",
        groq_api_key="",
        gemini_api_key="",
        cerebras_api_key="",
        ollama_url="",
        connect_timeout=2,
        read_timeout=10,
        total_timeout=20,
        auth_required=True,
        db_path=tmp_path / "data" / "kikos_chats.db",
        users_db_path=tmp_path / "data" / "kikos_users.db",
        audit_log_path=tmp_path / "data" / "agent_audit.jsonl",
        workspaces_dir=tmp_path / "workspaces",
        frontend_dir=tmp_path / "frontend_missing",
        log_dir=tmp_path / "logs",
        allowed_origins=("http://127.0.0.1:8000",),
        agent_enabled=True,
        agent_allowed_paths=(tmp_path,),
        agent_allow_write=True,
        agent_allow_shell=True,
    )
    app = create_app(settings)
    app.state.registry.register_custom_targets(
        [
            ModelTarget(
                uid="groq:mock-free",
                provider="groq",
                model_id="mock-free",
                display_name="Groq Mock Free",
                chat_url="http://mock.local/v1/chat/completions",
                capabilities={"coding", "fast", "general", "tools"},
                priority=90,
            )
        ]
    )

    async def fake_stream(target, messages, read_timeout=None, tools=None) -> AsyncIterator[dict]:
        yield {"type": "token", "text": "Hola "}
        yield {"type": "token", "text": "desde Kikos v2"}
        yield {"type": "done", "content": "Hola desde Kikos v2", "tool_calls": [], "redactions": 0}

    async def fake_complete(target, messages, read_timeout=None, tools=None) -> CompletionResult:
        return CompletionResult(content="Respuesta de agente", tool_calls=[], redactions=0)

    app.state.service.gateway.stream_complete = fake_stream
    app.state.service.gateway.complete_async = fake_complete
    return app, settings


@pytest.mark.asyncio
async def test_full_auth_crud_security_headers_and_sse_stream(tmp_path: Path):
    app, settings = _build_test_app(tmp_path)
    transport = httpx.ASGITransport(app=app)

    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        # 1. Estado inicial pide setup + cabeceras de seguridad presentes
        st = await client.get("/api/auth/status")
        assert st.status_code == 200
        assert st.json()["needs_setup"] is True
        assert st.headers["x-content-type-options"] == "nosniff"
        assert st.headers["x-frame-options"] == "DENY"
        assert "default-src 'self'" in st.headers["content-security-policy"]

        # 2. CORS bloquea origen no autorizado
        cors_bad = await client.options(
            "/api/auth/status",
            headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "GET"},
        )
        assert cors_bad.headers.get("access-control-allow-origin") is None

        # 3. Endpoints protegidos rechazan sin token
        assert (await client.get("/api/tree")).status_code == 401

        # 4. Setup inicial crea usuario y entrega JWT
        setup = await client.post("/api/auth/setup", json={"username": "jonas", "password": "SuperPassword123"})
        assert setup.status_code == 200
        token = setup.json()["token"]
        auth_headers = {"Authorization": f"Bearer {token}"}

        # 5. SQLite realmente está en modo WAL
        conn = sqlite3.connect(str(settings.db_path))
        mode = conn.execute("PRAGMA journal_mode").fetchone()[0]
        conn.close()
        assert mode.lower() == "wal"

        # 6. CRUD de proyecto -> subproyecto -> streaming SSE -> persistencia en SQLite
        proj = await client.post("/api/projects", json={"name": "Cefiro"}, headers=auth_headers)
        assert proj.status_code == 200
        sub_id = proj.json()["default_subproject"]["id"]

        stream_resp = await client.post(
            "/api/chat/stream",
            json={"prompt": "Hola Kikos", "mode": "rapido", "subproject_id": sub_id},
            headers=auth_headers,
        )
        assert stream_resp.status_code == 200
        events = [
            json.loads(line[5:].strip())
            for line in stream_resp.text.splitlines()
            if line.startswith("data:")
        ]
        types = [e["type"] for e in events]
        assert "init" in types
        assert "token" in types
        assert "done" in types
        done_ev = next(e for e in events if e["type"] == "done")
        assert done_ev["reply"] == "Hola desde Kikos v2"
        conv_id = done_ev["conversation"]["id"]

        # Verificar que el historial quedó guardado en SQLite
        conv = await client.get(f"/api/conversations/{conv_id}", headers=auth_headers)
        assert conv.status_code == 200
        msgs = conv.json()["messages"]
        assert len(msgs) == 2
        assert msgs[0]["role"] == "user"
        assert msgs[1]["content"] == "Hola desde Kikos v2"

        # 7. Modelos gratuitos + telemetría del sistema
        models_resp = await client.get("/api/models", headers=auth_headers)
        assert models_resp.status_code == 200
        assert len(models_resp.json()["models"]) == 1

        sys_resp = await client.get("/api/system/info", headers=auth_headers)
        assert sys_resp.status_code == 200
        assert "cpu_percent" in sys_resp.json()


@pytest.mark.asyncio
async def test_agent_tool_loop_and_approval_over_sse(tmp_path: Path):
    (tmp_path / "hello.py").write_text("print('kikos')\n", encoding="utf-8")
    app, _settings = _build_test_app(tmp_path)

    calls = {"n": 0}

    async def agent_complete(target, messages, read_timeout=None, tools=None) -> CompletionResult:
        calls["n"] += 1
        if calls["n"] == 1:
            return CompletionResult(
                content="",
                tool_calls=[
                    {
                        "id": "tc_1",
                        "type": "function",
                        "function": {"name": "read_file", "arguments": json.dumps({"path": "hello.py"})},
                    }
                ],
            )
        return CompletionResult(
            content="",
            tool_calls=[
                {
                    "id": "tc_2",
                    "type": "function",
                    "function": {
                        "name": "propose_file_write",
                        "arguments": json.dumps(
                            {"path": "hello.py", "content": "print('kikos v2')\n", "reason": "Actualizar saludo"}
                        ),
                    },
                }
            ],
        )

    async def agent_stream(target, messages, read_timeout=None, tools=None) -> AsyncIterator[dict]:
        yield {"type": "token", "text": "Propongo actualizar hello.py, pulsa Aprobar."}
        yield {"type": "done", "content": "Propongo actualizar hello.py, pulsa Aprobar.", "tool_calls": [], "redactions": 0}

    app.state.service.gateway.complete_async = agent_complete
    app.state.service.gateway.stream_complete = agent_stream

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        setup = await client.post("/api/auth/setup", json={"username": "jonas", "password": "SuperPassword123"})
        headers = {"Authorization": f"Bearer {setup.json()['token']}"}

        resp = await client.post(
            "/api/chat/stream",
            json={"prompt": "Lee hello.py y actualízalo a kikos v2", "agent_mode": True},
            headers=headers,
        )
        assert resp.status_code == 200
        events = [
            json.loads(line[5:].strip())
            for line in resp.text.splitlines()
            if line.startswith("data:")
        ]
        assert any(e["type"] == "tool_result" and e["tool"] == "read_file" for e in events)
        ap_ev = next(e for e in events if e["type"] == "approval_required")
        approval_id = ap_ev["approval"]["id"]

        # Antes de aprobar, el archivo NO debe haber cambiado
        assert (tmp_path / "hello.py").read_text(encoding="utf-8") == "print('kikos')\n"

        # Aprobar vía API -> aplica el cambio
        approved = await client.post(f"/api/approvals/{approval_id}/approve", headers=headers)
        assert approved.status_code == 200
        assert (tmp_path / "hello.py").read_text(encoding="utf-8") == "print('kikos v2')\n"

