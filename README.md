# 🤖 GenAI Multi-Agent Chatbot

A production-ready multi-agent AI platform powered by **Google Cloud Vertex AI (Gemini)**, **Google Cloud Model Armor**, **LangGraph**, **FastAPI**, and **MCP (Model Context Protocol)**—featuring deterministic multi-agent routing, PostgreSQL SQL querying, hybrid parent-child RAG over Qdrant, live MCP web search, and full JWT + session ownership security.

## Architecture

```mermaid
graph TB
    subgraph Frontend["🖥️ Streamlit Frontend"]
        UI[Chat UI]
        Auth[Google OAuth Login]
        Upload[Document & CSV Upload]
    end

    subgraph Backend["⚙️ FastAPI Backend & Security Gate"]
        REST[REST + SSE /chat/stream]
        WS[WebSocket /ws]
        AuthService[JWT + Session Ownership Guard]
        Limiter[Daily Message Limiter]
        Armor[🛡️ Google Cloud Model Armor<br/>Pre-Workflow Input Guardrail]
    end

    subgraph MultiAgent["🧠 LangGraph Multi-Agent Workflow"]
        Router[🎯 Smart Router<br/>ExecutionPlan + Pronoun Rewriting]
        Complex[⚡ Complex Orchestrator<br/>Parallel Fan-Out & Sequential Chaining]
        SQL[📊 SQL Analyst Agent]
        Doc[📄 Document Expert Agent]
        Web[🌐 Web Researcher Agent]
        Direct[💬 Direct Assistant]
        Synth[✨ Response Synthesizer]
    end

    subgraph MCP["🔌 MCP Server (:8001)"]
        MCP_Srv[FastMCP Server<br/>streamable-http]
    end

    subgraph Storage["💾 Data & Cache Layer"]
        PG[(PostgreSQL<br/>Users, Sessions, Parent Chunks, CSV Tables)]
        QD[(Qdrant<br/>Hybrid Vector + Keyword Store)]
        RD[(Redis<br/>Answer & Embedding Cache)]
    end

    subgraph Ingestion["📄 Document Ingestion"]
        CSV_Path[CSV → PostgreSQL Table]
        RAG_Path[PDF/DOCX/TXT/MD → Structure/Semantic Chunking → Qdrant + PG Parents]
    end

    subgraph GCP_External["☁️ Google Cloud & External Services"]
        Vertex[Google Cloud Vertex AI<br/>Gemini LLM + gemini-embedding-001]
        ModelArmorAPI[Google Cloud Model Armor<br/>sanitize_user_prompt]
        Google[Google OAuth 2.0]
        LangSmith[LangSmith Tracing]
    end

    UI <-->|Bearer JWT + SSE| REST
    Auth -->|OAuth ID Token| AuthService
    Upload -->|Bearer JWT + POST /upload| REST
    AuthService --> Google

    REST --> Limiter
    WS --> Limiter
    Limiter --> Armor
    Armor <-->|Prompt Screening| ModelArmorAPI

    Armor -->|Safe Prompts Only| RD
    RD -->|Cache Miss| Router

    Router -->|Single Agent| SQL
    Router -->|Single Agent| Doc
    Router -->|Single Agent| Web
    Router -->|Single Agent| Direct
    Router -->|Multi-Task| Complex
    Complex --> SQL
    Complex --> Doc
    Complex --> Web

    SQL --> PG
    Doc --> QD
    Doc --> PG
    Web --> MCP_Srv

    SQL --> Synth
    Doc --> Synth
    Web --> Synth
    Direct --> Synth
    Complex --> Synth

    Router & SQL & Doc & Web & Synth --> Vertex
    Router & Synth -.-> LangSmith

    REST --> CSV_Path --> PG
    REST --> RAG_Path --> Vertex
    RAG_Path --> QD
    RAG_Path --> PG

    style Frontend fill:#e1f5fe
    style Backend fill:#f3e5f5
    style MultiAgent fill:#fff3e0
    style MCP fill:#ede7f6
    style Storage fill:#e8f5e9
    style GCP_External fill:#fce4ec
```

## Features

### Query Flow

```mermaid
sequenceDiagram
    participant U as User
    participant FE as Streamlit
    participant BE as FastAPI + JWT Auth
    participant MA as Google Cloud Model Armor
    participant RD as Redis Cache
    participant LG as LangGraph (Router → Specialists → Synthesizer)
    participant VTX as Vertex AI Gemini
    participant DB as PostgreSQL / Qdrant / MCP

    U->>FE: Ask question
    FE->>BE: POST /chat/stream (Authorization: Bearer JWT)
    BE->>BE: Verify JWT, user_id & session_id ownership
    BE->>MA: sanitize_user_prompt(raw user input)
    alt Blocked (Jailbreak / Injection / Unsafe)
        MA-->>BE: MATCH_FOUND
        BE-->>FE: Immediate guardrail block (never reaches cache or agents)
    else Allowed
        MA-->>BE: NO_MATCH_FOUND
        BE->>RD: Check Answer Cache
        alt Cache Miss
            BE->>LG: Invoke MultiAgentState
            LG->>VTX: Smart Router builds ExecutionPlan
            LG->>DB: Run SQL Analyst / Document Expert / MCP Web Search (parallel or chained)
            DB-->>LG: Grounded rows, parent chunks & web results
            LG->>VTX: Response Synthesizer formats final answer + citations
            LG-->>BE: Final Answer + Reasoning Trace
            BE->>RD: Cache answer & persist to PostgreSQL
        end
        BE-->>FE: SSE Stream (Status updates + Final Answer)
    end
```

