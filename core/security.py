"""Capa de seguridad de Kikos AI: DLP (anti-fugas de secretos), sandbox de rutas,
rate-limiting de login y cabeceras HTTP de seguridad.
"""
from __future__ import annotations

import os
import re
import time
from collections import defaultdict, deque
from pathlib import Path
from typing import Deque, Dict, Iterable, List, Optional, Sequence, Tuple

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request


# =========================================================================
# 1. DLP / SECRET REDACTOR (nunca enviar claves o tokens a LLMs externos)
# =========================================================================

_SECRET_PATTERNS: Tuple[Tuple[str, re.Pattern], ...] = (
    (
        "private_key",
        re.compile(
            r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z0-9 ]*PRIVATE KEY-----",
            re.MULTILINE,
        ),
    ),
    ("google_api_key", re.compile(r"\bAIza[0-9A-Za-z\-_]{25,}\b")),
    ("github_token", re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9_]{20,}|github_pat_[A-Za-z0-9_]{20,})\b")),
    ("openrouter_key", re.compile(r"\bsk-or-v1-[A-Za-z0-9]{20,}\b")),
    ("openai_anthropic_key", re.compile(r"\bsk-(?:proj-|ant-)?[A-Za-z0-9\-_]{20,}\b")),
    ("groq_key", re.compile(r"\bgsk_[A-Za-z0-9]{20,}\b")),
    ("huggingface_key", re.compile(r"\bhf_[A-Za-z0-9]{20,}\b")),
    ("aws_access_key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("jwt_token", re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b")),
    (
        "bearer_header",
        re.compile(r"(?i)\b(Bearer\s+)[A-Za-z0-9\-._~+/]{16,}=*"),
    ),
    (
        "url_credentials",
        re.compile(r"(?i)([a-z][a-z0-9+.\-]*://[^:\s/@]+:)([^@\s/]+)(@)"),
    ),
    (
        "env_secret_assignment",
        re.compile(
            r"(?im)^(\s*(?:export\s+)?[A-Z0-9_]*(?:API_KEY|SECRET|PASSWORD|PASSWD|TOKEN|PRIVATE_KEY|ACCESS_KEY|AUTH_KEY)[A-Z0-9_]*\s*[:=]\s*['\"]?)([^\s'\"#]{8,})(['\"]?)"
        ),
    ),
)


class SecretRedactor:
    """Enmascara secretos, tokens y claves privadas antes de salir hacia APIs externas."""

    @classmethod
    def redact(cls, text: str) -> Tuple[str, int]:
        if not text:
            return text, 0
        total = 0
        out = text
        for name, pattern in _SECRET_PATTERNS:
            if name == "bearer_header":
                out, n = pattern.subn(r"\1[REDACTED_SECRET]", out)
            elif name == "url_credentials":
                out, n = pattern.subn(r"\1[REDACTED_SECRET]\3", out)
            elif name == "env_secret_assignment":
                out, n = pattern.subn(r"\1[REDACTED_SECRET]\3", out)
            else:
                out, n = pattern.subn("[REDACTED_SECRET]", out)
            total += n
        return out, total

    @classmethod
    def redact_messages(cls, messages: List[dict]) -> Tuple[List[dict], int]:
        """Devuelve una copia saneada de los mensajes chat/completions y el conteo de secretos filtrados."""
        total = 0
        sanitized: List[dict] = []
        for msg in messages:
            copy = dict(msg)
            content = copy.get("content")
            if isinstance(content, str):
                copy["content"], n = cls.redact(content)
                total += n
            elif isinstance(content, list):
                new_parts = []
                for part in content:
                    if isinstance(part, dict) and part.get("type") == "text" and isinstance(part.get("text"), str):
                        p_copy = dict(part)
                        p_copy["text"], n = cls.redact(p_copy["text"])
                        total += n
                        new_parts.append(p_copy)
                    else:
                        new_parts.append(part)
                copy["content"] = new_parts
            sanitized.append(copy)
        return sanitized, total


# =========================================================================
# 2. SANDBOX DE RUTAS Y BLOQUEO DE ARCHIVOS SENSIBLES
# =========================================================================

