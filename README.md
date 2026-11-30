# 🧠 Kikos AI — Lightweight AI Orchestrator

![Python](https://img.shields.io/badge/Python-3.11+-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-Backend-009688?logo=fastapi&logoColor=white)
![SQLite](https://img.shields.io/badge/SQLite-WAL%20Mode-003B57?logo=sqlite&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker&logoColor=white)
![Frontend](https://img.shields.io/badge/Frontend-Vanilla%20JS%20PWA-F7DF1E?logo=javascript&logoColor=black)

**Kikos AI** es un orquestador de Inteligencia Artificial *self-hosted* diseñado para ejecutarse con un consumo mínimo de recursos en hardware limitado (optimizado para un servidor **PS4 con Linux**). Actúa como cerebro central, gestionando aislamiento estricto de memoria por proyecto y enrutamiento inteligente hacia pasarelas multi-modelo (**OmniRoute**).

---

## 🏗️ Arquitectura del Sistema

```mermaid
flowchart TD
    UI["Frontend PWA (Vanilla JS / CSS)"] -->|HTTP + JWT| API["FastAPI (core/main.py + AuthManager)"]
    API --> SVC["KikosService (core/service.py)"]

    SVC --> STORE[("ChatStore (SQLite modo WAL)")]
    SVC --> MEM["MemoryManager (Contexto aislado por proyecto)"]
    SVC --> ORCH["Orchestrator (core/orchestrator.py)"]

    ORCH --> ROUTER["SmartRouter (Classifier + CostManager)"]
    ORCH --> GW["Gateway (core/gateway.py)"]
    GW --> OMNI["OmniRoute (Docker :8001)"]
    OMNI --> LLMS["Proveedores LLM (coding / reasoning / fast)"]
```

### Componentes principales
- **Core Orchestrator (`core/`):** Backend en **FastAPI** con autenticación JWT (`auth.py`), persistencia en **SQLite en modo WAL** (`chat_store.py`) y gestión centralizada de errores y tiempos de espera (`service.py`, `orchestrator.py`, `gateway.py`).
- **Smart Router (`router/`):** Clasificador semántico ultraligero (`classifier.py`, `cost_manager.py`, `smart_router.py`) que evalúa la intención del mensaje y selecciona el perfil de modelo adecuado (*coding*, *reasoning*, *fast*).
- **Memoria Aislada (`core/memory_manager.py`):** Inyección de contexto controlada por límites de tamaño e historial; un proyecto o subproyecto nunca contamina a otro.
- **Frontend PWA (`frontend/`):** Interfaz ligera en Vanilla JS/CSS sin dependencias pesadas de Node.js.

---

## 📂 Estructura del Proyecto

```text
kikos-ai/
├── core/                  # FastAPI, auth JWT, SQLite WAL, memoria, orquestador y gateway
├── router/                # Clasificador de intención, control de costes y enrutado inteligente
├── frontend/              # Interfaz PWA (HTML, CSS, Vanilla JS)
├── docker-compose.yml     # Servicio OmniRoute contenerizado
└── .env.example           # Plantilla de variables de entorno
```

---

## 🚀 Estado y Roadmap

- [x] **Fase 0 — Integración Base:** Core FastAPI, SQLite WAL, autenticación JWT, aislamiento de contexto y comunicación síncrona con pasarela multi-modelo.
- [ ] **Fase 1 — Streaming & UX:** Respuestas en tiempo real con **Server-Sent Events (SSE)** y renderizado seguro de Markdown.
- [ ] **Fase 2 — Calidad y RAG:** Suite de tests automatizados (`pytest`) + GitHub Actions CI y recuperación de documentos locales.

---

## 📦 Puesta en Marcha

1. **Clonar el repositorio y preparar el entorno:**
   ```bash
   git clone https://github.com/jonasGarra/kikos-ai.git
   cd kikos-ai
   cp .env.example .env
   ```

2. **Levantar la pasarela OmniRoute con Docker:**
   ```bash
   docker compose up -d
   ```

3. **Instalar dependencias e iniciar el backend FastAPI:**
   ```bash
   python -m venv .venv
   source .venv/bin/activate
   pip install fastapi uvicorn pydantic httpx pyjwt
   uvicorn core.main:app --host 0.0.0.0 --port 8000
   ```