### Document Ingestion Flow

```mermaid
flowchart LR
    subgraph Upload
        CSV[📊 CSV File]
        TXT[📄 PDF / DOCX / TXT / MD]
    end

    subgraph Processing
        Parse[Parse & Detect Type]
        SQL_Load[Load to PostgreSQL]
        Chunk[Structure-Aware / Semantic / Hierarchical Chunking]
        Embed[Vertex AI gemini-embedding-001]
    end

    subgraph Storage
        PG[(PostgreSQL Tables & Parent Chunks)]
        QD[(Qdrant Child Vectors)]
    end

    CSV --> Parse --> SQL_Load --> PG
    TXT --> Parse --> Chunk --> Embed --> QD
    Chunk --> PG
```

- **Google Cloud Model Armor Guardrails** — Pre-workflow prompt sanitization (`sanitize_user_prompt`) using regional Model Armor templates (`jail-break-temp`) before cache lookup and LangGraph execution with fail-closed enforcement
- **Multi-Agent Orchestration (LangGraph)** — Smart Router decomposes queries into `ExecutionPlan` subtasks across SQL Analyst, Document Expert, Web Researcher, and Direct Assistant with parallel (`asyncio.gather`) and sequential chaining
- **Google Cloud Vertex AI** — Unified `google-genai` & `langchain-google-genai` integration supporting GCP ADC, Workload Identity / GCE VM metadata, Service Account JSON, or Express Mode
- **Python MCP Server** — Standalone `FastMCP` server (`streamable-http` on port `8001`) providing live web search and webpage fetching tools
- **SQL Querying** — Upload CSVs, auto-loaded into PostgreSQL with type inference and read-only schema-grounded SQL generation
- **Hybrid Parent-Child RAG** — Structure-aware PDF/DOCX extraction (PyMuPDF), semantic/hierarchical chunking, hybrid Qdrant vector + keyword search, and PostgreSQL parent-chunk expansion
- **Incremental Embedding** — Re-uploads only re-embed chunks whose SHA-256 hash changed, backed by a 7-day Redis embedding cache
- **Full Auth & Ownership Enforcement** — Google OAuth 2.0 + HS256 JWT required on all REST and WebSocket endpoints (`401`/`403`/`404` checks for `user_id` and `session_id` ownership)
- **Automated Testing & RAGAS Evaluation** — `pytest` suite covering auth, Model Armor, and SSE/REST flows plus a `RAGAS` evaluation harness (`eval/run_eval.py`) wired into GitHub Actions CI/CD

## Tech Stack

| Layer | Technology |
|-------|-----------|
| LLM & Embeddings | Google Cloud Vertex AI (`gemini` + `gemini-embedding-001`) |
| Input Guardrails | Google Cloud Model Armor (`google-cloud-modelarmor`) |
| Agent Framework | LangGraph (`StateGraph` + ReAct specialists) |
| Tool Protocol | MCP (`FastMCP` Python Server, `streamable-http`) |
| Backend | FastAPI + SSE + WebSockets |
| Frontend | Streamlit |
| Relational DB | PostgreSQL (users, sessions, parent chunks, CSV tables) |
| Vector DB | Qdrant (hybrid vector + keyword collections per user) |
| Cache | Redis (answer cache, embedding cache) |
| Auth | Google OAuth 2.0 + HS256 JWT |
| Evaluation & CI/CD | `pytest`, `RAGAS`, GitHub Actions, Docker |
| Observability | LangSmith + `structlog` |

## Project Structure