SENSITIVE_EXACT_NAMES = {
    ".env",
    ".netrc",
    ".npmrc",
    ".pypirc",
    ".kikos_secret",
    "id_rsa",
    "id_ed25519",
    "id_ecdsa",
    "id_dsa",
    "authorized_keys",
    "known_hosts",
    "shadow",
    "gshadow",
    "kikos_users.db",
    "kikos_users.db-wal",
    "kikos_users.db-shm",
    ".git-credentials",
    "credentials.json",
    "service-account.json",
    "secrets.json",
    "secrets.yaml",
    "secrets.yml",
}

SENSITIVE_EXTENSIONS = {
    ".pem",
    ".key",
    ".p12",
    ".pfx",
    ".jks",
    ".keystore",
    ".kdbx",
    ".gpg",
    ".asc",
}

SENSITIVE_DIRS = {
    ".ssh",
    ".aws",
    ".gnupg",
    ".kube",
    ".docker",
    ".password-store",
}

FORBIDDEN_ROOT_PREFIXES = (
    Path("/etc"),
    Path("/root"),
    Path("/proc"),
    Path("/sys"),
    Path("/dev"),
    Path("/boot"),
)

_SAFE_ENV_EXAMPLES = {".env.example", ".env.sample", ".env.template"}


def is_sensitive_path(path: Path) -> bool:
    """Devuelve True si el archivo o algún directorio padre contiene secretos o credenciales."""
    name_lower = path.name.lower()

    # Permitimos explícitamente plantillas de ejemplo
    if name_lower in _SAFE_ENV_EXAMPLES:
        return False

    if name_lower in SENSITIVE_EXACT_NAMES:
        return True
    if name_lower.startswith(".env."):
        return True
    if path.suffix.lower() in SENSITIVE_EXTENSIONS:
        return True
    if any(tok in name_lower for tok in ("secret", "credential", "private_key", "privkey")):
        if not name_lower.endswith((".py", ".js", ".ts", ".md", ".txt", ".cs", ".go", ".java")):
            return True

    parts_lower = {p.lower() for p in path.parts}
    if parts_lower & SENSITIVE_DIRS:
        return True
    # Bloqueamos .git/config y .git/hooks para evitar fuga de tokens remotos o RCE vía hooks
    if ".git" in parts_lower and name_lower in ("config", "credentials", "description") or ".git" in parts_lower and "hooks" in parts_lower:
        return True

    try:
        resolved = path.resolve(strict=False)
    except OSError:
        return True

    for forbidden in FORBIDDEN_ROOT_PREFIXES:
        try:
            resolved.relative_to(forbidden)
            return True
        except ValueError:
            continue

    return False


def is_within_roots(path: Path, allowed_roots: Sequence[Path]) -> bool:
    """Comprueba que `path` (ya resuelto, siguiendo symlinks) cae dentro de alguna raíz autorizada."""
    try:
        resolved = path.resolve(strict=False)
    except OSError:
        return False
    for root in allowed_roots:
        try:
            root_resolved = root.resolve(strict=False)
            resolved.relative_to(root_resolved)
            return True
        except (ValueError, OSError):
            continue
    return False


def resolve_allowed_path(
    raw_path: str,
    allowed_roots: Sequence[Path],
    default_root: Optional[Path] = None,
    allow_sensitive: bool = False,
) -> Path:
    """Resuelve una ruta de usuario/agente garantizando sandbox estricto anti-traversal y anti-symlink."""
    if not isinstance(raw_path, str) or not raw_path.strip():
        raise PermissionError("Ruta vacía o inválida.")
    if "\x00" in raw_path:
        raise PermissionError("La ruta contiene caracteres nulos.")

    candidate = Path(raw_path).expanduser()
    if not candidate.is_absolute():
        base = default_root or (allowed_roots[0] if allowed_roots else Path.cwd())
        candidate = base / candidate

    # Detectamos symlinks que apunten fuera del sandbox
    resolved = candidate.resolve(strict=False)
    if not is_within_roots(resolved, allowed_roots):
        raise PermissionError(f"Acceso denegado: '{raw_path}' está fuera de las carpetas autorizadas.")

    if not allow_sensitive and (is_sensitive_path(candidate) or is_sensitive_path(resolved)):
        raise PermissionError(f"Acceso denegado por seguridad: '{candidate.name}' es un archivo o ruta sensible.")

    return resolved


