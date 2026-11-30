<p align="center">
  <img src="docs/banner.png" alt="Kikos AI: orquestador de IA self-hosted con modelos gratuitos y agente local seguro" />
</p>

<p align="center">
  <a href="https://github.com/jonasGarra/kikos-ai/releases/latest"><img src="https://img.shields.io/github/v/release/jonasGarra/kikos-ai?label=versi%C3%B3n&color=c83254" alt="Versión" /></a>
  <img src="https://img.shields.io/badge/tests-12%20passing-38c172" alt="Tests pytest" />
  <img src="https://img.shields.io/badge/Python-3.11+-3776AB?logo=python&logoColor=white" alt="Python 3.11+" />
  <img src="https://img.shields.io/badge/FastAPI-SSE%20Streaming-009688?logo=fastapi&logoColor=white" alt="FastAPI" />
  <img src="https://img.shields.io/badge/SQLite-WAL%20Mode-003B57?logo=sqlite&logoColor=white" alt="SQLite WAL" />
  <img src="https://img.shields.io/badge/PWA%20%2B%20Desktop-Vanilla%20JS%20%2F%20pywebview-8c2139" alt="PWA y Escritorio" />
</p>

<p align="center">
  <b>Orquestador de IA self-hosted con auto-rotación de modelos gratuitos y agente local sandboxed.</b><br/>
  Ligero para correr en tu PC o en una <b>PS4 con Linux</b> · Web PWA instalable · App de escritorio nativa
</p>

<p align="center">
  <a href="#-capturas-de-la-aplicación"><b>Capturas</b></a> ·
  <a href="#-instalación-paso-a-paso"><b>Instalación</b></a> ·
  <a href="#-configurar-modelos-gratuitos"><b>Modelos gratis</b></a> ·
  <a href="#-seguridad-y-protección-anti-fugas"><b>Seguridad</b></a> ·
  <a href="https://github.com/jonasGarra/kikos-ai/releases/latest"><b>Última versión</b></a>
</p>

---

## 📸 Capturas de la aplicación

### Pantalla principal y espacio de trabajo (PWA / Escritorio)
<p align="center">
  <img src="docs/screenshot-workspace.png" alt="Pantalla principal de Kikos AI v2 con proyectos, modelos gratis activos y telemetría local" />
</p>

### Agente local con inspección de código, filtro DLP y aprobación de diffs
<p align="center">
  <img src="docs/screenshot-agent.png" alt="Agente de Kikos AI proponiendo un cambio con diff unificado, botón de aprobar/rechazar y protección DLP" />
</p>

### Acceso local protegido (scrypt + JWT + rate-limit)
<p align="center">
  <img src="docs/screenshot-auth.png" alt="Pantalla de inicio de sesión seguro de Kikos AI" width="760" />
</p>

---

## ✨ Qué hace Kikos AI v2

| Capacidad | Detalle |
| :--- | :--- |
| **Auto-descubrimiento de modelos gratis** | Consulta automáticamente **OmniRoute**, **OpenRouter (`:free` / coste 0)**, **Groq**, **Google Gemini**, **Cerebras** y **Ollama local**. |
| **Circuit Breaker + Fallback automático** | Si un modelo gratis devuelve `429` (límite de cuota) o error `5xx`, entra en *cooldown* automático y Kikos rota al siguiente proveedor sano. |
| **Agente del sistema (estilo Claude Code / Antigravity)** | Inspecciona carpetas autorizadas, lee código con líneas, busca texto/regex, consulta `git status/diff/log` y monitoriza CPU, RAM, disco y Docker. |
| **Aprobación humana obligatoria** | Para editar archivos o ejecutar comandos de terminal, el agente muestra un **diff unificado** o el comando exacto y **no ejecuta nada hasta que pulsas Aprobar**. |
| **Protección anti-fugas (DLP)** | Enmascara automáticamente API keys (`AIza`, `ghp_`, `sk-`, `gsk_`), JWTs, contraseñas en URLs y claves privadas antes de salir a cualquier LLM externo. |
| **Memoria aislada en SQLite WAL** | Jerarquía `Proyecto → Subproyecto → Conversación` con aislamiento estricto entre proyectos, sin fugas de contexto. |
| **PWA + App de Escritorio** | Interfaz en Vanilla JS/CSS sin Node.js, tema oscuro/claro, streaming SSE con botón *Detener*, instalable como PWA o como ventana nativa con `desktop.py`. |