```
├── run_api.py                 # Backend entry point
├── run_frontend.py            # Frontend entry point
├── run_mcp_server.py          # Python MCP web search server (:8001)
├── requirements.txt           # Python dependencies
├── .env.example               # Environment template
├── docker-compose.yml         # Docker services (Postgres, Qdrant, Redis, MCP, API, UI)
├── Dockerfile                 # Multi-stage app container
│
├── src/
│   ├── api/
│   │   ├── app.py             # FastAPI app factory
│   │   ├── auth.py            # JWT + Google OAuth + ownership checks
│   │   ├── routes.py          # Protected REST/SSE/WS endpoints + Model Armor gate
│   │   ├── schemas.py         # Pydantic request/response models
│   │   └── websocket_handler.py  # WebSocket chat handler
│   │
│   ├── config/
│   │   ├── settings.py        # Centralized Pydantic settings
│   │   ├── vertex.py          # Vertex AI credentials & client helpers
│   │   └── model_armor.py     # Google Cloud Model Armor guardrail client
│   │
│   ├── database/
│   │   ├── engine.py          # SQLAlchemy async engine + init_db
│   │   ├── models.py          # ORM models (User, ChatSession, ChatMessage, ParentChunk, etc.)
│   │   ├── repository.py      # Data access layer (CRUD + session ownership checks)
│   │   └── csv_tables.py      # Dynamic CSV → PostgreSQL table loader
│   │
│   ├── frontend/
│   │   └── app.py             # Streamlit UI (Google login, chat, upload, Bearer auth)
│   │
│   ├── graph/
│   │   ├── workflow.py        # Multi-agent LangGraph StateGraph orchestrator
│   │   ├── router.py          # Smart Router & ExecutionPlan generator
│   │   ├── sql_agent.py       # SQL Analyst specialist agent
│   │   ├── doc_agent.py       # Document Expert RAG specialist agent
│   │   ├── web_agent.py       # Web Researcher MCP specialist agent
│   │   ├── synthesizer.py     # Response Synthesizer agent
│   │   ├── tools_registry.py  # SQL, RAG & calculator tools
│   │   ├── llm.py             # Vertex AI Gemini LLM wrapper
│   │   ├── usage_tracker.py   # Token/cost tracking callbacks
│   │   ├── answer_cache.py    # Redis answer cache with version invalidation
│   │   └── state.py           # Graph state & plan schemas
│   │
│   ├── mcp/
│   │   ├── web_search_server.py  # FastMCP Python server
│   │   └── client.py             # LangChain MCP client bridge
│   │
│   └── rag/
│       ├── chunker.py         # Structure-aware, semantic & hierarchical chunking
│       ├── embeddings.py      # Vertex AI embedding client + Redis cache
│       ├── vectorstore.py     # Qdrant hybrid search + parent-child retrieval
│       └── metadata.py        # Document summary generation
│
├── tests/
│   └── test_api.py            # Pytest auth, Model Armor & chat flow suite
│
└── eval/
    ├── seed_eval_data.py      # Seed Postgres + Qdrant eval fixtures
    ├── run_eval.py            # Retrieval, RAGAS & security evaluation runner
    └── gold_dataset.json      # Gold evaluation queries
```

## Prerequisites

- **Python 3.11+**
- **Docker & Docker Compose** (for PostgreSQL, Redis, Qdrant, or full stack)
- **Google Cloud Project** with **Vertex AI API** (`aiplatform.googleapis.com`) and **Model Armor API** (`modelarmor.googleapis.com`) enabled
- **GCP Authentication**: Local `gcloud auth application-default login`, GCP VM attached Service Account (`roles/aiplatform.user` + `roles/modelarmor.user`), or `GOOGLE_SERVICE_ACCOUNT_JSON`
- **Google OAuth Client ID** ([Google Cloud Console](https://console.cloud.google.com/apis/credentials))
- **LangSmith API Key** *(optional, for tracing)*

---

## ⚡ Quickstart

### 1. Configure environment

```bash
cp .env.example .env    # Linux/Mac
copy .env.example .env  # Windows
```

Fill in `.env`:
- `GOOGLE_CLOUD_PROJECT`, `GOOGLE_CLOUD_LOCATION` (`us-central1`)
- `MODEL_ARMOR_ENABLED=true`, `MODEL_ARMOR_LOCATION=us-central1`, `MODEL_ARMOR_TEMPLATE_ID=jail-break-temp`
- `GOOGLE_CLIENT_ID` & `GOOGLE_CLIENT_SECRET`
- `JWT_SECRET` (random 32+ character string)

### 2. Local Development (Infra in Docker + Python Locally)

```bash
docker compose up -d postgres redis
pip install -r requirements.txt

python run_mcp_server.py   # Terminal 1 (:8001)
python run_api.py          # Terminal 2 (:8000)
python run_frontend.py     # Terminal 3 (:8501)
```

### 3. Run Tests & Evaluation

```bash
pytest tests/ -v
python -m eval.run_eval --user_id eval_test_user
```

## Key Design Decisions

- **Model Armor before Cache & Graph** — Screening only raw user input before Redis cache and LangGraph prevents jailbreak cache poisoning, avoids wasted LLM calls, and avoids false positives from system prompts or retrieved documents.
- **Router + Specialist Agents** — Decomposing plans into focused specialists allows parallel fan-out, sequential chaining, and clean separation between SQL precision and unstructured RAG.
- **Parent-Child + Hybrid Qdrant RAG** — Small child chunks improve vector/BM25 precision while PostgreSQL parent chunks preserve full section context.
- **CSV → SQL path** — Structured data goes to PostgreSQL for exact read-only SQL queries rather than lossy vector similarity.
- **Full JWT + Session Ownership Auth** — Every user endpoint validates Bearer JWT identity (`401`), `user_id` match (`403`), and `session_id` ownership (`404`).

## License

MIT
