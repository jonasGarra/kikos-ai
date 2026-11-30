"""Configuración centralizada de Kikos AI.

Lee variables desde `.env` ANTES de inicializar seguridad, proveedores y agente.
Si `KIKOS_SECRET_KEY` no está definida, genera y persiste una clave criptográfica
aleatoria en `data/.kikos_secret` con permisos 0600 (nunca usa una clave fija).
"""
from __future__ import annotations

import os
import secrets
from dataclasses import dataclass
from pathlib import Path
from typing import Tuple

TEXT_EXTENSIONS = (
    ".md", ".txt", ".java", ".cs", ".py", ".sql", ".json", ".js", ".ts", ".tsx", ".jsx",
    ".html", ".css", ".sh", ".go", ".rs", ".cpp", ".c", ".h", ".yaml", ".yml", ".toml", ".xml", ".ps1",
)
IMAGE_TYPES = ("png", "jpeg", "webp", "gif")


def _load_env_file(path: Path) -> None:
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        cleaned = value.strip()
        if len(cleaned) >= 2 and cleaned[0] == cleaned[-1] and cleaned[0] in ("'", '"'):
            cleaned = cleaned[1:-1]
        os.environ.setdefault(key.strip(), cleaned)


def _number(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, default))
    except ValueError:
        return float(default)


def _flag(name: str, default: bool = False) -> bool:
    value = os.environ.get(name)
    if value is None or value.strip() == "":
        return default
    return value.strip().lower() in ("1", "true", "yes", "si", "sí", "on")


def _load_or_create_secret_key(data_dir: Path) -> str:
    env_key = os.environ.get("KIKOS_SECRET_KEY", "").strip()
    if env_key and len(env_key) >= 16:
        return env_key
    data_dir.mkdir(parents=True, exist_ok=True)
    secret_file = data_dir / ".kikos_secret"
    if secret_file.is_file():
        saved = secret_file.read_text(encoding="utf-8").strip()
        if len(saved) >= 32:
            return saved
    generated = secrets.token_hex(32)
    secret_file.write_text(generated, encoding="utf-8")
    try:
        os.chmod(secret_file, 0o600)
    except OSError:
        pass
    return generated


def _parse_allowed_paths(raw: str, base_dir: Path) -> Tuple[Path, ...]:
    if not raw.strip():
        return (base_dir.resolve(),)
    paths = []
    for item in raw.split(","):
        cleaned = item.strip()
        if not cleaned:
            continue
        p = Path(cleaned).expanduser().resolve()
        if p == Path("/"):
            # Nunca permitimos la raíz completa del sistema por accidente
            continue
        paths.append(p)
    return tuple(dict.fromkeys(paths)) or (base_dir.resolve(),)


@dataclass(frozen=True)
class Settings:
    base_dir: Path
    data_dir: Path
    secret_key: str
    admin_user: str
    admin_pass: str
    # Gateway OmniRoute + proveedores gratuitos directos
    gateway_url: str
    gateway_api_key: str
    openrouter_api_key: str
    groq_api_key: str
    gemini_api_key: str
    cerebras_api_key: str
    ollama_url: str
    # Timeouts
    connect_timeout: float
    read_timeout: float
    total_timeout: float
    # Seguridad y rutas
    auth_required: bool
    db_path: Path
    users_db_path: Path
    audit_log_path: Path
    workspaces_dir: Path
    frontend_dir: Path
    log_dir: Path
    allowed_origins: Tuple[str, ...]
    # Agente del sistema (estilo Claude Code / Antigravity)
    agent_enabled: bool
    agent_allowed_paths: Tuple[Path, ...]
    agent_allow_write: bool
    agent_allow_shell: bool
    # Límites de entrada y de contexto
    max_prompt_chars: int = 24000
    max_text_attachments: int = 8
    max_text_attachment_chars: int = 200000
    max_images: int = 3
    max_image_chars: int = 6000000          # data-URL en base64 (~4,5 MB)
    history_max_messages: int = 24
    history_max_chars: int = 30000
    context_max_chars: int = 60000
    context_max_file_bytes: int = 100000
    long_context_chars: int = 20000

    @classmethod
    def from_env(cls) -> "Settings":
        base = Path(os.environ.get("KIKOS_HOME", ".")).resolve()
        _load_env_file(base / ".env")
        data_dir = Path(os.environ.get("KIKOS_DATA_DIR", base / "data")).resolve()
        data_dir.mkdir(parents=True, exist_ok=True)

        origins = os.environ.get(
            "KIKOS_ALLOWED_ORIGINS",
            "http://127.0.0.1:8000,http://localhost:8000",
        )
        secret_key = _load_or_create_secret_key(data_dir)
        allowed_paths = _parse_allowed_paths(os.environ.get("KIKOS_ALLOWED_PATHS", ""), base)

        return cls(
            base_dir=base,
            data_dir=data_dir,
            secret_key=secret_key,
            admin_user=os.environ.get("KIKOS_ADMIN_USER", "").strip(),
            admin_pass=os.environ.get("KIKOS_ADMIN_PASS", "").strip(),
            gateway_url=os.environ.get("KIKOS_GATEWAY_URL", "http://127.0.0.1:8001/v1/chat/completions").strip(),
            gateway_api_key=os.environ.get("KIKOS_GATEWAY_API_KEY", "").strip(),
            openrouter_api_key=os.environ.get("OPENROUTER_API_KEY", "").strip(),
            groq_api_key=os.environ.get("GROQ_API_KEY", "").strip(),
            gemini_api_key=os.environ.get("GEMINI_API_KEY", "").strip(),
            cerebras_api_key=os.environ.get("CEREBRAS_API_KEY", "").strip(),
            ollama_url=os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434").strip().rstrip("/"),
            connect_timeout=_number("KIKOS_CONNECT_TIMEOUT", 5),
            read_timeout=_number("KIKOS_READ_TIMEOUT", 90),
            total_timeout=_number("KIKOS_TOTAL_TIMEOUT", 150),
            auth_required=_flag("KIKOS_AUTH_REQUIRED", True),
            db_path=Path(os.environ.get("KIKOS_DB_PATH", data_dir / "kikos_chats.db")),
            users_db_path=Path(os.environ.get("KIKOS_USERS_DB_PATH", data_dir / "kikos_users.db")),
            audit_log_path=Path(os.environ.get("KIKOS_AUDIT_LOG_PATH", data_dir / "agent_audit.jsonl")),
            workspaces_dir=Path(os.environ.get("KIKOS_WORKSPACES_DIR", base / "core" / "memory" / "workspaces")),
            frontend_dir=Path(os.environ.get("KIKOS_FRONTEND_DIR", base / "frontend")),
            log_dir=Path(os.environ.get("KIKOS_LOG_DIR", base / "logs")),
            allowed_origins=tuple(o.strip() for o in origins.split(",") if o.strip()),
            agent_enabled=_flag("KIKOS_AGENT_ENABLED", True),
            agent_allowed_paths=allowed_paths,
            agent_allow_write=_flag("KIKOS_AGENT_ALLOW_WRITE", True),
            agent_allow_shell=_flag("KIKOS_AGENT_ALLOW_SHELL", True),
        )
