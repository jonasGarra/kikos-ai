"""Lanzador de aplicación de escritorio nativa para Kikos AI (pywebview + FastAPI local).

Uso:
    python desktop.py

- Arranca el servidor FastAPI en 127.0.0.1 en un puerto libre (8000 por defecto).
- Abre Kikos AI en una ventana nativa de escritorio con pywebview.
- Si pywebview no está instalado, abre automáticamente el navegador del sistema.
"""
from __future__ import annotations

import os
import socket
import threading
import time
import urllib.request
import webbrowser

import uvicorn


def _find_free_port(preferred: int = 8000) -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        if s.connect_ex(("127.0.0.1", preferred)) != 0:
            return preferred
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _wait_ready(url: str, timeout: float = 10.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(f"{url}/api/auth/status", timeout=1.0) as resp:
                if resp.status == 200:
                    return True
        except Exception:
            time.sleep(0.15)
    return False


def main() -> None:
    port = _find_free_port(int(os.environ.get("KIKOS_PORT", "8000")))
    url = f"http://127.0.0.1:{port}"

    # Aseguramos que el puerto elegido esté autorizado en CORS
    existing_origins = os.environ.get("KIKOS_ALLOWED_ORIGINS", "")
    origins = [o.strip() for o in existing_origins.split(",") if o.strip()]
    if url not in origins:
        origins.append(url)
    os.environ["KIKOS_ALLOWED_ORIGINS"] = ",".join(origins)

    from core.main import create_app

    app = create_app()
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()

    if not _wait_ready(url):
        print("No se pudo iniciar el servidor local de Kikos AI.")
        return

    try:
        import webview  # type: ignore

        webview.create_window(
            "Kikos AI",
            url=url,
            width=1280,
            height=820,
            min_size=(860, 560),
        )
        webview.start()
    except ImportError:
        print(f"pywebview no está instalado (pip install -r requirements-desktop.txt). Abriendo en navegador: {url}")
        webbrowser.open(url)
        try:
            while thread.is_alive():
                time.sleep(0.5)
        except KeyboardInterrupt:
            pass
    finally:
        server.should_exit = True


if __name__ == "__main__":
    main()
