# DevMind — Agentic Codebase Intelligence

> Drop any GitHub repo URL → AST-aware RAG → citation-grounded answers with exact `file:line` references.

---

## Architecture at a glance

```
GitHub URL
    │
    ▼
┌─────────────────────────────────────────────────────┐
│  Ingestion pipeline (FastAPI BackgroundTask)         │
│  git clone → walker → tree-sitter AST chunk         │
│  → sentence-transformers embed                       │
│  → Postgres (pgvector dense)  +  BM25 (sparse)      │
└─────────────────────────────────────────────────────┘
    │  query
    ▼
┌─────────────────────────────────────────────────────┐
│  Hybrid retrieval                                    │
│  Postgres pgvector kNN  +  BM25  → RRF fusion       │
│  → cross-encoder rerank → top-k chunks              │
└─────────────────────────────────────────────────────┘
    │
    ▼
┌─────────────────────────────────────────────────────┐
│  Groq (llama-3.1-8b-instant)                        │
│  citation-grounded prompt → answer + file:line refs  │
└─────────────────────────────────────────────────────┘
    │
    ▼
  Next.js 15 UI (Space Grotesk · glassmorphism · 3D)
```

---

## Prerequisites

| Tool | Version | Notes |
|---|---|---|
| Python | 3.11+ | `python --version` |
| Node.js | 18+ | `node --version` |
| npm | 9+ | bundled with Node |
| Git | any | must be on `PATH` |
| Groq API key | — | free tier works · [console.groq.com](https://console.groq.com) |

---

## New device setup (complete guide)

### 1 — Clone the repo

```bash
git clone https://github.com/YOUR_USER/devmind.git
cd devmind
```

Or copy the folder directly (no git required).

---

### 2 — Backend

```bash
cd backend

# Create and activate a virtual environment
python -m venv .venv

# Windows PowerShell
.venv\Scripts\Activate.ps1

# macOS / Linux
source .venv/bin/activate

# Install all Python dependencies
pip install -r requirements.txt
# If behind a corporate SSL proxy, add:
#   --trusted-host pypi.org --trusted-host pypi.python.org --trusted-host files.pythonhosted.org

# Create your environment file
copy .env.example .env        # Windows
cp .env.example .env          # macOS/Linux

# Open .env and fill in your Groq API key:
#   GROQ_API_KEY=gsk_xxxxxxxxxxxxxxxxxxxxxxxx
```

#### What the first run downloads automatically
When you start the server and trigger the first ingestion, `sentence-transformers`
downloads two models from HuggingFace (one-time, cached to `~/.cache/huggingface/`):

| Model | Size | Purpose |
|---|---|---|
| `all-MiniLM-L6-v2` | ~80 MB | chunk embeddings |
| `cross-encoder/ms-marco-MiniLM-L-6-v2` | ~90 MB | reranking |

**On a corporate network with SSL inspection** these downloads fail.
Use a personal Wi-Fi or a device outside the corporate proxy for first run.
After the cache is populated, the models work on any network.

You can also pre-download manually:

```python
# run once on a clean network
from sentence_transformers import SentenceTransformer, CrossEncoder
SentenceTransformer("all-MiniLM-L6-v2")
CrossEncoder("cross-encoder/ms-marco-MiniLM-L-6-v2")
```

#### Start the backend

```bash
cd backend   # (if not already there)
uvicorn app.main:app --reload --reload-dir app
```

API docs: [http://localhost:8000/docs](http://localhost:8000/docs)  
Health check: [http://localhost:8000/health](http://localhost:8000/health)

---

### 3 — Frontend

```bash
cd frontend

npm install --legacy-peer-deps

# Copy env (no changes needed for local dev)
copy .env.local.example .env.local    # Windows
cp .env.local.example .env.local      # macOS/Linux

npm run dev
```

Open: [http://localhost:3000](http://localhost:3000)

> The frontend proxies all `/api/*` calls to `:8000` via `next.config.ts`,
> so there are no CORS issues.

---

## Running both together (single terminal trick)

```bash
# Terminal 1
cd devmind/backend && .venv\Scripts\Activate.ps1 && uvicorn app.main:app --reload --reload-dir app

# Terminal 2
cd devmind/frontend && npm run dev
```

---

## Environment variables

### `backend/.env`

```env
GROQ_API_KEY=gsk_...              # Required — get from console.groq.com
GROQ_MODEL=llama-3.1-8b-instant   # Optional override
EMBED_MODEL=all-MiniLM-L6-v2      # Optional override
DATA_DIR=./data                   # Where cloned repos are stored (chunks are in Postgres)
DB_URL=sqlite:///./data/devmind.db
```

### `frontend/.env.local`

```env
BACKEND_URL=http://127.0.0.1:8000   # Where the FastAPI server runs
```

---

## Project structure

```
devmind/
├── backend/
│   ├── app/
│   │   ├── api/          routes.py
│   │   ├── ingestion/    cloner · walker · chunker
│   │   ├── retrieval/    embedder · vectorstore · sparse · hybrid
│   │   ├── llm/          groq_client
│   │   ├── services/     ingestion_service · query_service
│   │   ├── agent/        graph · tools  (Phase 2)
│   │   ├── config.py
│   │   ├── security.py
│   │   ├── db.py
│   │   ├── domain.py
│   │   ├── schemas.py
│   │   └── main.py
│   ├── tests/
│   ├── scripts/
│   ├── requirements.txt
│   └── .env.example
│
└── frontend/
    ├── src/
    │   ├── app/
    │   │   ├── page.tsx            Home — hero + URL input + repo list
    │   │   ├── repos/[id]/page.tsx Repo — status polling + chat
    │   │   ├── layout.tsx
    │   │   └── globals.css
    │   ├── components/
    │   │   ├── ChatInterface       Q&A chat, agent toggle, thinking indicator
    │   │   ├── ContextPanel        Slide-in retrieved chunk viewer
    │   │   ├── CodeBlock           Line-numbered terminal-style code
    │   │   ├── CitationBadge       Clickable file:line chips
    │   │   ├── StatusBadge         Status pill (pending/indexing/ready/failed)
    │   │   └── AnimatedBackground  Synthwave grid + gradient orbs
    │   ├── hooks/
    │   │   └── use3DTilt           Mouse-follow 3D card tilt
    │   └── lib/
    │       ├── api.ts              Typed fetch client
    │       └── types.ts            TypeScript interfaces
    ├── package.json
    └── next.config.ts              /api/* → :8000 proxy
```

---

## API endpoints

| Method | Path | Description |
|---|---|---|
| `POST` | `/repos` | Submit a GitHub URL for indexing |
| `GET` | `/repos` | List all repositories |
| `GET` | `/repos/{id}` | Get repo status + metadata |
| `POST` | `/repos/{id}/conversations/{cid}/query/stream` | Ask a question in a chat (RAG, streamed) |
| `POST` | `/repos/{id}/conversations/{cid}/agent/stream` | Ask via the LangGraph agent (streamed) |
| `GET` | `/health` | System health |

---

## Security notes

- GitHub URL allowlist — only `github.com`, `gitlab.com`, `bitbucket.org`
- No shell injection — git clone runs via `subprocess` with args list
- Path traversal guard on all file reads
- No code from cloned repos is ever executed
- Prompt injection defence — context is wrapped in XML-style delimiters

---

## Phase 2 roadmap

- [ ] Real multi-hop LangGraph agent (PR review, call trace)
- [ ] Streaming responses (SSE)
- [ ] Supabase for auth + persistent storage
- [ ] Docker compose for one-command start
- [ ] Vercel (frontend) + Railway (backend) deploy configs