---

## 🏗️ Arquitectura

```mermaid
flowchart TD
    UI["Web PWA / App Escritorio (pywebview)"] -->|SSE + JWT| API["FastAPI + SecurityHeaders + RateLimit"]
    API --> SVC["KikosService"]

    SVC --> STORE[("ChatStore (SQLite WAL)")]
    SVC --> MEM["MemoryManager (Aislado + DLP)"]
    SVC --> ORCH["Orchestrator (SSE + Agent Loop)"]

    ORCH --> REG["ModelRegistry (Auto-Discovery + Circuit Breaker)"]
    ORCH --> AGENT["AgentToolchain (Sandbox + Aprobaciones + Audit)"]
    ORCH --> GW["Async Gateway + SecretRedactor (DLP)"]

    GW --> OMNI["OmniRoute (Docker)"]
    GW --> DIRECT["OpenRouter :free · Groq · Gemini · Cerebras · Ollama"]
```

---

## 📦 Instalación paso a paso

### Requisitos previos
- **Python 3.11 o superior** (`python3 --version`)
- **Git**
- *(Opcional)* **Docker** si quieres usar OmniRoute junto con los proveedores directos.

### 1. Clonar e instalar (Linux / macOS / PS4 Linux)
```bash
git clone https://github.com/jonasGarra/kikos-ai.git
cd kikos-ai
python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
cp .env.example .env
```

### 1b. Clonar e instalar (Windows PowerShell)
```powershell
git clone https://github.com/jonasGarra/kikos-ai.git
cd kikos-ai
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install --upgrade pip
pip install -r requirements.txt
Copy-Item .env.example .env
```

---

## 🆓 Configurar modelos gratuitos

Abre el archivo `.env` y activa **uno o varios** proveedores gratuitos (cuantos más actives, mejor funcionará la rotación automática si uno llega a su límite):

