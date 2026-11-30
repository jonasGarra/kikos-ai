"""Agente local sandboxed de Kikos AI (estilo Claude Code / Antigravity).

Principios de seguridad estrictos:
  1. Solo accede a carpetas explícitamente autorizadas (`allowed_paths`).
  2. Rechaza symlinks que escapen del sandbox y bloquea archivos sensibles (.env, claves, ~/.ssh...).
  3. Toda salida hacia el LLM pasa por `SecretRedactor` (DLP) para evitar fugas.
  4. Las herramientas de solo lectura (`list_directory`, `read_file`, `search_files`, `git_inspect`,
     `system_info`) se ejecutan automáticamente.
  5. Las herramientas de escritura o terminal (`propose_file_write`, `propose_shell_command`)
     NUNCA se ejecutan solas: generan una solicitud con vista previa de diff/comando y requieren
     aprobación explícita del usuario en la interfaz.
  6. Cada acción queda registrada en `agent_audit.jsonl`.
"""
from __future__ import annotations

import difflib
import json
import os
import platform
import re
import secrets
import subprocess
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import psutil

from core.security import (
    SecretRedactor,
    is_catastrophic_command,
    is_sensitive_path,
    resolve_allowed_path,
)

APPROVAL_TTL_SECONDS = 600
MAX_READ_LINES = 300
MAX_OUTPUT_CHARS = 18000
MAX_SEARCH_HITS = 40
SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv", "dist", "build", ".pytest_cache"}


TOOL_SCHEMAS: List[dict] = [
    {
        "type": "function",
        "function": {
            "name": "list_directory",
            "description": "Lista carpetas y archivos dentro de una ruta autorizada del workspace.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Ruta relativa o absoluta autorizada (por defecto '.')"},
                    "max_depth": {"type": "integer", "description": "Profundidad máxima (1 a 3)", "default": 2},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_file",
            "description": "Lee un archivo de código o texto con números de línea (nunca lee secretos ni archivos sensibles).",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Ruta del archivo a leer"},
                    "start_line": {"type": "integer", "default": 1},
                    "end_line": {"type": "integer", "default": 200},
                },
                "required": ["path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_files",
            "description": "Busca un texto o patrón regex en los archivos de código de una carpeta autorizada.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Texto o expresión regular a buscar"},
                    "path": {"type": "string", "description": "Carpeta donde buscar (por defecto '.')", "default": "."},
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "git_inspect",
            "description": "Inspecciona el estado de Git en solo lectura (status, diff o log).",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "default": "."},
                    "action": {"type": "string", "enum": ["status", "diff", "log"], "default": "status"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "system_info",
            "description": "Obtiene telemetría segura del sistema local (OS, CPU, RAM, disco, uptime y estado de contenedores Docker sin variables de entorno).",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "propose_file_write",
            "description": "Propone crear o modificar un archivo dentro del workspace autorizado. NO escribe hasta que el usuario pulsa Aprobar.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Ruta del archivo a crear o editar"},
                    "content": {"type": "string", "description": "Contenido completo propuesto del archivo"},
                    "reason": {"type": "string", "description": "Explicación breve del cambio"},
                },
                "required": ["path", "content", "reason"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "propose_shell_command",
            "description": "Propone ejecutar un comando de terminal dentro de una carpeta autorizada. NO se ejecuta hasta que el usuario pulsa Aprobar.",
            "parameters": {
                "type": "object",
                "properties": {
                    "command": {"type": "string", "description": "Comando de shell a ejecutar"},
                    "cwd": {"type": "string", "description": "Directorio de trabajo autorizado", "default": "."},
                    "reason": {"type": "string", "description": "Para qué sirve este comando"},
                },
                "required": ["command", "reason"],
            },
        },
    },
]

