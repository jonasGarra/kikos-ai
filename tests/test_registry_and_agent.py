"""Pruebas del registro de modelos gratuitos (circuit breaker + fallback) y del agente con aprobaciones."""
from pathlib import Path

from core.agent_tools import AgentToolchain, parse_fallback_tool_call
from core.config import Settings
from router.model_registry import ModelRegistry, ModelTarget, _is_openrouter_free


def _test_settings(tmp_path: Path) -> Settings:
    return Settings(
        base_dir=tmp_path,
        data_dir=tmp_path / "data",
        secret_key="x" * 32,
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
        db_path=tmp_path / "data" / "chats.db",
        users_db_path=tmp_path / "data" / "users.db",
        audit_log_path=tmp_path / "data" / "audit.jsonl",
        workspaces_dir=tmp_path / "workspaces",
        frontend_dir=tmp_path / "frontend",
        log_dir=tmp_path / "logs",
        allowed_origins=("http://127.0.0.1:8000",),
        agent_enabled=True,
        agent_allowed_paths=(tmp_path,),
        agent_allow_write=True,
        agent_allow_shell=True,
    )


def test_openrouter_free_filter():
    assert _is_openrouter_free({"id": "meta-llama/llama-3.3-70b-instruct:free"}) is True
    assert _is_openrouter_free({"id": "custom/zero", "pricing": {"prompt": "0", "completion": "0"}}) is True
    assert _is_openrouter_free({"id": "openai/gpt-4o", "pricing": {"prompt": "0.005", "completion": "0.015"}}) is False


def test_registry_circuit_breaker_rotates_on_rate_limit(tmp_path: Path):
    reg = ModelRegistry(_test_settings(tmp_path))
    m1 = ModelTarget(
        uid="groq:llama-3.3-70b",
        provider="groq",
        model_id="llama-3.3-70b",
        display_name="Groq 70B",
        chat_url="https://api.groq.com/openai/v1/chat/completions",
        capabilities={"coding", "fast", "general"},
        priority=90,
    )
    m2 = ModelTarget(
        uid="openrouter:qwen-coder:free",
        provider="openrouter",
        model_id="qwen-coder:free",
        display_name="Qwen Coder (Free)",
        chat_url="https://openrouter.ai/api/v1/chat/completions",
        capabilities={"coding", "general"},
        priority=80,
    )
    reg.register_custom_targets([m1, m2])

    chain1 = reg.select_chain(task="coding", mode="pensativo")
    assert chain1[0].uid == "groq:llama-3.3-70b"

    # Simulamos 429 en Groq -> entra en cooldown y el router elige inmediatamente OpenRouter
    reg.record_failure("groq:llama-3.3-70b", "rate_limited")
    assert m1.is_healthy() is False
    chain2 = reg.select_chain(task="coding", mode="pensativo")
    assert chain2[0].uid == "openrouter:qwen-coder:free"


def test_agent_read_only_and_human_approval_flow(tmp_path: Path):
    (tmp_path / "app.py").write_text("def suma(a, b):\n    return a + b\n", encoding="utf-8")
    (tmp_path / ".env").write_text("SECRET_TOKEN=super_secret_123456", encoding="utf-8")

    agent = AgentToolchain(allowed_paths=[tmp_path], audit_log_path=tmp_path / "audit.jsonl")

    # Lectura normal OK
    res_read, ap = agent.execute_tool("jonas", "read_file", {"path": "app.py"})
    assert ap is None
    assert res_read["status"] == "ok"
    assert "def suma" in res_read["content"]

    # Lectura de .env bloqueada
    res_env, _ = agent.execute_tool("jonas", "read_file", {"path": ".env"})
    assert res_env["status"] == "blocked"

    # Propuesta de escritura NO toca el disco hasta aprobar
    res_prop, pending = agent.execute_tool(
        "jonas",
        "propose_file_write",
        {"path": "nuevo.txt", "content": "hola kikos", "reason": "Crear archivo de prueba"},
    )
    assert res_prop["status"] == "approval_required"
    assert pending is not None
    assert not (tmp_path / "nuevo.txt").exists()

    # Al aprobar, escribe realmente en disco
    approved = agent.approve(pending.id, "jonas")
    assert approved["status"] == "approved"
    assert (tmp_path / "nuevo.txt").read_text(encoding="utf-8") == "hola kikos"

    # Propuesta de shell rechazada NO ejecuta nada
    _, pending_cmd = agent.execute_tool(
        "jonas",
        "propose_shell_command",
        {"command": "echo hola > no_debe_existir.txt", "cwd": ".", "reason": "test"},
    )
    assert pending_cmd is not None
    rejected = agent.reject(pending_cmd.id, "jonas")
    assert rejected["status"] == "rejected"
    assert not (tmp_path / "no_debe_existir.txt").exists()

    # Telemetría segura del sistema funciona
    sys_info, _ = agent.execute_tool("jonas", "system_info", {})
    assert sys_info["status"] == "ok"
    assert "cpu_percent" in sys_info
    assert "ram_percent" in sys_info


def test_parse_fallback_tool_call():
    raw = 'Voy a revisar el archivo:\n```kikos-tool\n{"tool": "read_file", "args": {"path": "README.md"}}\n```'
    parsed = parse_fallback_tool_call(raw)
    assert parsed == ("read_file", {"path": "README.md"})