# =========================================================================
# 3. FILTRO DURO DE COMANDOS DESTRUCTIVOS (incluso antes de pedir permiso)
# =========================================================================

_CATASTROPHIC_COMMAND_PATTERNS: Tuple[re.Pattern, ...] = (
    re.compile(r"(?i)\brm\s+-[a-z]*r[a-z]*f[a-z]*\s+(?:/\s*$|/\*|~(?:/|\s|$)|\$HOME(?:/|\s|$)|\*(?:\s|$))"),
    re.compile(r"(?i)\brm\s+-[a-z]*f[a-z]*r[a-z]*\s+(?:/\s*$|/\*|~(?:/|\s|$)|\$HOME(?:/|\s|$)|\*(?:\s|$))"),
    re.compile(r"(?i)\brm\s+-[a-z]*rf[a-z]*\s+--no-preserve-root"),
    re.compile(r":\(\)\s*\{\s*:\|:\s*&\s*\}\s*;:"),  # fork bomb
    re.compile(r"(?i)\bmkfs(?:\.[a-z0-9]+)?\b"),
    re.compile(r"(?i)\bdd\b.*\bof=/dev/"),
    re.compile(r"(?i)\b(shutdown|reboot|poweroff|halt|init\s+0)\b"),
    re.compile(r"(?i)\b(curl|wget)\b[^|]*\|\s*(sh|bash|zsh|python|python3)\b"),
    re.compile(r"(?i)\bchmod\s+-R\s+777\s+/"),
    re.compile(r"(?i)/etc/shadow|/etc/passwd|~/.ssh|\.kikos_secret|kikos_users\.db"),
)


def is_catastrophic_command(command: str) -> Optional[str]:
    """Devuelve el motivo si el comando es catastrófico o intenta leer credenciales protegidas."""
    if not command or not command.strip():
        return "Comando vacío."
    for pattern in _CATASTROPHIC_COMMAND_PATTERNS:
        if pattern.search(command):
            return "Comando bloqueado por política de seguridad (patrón destructivo o acceso a credenciales)."
    return None


# =========================================================================
# 4. RATE LIMITER DE LOGIN + CABECERAS HTTP DE SEGURIDAD
# =========================================================================

class LoginRateLimiter:
    """Limita intentos fallidos de login por IP usando ventana deslizante."""

    def __init__(self, max_attempts: int = 8, window_seconds: int = 300):
        self.max_attempts = max_attempts
        self.window_seconds = window_seconds
        self._attempts: Dict[str, Deque[float]] = defaultdict(deque)

    def _prune(self, key: str, now: float) -> Deque[float]:
        bucket = self._attempts[key]
        cutoff = now - self.window_seconds
        while bucket and bucket[0] < cutoff:
            bucket.popleft()
        return bucket

    def check_allowed(self, key: str) -> Tuple[bool, int]:
        now = time.monotonic()
        bucket = self._prune(key, now)
        if len(bucket) >= self.max_attempts:
            retry_after = max(1, int(self.window_seconds - (now - bucket[0])))
            return False, retry_after
        return True, 0

    def record_failure(self, key: str) -> None:
        now = time.monotonic()
        bucket = self._prune(key, now)
        bucket.append(now)

    def record_success(self, key: str) -> None:
        self._attempts.pop(key, None)


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Inyecta cabeceras de defensa en profundidad en todas las respuestas HTTP."""

    async def dispatch(self, request: Request, call_next):
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault(
            "Permissions-Policy",
            "camera=(), geolocation=(), payment=(), usb=()",
        )
        response.headers.setdefault(
            "Content-Security-Policy",
            (
                "default-src 'self'; "
                "script-src 'self'; "
                "style-src 'self' 'unsafe-inline'; "
                "img-src 'self' data: blob:; "
                "connect-src 'self'; "
                "font-src 'self' data:; "
                "frame-ancestors 'none'; "
                "base-uri 'self'; "
                "form-action 'self'"
            ),
        )
        return response