AGENT_SYSTEM_ADDENDUM = (
    "\n\nMODO AGENTE DEL SISTEMA ACTIVO:\n"
    "Tienes acceso a herramientas seguras para inspeccionar el workspace autorizado y el sistema local "
    "(`list_directory`, `read_file`, `search_files`, `git_inspect`, `system_info`) y para proponer cambios "
    "con aprobación humana (`propose_file_write`, `propose_shell_command`).\n"
    "Reglas:\n"
    "- Cuando el usuario pregunte sobre archivos del proyecto, código local, git o estado del sistema, "
    "USA las herramientas en lugar de inventar datos.\n"
    "- Nunca intentes leer `.env`, claves privadas ni credenciales.\n"
    "- Para editar archivos o ejecutar comandos, usa siempre `propose_file_write` o `propose_shell_command`.\n"
    "- Si tu modelo no dispone de function calling nativo, puedes invocar una herramienta respondiendo "
    "exclusivamente con un bloque JSON así:\n"
    "```kikos-tool\n{\"tool\": \"read_file\", \"args\": {\"path\": \"README.md\"}}\n```"
)


@dataclass
class PendingApproval:
    id: str
    kind: str                       # "file_write" | "shell_command"
    username: str
    created_at: float
    expires_at: float
    reason: str
    summary: str
    payload: Dict[str, Any]
    preview: str                    # diff unificado o comando + cwd
    status: str = "pending"         # "pending" | "approved" | "rejected" | "expired"
    result: Optional[dict] = None

    def to_public_dict(self) -> dict:
        return {
            "id": self.id,
            "kind": self.kind,
            "reason": self.reason,
            "summary": self.summary,
            "preview": self.preview,
            "status": self.status,
            "expires_in": max(0, int(self.expires_at - time.monotonic())),
            "result": self.result,
        }