| Proveedor | Variable en `.env` | Dónde conseguir la API key gratis |
| :--- | :--- | :--- |
| **OpenRouter (`:free`)** | `OPENROUTER_API_KEY=...` | [openrouter.ai/keys](https://openrouter.ai/keys) *(detecta automáticamente solo los modelos con coste `0`)* |
| **Groq** | `GROQ_API_KEY=...` | [console.groq.com/keys](https://console.groq.com/keys) *(tier gratuito ultrarrápido)* |
| **Google Gemini** | `GEMINI_API_KEY=...` | [aistudio.google.com/apikey](https://aistudio.google.com/apikey) *(tier gratuito Flash / Pro)* |
| **Cerebras** | `CEREBRAS_API_KEY=...` | [cloud.cerebras.ai](https://cloud.cerebras.ai/) *(inferencia gratuita de baja latencia)* |
| **OmniRoute (Docker)** | `KIKOS_GATEWAY_URL=http://127.0.0.1:8001/v1/chat/completions` | Ejecuta `docker compose up -d` |
| **Ollama (100% local)** | `OLLAMA_URL=http://127.0.0.1:11434` | Sin API key: detecta automáticamente tus modelos locales |

*(Opcional)* Para permitir que el agente lea o proponga cambios en tus proyectos, añade tus carpetas en `.env`:
```env
KIKOS_ALLOWED_PATHS=/ruta/a/mis/proyectos
```
*(Si lo dejas vacío, el agente solo puede acceder a la propia carpeta de `kikos-ai`).*

---

## 🚀 Cómo arrancarlo

### Opción A — Servidor Web + PWA instalable (PC o PS4 Linux)
```bash
uvicorn core.main:app --host 127.0.0.1 --port 8000
```
1. Abre **[http://127.0.0.1:8000](http://127.0.0.1:8000)** en Chrome, Brave o Edge.
2. En el primer arranque, **crea tu usuario administrador local** (mínimo 8 caracteres).
3. Para instalarla como **app independiente (PWA)**, pulsa el icono de **Instalar aplicación** en la barra de direcciones del navegador.

> **Acceso en red local (ej. desde tu PC a tu PS4 Linux):** arranca con `--host 0.0.0.0 --port 8000` y añade la IP de tu PS4 en `KIKOS_ALLOWED_ORIGINS` dentro de `.env` (ej. `http://192.168.1.50:8000`).

### Opción B — Aplicación nativa de escritorio (PC Windows / Linux)
```bash
pip install -r requirements-desktop.txt
python desktop.py
```
`desktop.py` busca un puerto libre en `127.0.0.1`, inicia el backend automáticamente en segundo plano y abre Kikos AI en una ventana nativa con `pywebview`.

---

## 🛡️ Seguridad y protección anti-fugas

- **Cero credenciales por defecto:** No existe ningún `admin/admin123` ni clave JWT fija. La clave criptográfica se genera aleatoriamente en `data/.kikos_secret` (`chmod 600`) y las contraseñas se almacenan con `hashlib.scrypt`.
- **Anti fuerza bruta y defensa HTTP:** Rate-limit por IP en `/login`, CORS restringido a `KIKOS_ALLOWED_ORIGINS` y cabeceras `Content-Security-Policy`, `X-Frame-Options: DENY` y `X-Content-Type-Options: nosniff`.
- **Sandbox real contra escapes:** El agente y `MemoryManager` resuelven rutas reales rechazando `..`, *symlinks* externos y cualquier archivo sensible (`.env`, `~/.ssh`, `*.pem`, `*.key`, `.git/config`, `kikos_users.db`).
- **DLP en capa de red:** Todo texto enviado al gateway pasa por `SecretRedactor` antes de salir de tu máquina.
- **Auditoría local:** Cada uso de herramienta, bloqueo o aprobación queda registrado en `data/agent_audit.jsonl` y es visible desde el icono del escudo en la interfaz.

---

## 🧪 Pruebas y desarrollo

```bash
pip install -r requirements-dev.txt
pytest -v
```

---

## 📂 Estructura del repositorio

```text
kikos-ai/
├── core/
│   ├── agent_tools.py     # Herramientas del agente sandboxed, diffs y aprobaciones humanas
│   ├── auth.py            # Autenticación scrypt + JWT + flujo de setup inicial
│   ├── chat_store.py      # Persistencia SQLite en modo WAL (proyectos/subproyectos/chats)
│   ├── config.py          # Carga .env, clave secreta persistente y configuración del agente
│   ├── gateway.py         # Cliente async multi-proveedor con SSE streaming y DLP
│   ├── main.py            # API FastAPI, CORS estricto, rate-limit y endpoints CRUD/SSE
│   ├── memory_manager.py  # Memoria aislada por subproyecto anti-symlinks y DLP
│   ├── orchestrator.py    # Bucle de agente, streaming SSE y fallback multi-modelo
│   ├── security.py        # SecretRedactor (DLP), sandbox de rutas, comandos y cabeceras HTTP
│   └── service.py         # Casos de uso y validaciones de entrada
├── router/
│   ├── classifier.py      # Clasificador de intención ultraligero (~1 ms, coste 0)
│   ├── model_registry.py  # Auto-descubrimiento de modelos gratuitos + Circuit Breaker
│   └── smart_router.py    # Planificación por modo (Rápido / Pensativo / Ultra)
├── frontend/              # PWA Vanilla JS/CSS (icon.svg K-Prism, manifest.json, sw.js)
├── docs/                  # Banner y capturas de la aplicación
├── tests/                 # Suite pytest (seguridad, registry, agente y API E2E)
├── desktop.py             # Lanzador nativo de escritorio (pywebview)
├── docker-compose.yml     # Servicio opcional OmniRoute
└── .github/workflows/     # Integración continua (GitHub Actions CI)
```