class AgentToolchain:
    def __init__(
        self,
        allowed_paths: Sequence[Path],
        audit_log_path: Path,
        allow_write: bool = True,
        allow_shell: bool = True,
    ):
        self.allowed_paths = tuple(p.resolve() for p in allowed_paths)
        self.default_root = self.allowed_paths[0]
        self.audit_log_path = Path(audit_log_path)
        self.audit_log_path.parent.mkdir(parents=True, exist_ok=True)
        self.allow_write = allow_write
        self.allow_shell = allow_shell
        self._approvals: Dict[str, PendingApproval] = {}

    def available_schemas(self) -> List[dict]:
        schemas = []
        for s in TOOL_SCHEMAS:
            name = s["function"]["name"]
            if name == "propose_file_write" and not self.allow_write:
                continue
            if name == "propose_shell_command" and not self.allow_shell:
                continue
            schemas.append(s)
        return schemas

    def config_summary(self) -> dict:
        return {
            "allowed_paths": [str(p) for p in self.allowed_paths],
            "allow_write": self.allow_write,
            "allow_shell": self.allow_shell,
            "tools": [s["function"]["name"] for s in self.available_schemas()],
        }

    def _audit(self, username: str, tool: str, status: str, detail: str) -> None:
        safe_detail, _ = SecretRedactor.redact(detail[:400])
        entry = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "user": username,
            "tool": tool,
            "status": status,
            "detail": safe_detail,
        }
        try:
            with self.audit_log_path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(entry, ensure_ascii=False) + "\n")
        except OSError:
            pass

    def recent_audit(self, limit: int = 40) -> List[dict]:
        if not self.audit_log_path.is_file():
            return []
        try:
            lines = self.audit_log_path.read_text(encoding="utf-8").splitlines()[-limit:]
            return [json.loads(line) for line in reversed(lines) if line.strip()]
        except Exception:
            return []

    def _prune_approvals(self) -> None:
        now = time.monotonic()
        for ap in self._approvals.values():
            if ap.status == "pending" and now >= ap.expires_at:
                ap.status = "expired"

    def list_approvals(self, username: str) -> List[dict]:
        self._prune_approvals()
        return [
            ap.to_public_dict()
            for ap in reversed(list(self._approvals.values()))
            if ap.username == username
        ][:20]

    # ---------- Ejecución segura de herramientas ----------
    def execute_tool(self, username: str, name: str, args: Dict[str, Any]) -> Tuple[dict, Optional[PendingApproval]]:
        """Ejecuta herramientas de lectura o crea una aprobación pendiente para escritura/shell."""
        args = args if isinstance(args, dict) else {}
        try:
            if name == "list_directory":
                out = self._tool_list_directory(str(args.get("path") or "."), int(args.get("max_depth") or 2))
                self._audit(username, name, "ok", str(args.get("path") or "."))
                return out, None
            if name == "read_file":
                out = self._tool_read_file(
                    str(args.get("path") or ""),
                    int(args.get("start_line") or 1),
                    int(args.get("end_line") or 200),
                )
                self._audit(username, name, "ok", str(args.get("path") or ""))
                return out, None
            if name == "search_files":
                out = self._tool_search_files(str(args.get("query") or ""), str(args.get("path") or "."))
                self._audit(username, name, "ok", f"query={args.get('query')} path={args.get('path', '.')}")
                return out, None
            if name == "git_inspect":
                out = self._tool_git_inspect(str(args.get("path") or "."), str(args.get("action") or "status"))
                self._audit(username, name, "ok", f"{args.get('action', 'status')} @ {args.get('path', '.')}")
                return out, None
            if name == "system_info":
                out = self.get_system_info()
                self._audit(username, name, "ok", "telemetry")
                return out, None
            if name == "propose_file_write":
                if not self.allow_write:
                    raise PermissionError("La escritura de archivos está desactivada en la configuración.")
                approval = self._propose_file_write(
                    username,
                    str(args.get("path") or ""),
                    str(args.get("content") or ""),
                    str(args.get("reason") or "Modificación propuesta por Kikos AI"),
                )
                self._audit(username, name, "pending_approval", approval.summary)
                return {
                    "status": "approval_required",
                    "approval_id": approval.id,
                    "message": "Acción en espera de aprobación del usuario en la interfaz.",
                    "summary": approval.summary,
                }, approval
            if name == "propose_shell_command":
                if not self.allow_shell:
                    raise PermissionError("La ejecución de comandos está desactivada en la configuración.")
                approval = self._propose_shell_command(
                    username,
                    str(args.get("command") or ""),
                    str(args.get("cwd") or "."),
                    str(args.get("reason") or "Comando propuesto por Kikos AI"),
                )
                self._audit(username, name, "pending_approval", approval.summary)
                return {
                    "status": "approval_required",
                    "approval_id": approval.id,
                    "message": "Comando en espera de aprobación del usuario en la interfaz.",
                    "summary": approval.summary,
                }, approval

            raise ValueError(f"Herramienta desconocida: {name}")
        except PermissionError as exc:
            self._audit(username, name, "blocked", str(exc))
            return {"status": "blocked", "error": str(exc)}, None
        except Exception as exc:
            self._audit(username, name, "error", str(exc))
            return {"status": "error", "error": str(exc)}, None

    def _tool_list_directory(self, raw_path: str, max_depth: int = 2) -> dict:
        max_depth = max(1, min(max_depth, 3))
        target = resolve_allowed_path(raw_path, self.allowed_paths, self.default_root)
        if not target.is_dir():
            raise ValueError(f"'{raw_path}' no es una carpeta existente.")
        entries: List[str] = []
        base_depth = len(target.parts)
        for root, dirs, files in os.walk(target, followlinks=False):
            cur = Path(root)
            depth = len(cur.parts) - base_depth
            dirs[:] = sorted(
                d for d in dirs
                if d not in SKIP_DIRS and not d.startswith(".") and not (cur / d).is_symlink()
                and not is_sensitive_path(cur / d)
            )
            if depth >= max_depth:
                dirs[:] = []
            for d in dirs:
                rel = (cur / d).relative_to(target).as_posix()
                entries.append(rel + "/")
            for f in sorted(files):
                fp = cur / f
                if fp.is_symlink() or is_sensitive_path(fp):
                    continue
                rel = fp.relative_to(target).as_posix()
                entries.append(rel)
                if len(entries) >= 200:
                    break
            if len(entries) >= 200:
                break
        return {"status": "ok", "path": str(target), "entries": entries, "truncated": len(entries) >= 200}

    def _tool_read_file(self, raw_path: str, start_line: int = 1, end_line: int = 200) -> dict:
        target = resolve_allowed_path(raw_path, self.allowed_paths, self.default_root)
        if not target.is_file():
            raise ValueError(f"El archivo '{raw_path}' no existe.")
        if target.stat().st_size > 512_000:
            raise ValueError("El archivo supera el límite seguro de 512 KB.")
        text = target.read_text(encoding="utf-8", errors="replace")
        lines = text.splitlines()
        start = max(1, start_line)
        end = min(len(lines), max(start, min(end_line, start + MAX_READ_LINES - 1)))
        snippet = "\n".join(f"{idx}: {lines[idx - 1]}" for idx in range(start, end + 1))
        safe_snippet, redactions = SecretRedactor.redact(snippet)
        if len(safe_snippet) > MAX_OUTPUT_CHARS:
            safe_snippet = safe_snippet[:MAX_OUTPUT_CHARS] + "\n... [recortado]"
        return {
            "status": "ok",
            "path": str(target),
            "start_line": start,
            "end_line": end,
            "total_lines": len(lines),
            "redactions": redactions,
            "content": safe_snippet,
        }

    def _tool_search_files(self, query: str, raw_path: str = ".") -> dict:
        if not query or len(query) > 200:
            raise ValueError("Consulta de búsqueda inválida.")
        target = resolve_allowed_path(raw_path, self.allowed_paths, self.default_root)
        if not target.is_dir():
            raise ValueError(f"'{raw_path}' no es un directorio válido.")
        try:
            pattern = re.compile(query, re.IGNORECASE)
        except re.error:
            pattern = re.compile(re.escape(query), re.IGNORECASE)

        hits: List[dict] = []
        redactions_total = 0
        for root, dirs, files in os.walk(target, followlinks=False):
            cur = Path(root)
            dirs[:] = sorted(
                d for d in dirs
                if d not in SKIP_DIRS and not d.startswith(".") and not (cur / d).is_symlink()
                and not is_sensitive_path(cur / d)
            )
            for fname in sorted(files):
                fp = cur / fname
                if fp.is_symlink() or is_sensitive_path(fp):
                    continue
                try:
                    if fp.stat().st_size > 250_000:
                        continue
                    lines = fp.read_text(encoding="utf-8").splitlines()
                except (OSError, UnicodeDecodeError):
                    continue
                for line_no, line in enumerate(lines, 1):
                    if pattern.search(line):
                        clean_line, n = SecretRedactor.redact(line.strip()[:220])
                        redactions_total += n
                        hits.append({
                            "file": fp.relative_to(target).as_posix(),
                            "line": line_no,
                            "text": clean_line,
                        })
                        if len(hits) >= MAX_SEARCH_HITS:
                            return {"status": "ok", "hits": hits, "truncated": True, "redactions": redactions_total}
        return {"status": "ok", "hits": hits, "truncated": False, "redactions": redactions_total}

    def _tool_git_inspect(self, raw_path: str = ".", action: str = "status") -> dict:
        target = resolve_allowed_path(raw_path, self.allowed_paths, self.default_root)
        cwd = target if target.is_dir() else target.parent
        cmd_map = {
            "status": ["git", "status", "--short", "--branch"],
            "diff": ["git", "diff", "--stat", "-p"],
            "log": ["git", "log", "-n", "12", "--oneline", "--decorate"],
        }
        cmd = cmd_map.get(action, cmd_map["status"])
        proc = subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True, timeout=10)
        raw_out = (proc.stdout or "") + (("\n" + proc.stderr) if proc.stderr else "")
        safe_out, redactions = SecretRedactor.redact(raw_out[:MAX_OUTPUT_CHARS])
        return {
            "status": "ok" if proc.returncode == 0 else "error",
            "action": action,
            "cwd": str(cwd),
            "output": safe_out.strip() or "(sin cambios)",
            "redactions": redactions,
        }

    def get_system_info(self) -> dict:
        """Telemetría segura del equipo (CPU, RAM, disco, uptime y contenedores Docker activos)."""
        vm = psutil.virtual_memory()
        disk = psutil.disk_usage(str(self.default_root))
        cpu_pct = psutil.cpu_percent(interval=0.1)
        uptime_s = int(time.time() - psutil.boot_time())

        # Temperaturas si el kernel las expone (útil en Linux / PS4)
        temps: Dict[str, float] = {}
        try:
            sensors = psutil.sensors_temperatures() or {}
            for sensor_name, readings in list(sensors.items())[:4]:
                if readings and readings[0].current is not None:
                    temps[sensor_name] = round(readings[0].current, 1)
        except Exception:
            pass

        # Estado básico de contenedores Docker (solo nombre y estado, NUNCA inspect/env)
        docker_containers: List[dict] = []
        try:
            proc = subprocess.run(
                ["docker", "ps", "--format", "{{.Names}}|{{.Status}}|{{.Image}}"],
                capture_output=True,
                text=True,
                timeout=3,
            )
            if proc.returncode == 0:
                for line in proc.stdout.splitlines():
                    parts = line.split("|")
                    if len(parts) == 3:
                        docker_containers.append({"name": parts[0], "status": parts[1], "image": parts[2]})
        except Exception:
            pass

        return {
            "status": "ok",
            "os": f"{platform.system()} {platform.release()} ({platform.machine()})",
            "python": platform.python_version(),
            "cpu_percent": round(cpu_pct, 1),
            "cpu_cores": psutil.cpu_count(logical=True),
            "ram_used_gb": round(vm.used / (1024**3), 2),
            "ram_total_gb": round(vm.total / (1024**3), 2),
            "ram_percent": round(vm.percent, 1),
            "disk_used_gb": round(disk.used / (1024**3), 2),
            "disk_total_gb": round(disk.total / (1024**3), 2),
            "disk_percent": round(disk.percent, 1),
            "uptime_hours": round(uptime_s / 3600, 1),
            "temperatures_c": temps,
            "docker_containers": docker_containers,
        }

    # ---------- Propuestas con aprobación humana ----------
    def _propose_file_write(self, username: str, raw_path: str, content: str, reason: str) -> PendingApproval:
        target = resolve_allowed_path(raw_path, self.allowed_paths, self.default_root)
        if len(content) > 300_000:
            raise ValueError("El archivo propuesto supera el límite de 300 KB.")
        old_lines = target.read_text(encoding="utf-8", errors="replace").splitlines(keepends=True) if target.is_file() else []
        new_lines = content.splitlines(keepends=True)
        diff = "".join(
            difflib.unified_diff(
                old_lines,
                new_lines,
                fromfile=f"a/{target.name}" if old_lines else "/dev/null",
                tofile=f"b/{target.name}",
                n=3,
            )
        )
        if not diff:
            diff = "(Sin diferencias respecto al archivo actual)"
        safe_diff, _ = SecretRedactor.redact(diff[:12000])
        now = time.monotonic()
        ap = PendingApproval(
            id="ap_" + secrets.token_hex(8),
            kind="file_write",
            username=username,
            created_at=now,
            expires_at=now + APPROVAL_TTL_SECONDS,
            reason=reason[:300],
            summary=f"{'Editar' if target.is_file() else 'Crear'} archivo: {target}",
            payload={"path": str(target), "content": content},
            preview=safe_diff,
        )
        self._approvals[ap.id] = ap
        return ap

    def _propose_shell_command(self, username: str, command: str, raw_cwd: str, reason: str) -> PendingApproval:
        block_reason = is_catastrophic_command(command)
        if block_reason:
            raise PermissionError(block_reason)
        cwd = resolve_allowed_path(raw_cwd or ".", self.allowed_paths, self.default_root)
        if not cwd.is_dir():
            raise ValueError(f"El directorio de trabajo '{raw_cwd}' no existe.")
        now = time.monotonic()
        ap = PendingApproval(
            id="ap_" + secrets.token_hex(8),
            kind="shell_command",
            username=username,
            created_at=now,
            expires_at=now + APPROVAL_TTL_SECONDS,
            reason=reason[:300],
            summary=f"Ejecutar en {cwd}: {command[:120]}",
            payload={"command": command, "cwd": str(cwd)},
            preview=f"$ cd {cwd}\n$ {command}",
        )
        self._approvals[ap.id] = ap
        return ap

    def approve(self, approval_id: str, username: str) -> dict:
        self._prune_approvals()
        ap = self._approvals.get(approval_id)
        if not ap or ap.username != username:
            raise KeyError("Solicitud de aprobación no encontrada.")
        if ap.status != "pending":
            raise ValueError(f"La solicitud ya no está pendiente (estado: {ap.status}).")

        if ap.kind == "file_write":
            target = resolve_allowed_path(ap.payload["path"], self.allowed_paths, self.default_root)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(ap.payload["content"], encoding="utf-8")
            ap.status = "approved"
            ap.result = {"status": "ok", "path": str(target), "bytes": len(ap.payload["content"].encode("utf-8"))}
            self._audit(username, "approve_file_write", "ok", str(target))
            return ap.to_public_dict()

        if ap.kind == "shell_command":
            cmd = ap.payload["command"]
            block_reason = is_catastrophic_command(cmd)
            if block_reason:
                ap.status = "rejected"
                raise PermissionError(block_reason)
            cwd = resolve_allowed_path(ap.payload["cwd"], self.allowed_paths, self.default_root)
            # Entorno mínimo saneado (no filtramos API keys de Kikos AI al subproceso)
            clean_env = {
                k: v for k, v in os.environ.items()
                if not any(s in k.upper() for s in ("API_KEY", "SECRET", "TOKEN", "PASSWORD", "PASS"))
            }
            try:
                proc = subprocess.run(
                    cmd,
                    shell=True,
                    cwd=str(cwd),
                    env=clean_env,
                    capture_output=True,
                    text=True,
                    timeout=30,
                )
                combined = (proc.stdout or "") + (("\n[stderr]\n" + proc.stderr) if proc.stderr else "")
                safe_out, redactions = SecretRedactor.redact(combined[:MAX_OUTPUT_CHARS])
                ap.status = "approved"
                ap.result = {
                    "status": "ok" if proc.returncode == 0 else "error",
                    "exit_code": proc.returncode,
                    "output": safe_out.strip() or "(sin salida)",
                    "redactions": redactions,
                }
                self._audit(username, "approve_shell_command", f"exit={proc.returncode}", cmd)
            except subprocess.TimeoutExpired:
                ap.status = "approved"
                ap.result = {"status": "timeout", "exit_code": -1, "output": "El comando excedió el límite de 30 segundos."}
                self._audit(username, "approve_shell_command", "timeout", cmd)
            return ap.to_public_dict()

        raise ValueError("Tipo de aprobación no soportado.")

    def reject(self, approval_id: str, username: str) -> dict:
        self._prune_approvals()
        ap = self._approvals.get(approval_id)
        if not ap or ap.username != username:
            raise KeyError("Solicitud de aprobación no encontrada.")
        if ap.status != "pending":
            raise ValueError(f"La solicitud ya no está pendiente (estado: {ap.status}).")
        ap.status = "rejected"
        ap.result = {"status": "rejected", "message": "Rechazado por el usuario."}
        self._audit(username, f"reject_{ap.kind}", "rejected", ap.summary)
        return ap.to_public_dict()


# ---------- Parser fallback para modelos gratis sin function calling nativo ----------
_TOOL_BLOCK_RE = re.compile(r"```kikos-tool\s*(\{[\s\S]*?\})\s*```", re.IGNORECASE)


def parse_fallback_tool_call(text: str) -> Optional[Tuple[str, Dict[str, Any]]]:
    """Extrae una invocación de herramienta si un modelo sin native tools devuelve un bloque ```kikos-tool```."""
    match = _TOOL_BLOCK_RE.search(text or "")
    if not match:
        return None
    try:
        obj = json.loads(match.group(1))
        tool = obj.get("tool")
        args = obj.get("args") or {}
        if isinstance(tool, str) and isinstance(args, dict):
            return tool, args
    except ValueError:
        return None
    return None
