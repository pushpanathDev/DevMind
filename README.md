# DevMind

Ask questions about any public GitHub repository and get answers with file:line citations, the cited source code and a confidence label.

## Live demo

https://devmind.pushpanath.dev

The backend runs on a free tier. After idle time it can take up to a minute to wake up, so the first request may be slow.

## What it does

- Indexes a public GitHub repo from its URL.
- Hybrid search: vector similarity plus keyword (BM25) search, fused and reranked.
- Answers cite the code as `file:start-end`, and the cited code is shown next to the answer.
- A confidence label (High, Medium or Low) based on how well the best retrieved chunk matched the question. It is hidden for overview questions and for answers that say the topic is not in the sources.
- Sign in with GitHub.
- Repos and chats are separate for each user.

## How it works

1. Clone: the repo is cloned shallow (depth 1) from github.com, then deleted after indexing.
2. Chunking: tree-sitter splits source files into functions, classes and similar units. Other files are cut into overlapping line windows.
3. Embeddings: each chunk is embedded with Jina (`jina-embeddings-v2-base-code`) and stored in Postgres with pgvector. A call graph between chunks is stored too.
4. Search: a question runs a vector search in Postgres and a BM25 search in memory.
5. Fusion: the two result lists are merged with reciprocal rank fusion (RRF).
6. Rerank: the Jina reranker (`jina-reranker-v2-base-multilingual`) scores the top 20 candidates.
7. Additions: chunks for symbols named in the question, constants the code uses and files reached through the call graph are added.
8. Answer: Groq `openai/gpt-oss-120b` writes the answer from the selected chunks. A smaller model (`openai/gpt-oss-20b`) rewrites and splits long questions.
9. Citation check: citation markers are rewritten to `[file:start-end]`, and file names that are not in the retrieved sources are flagged.

```
question
   |
   +--> vector search (pgvector) --+
   |                               +--> RRF --> rerank --> add named symbols,
   +--> BM25 search (memory) ------+                       call-graph chunks
                                                                |
                         citation check <-- answer (Groq) <-----+
```

## Tech stack

| Part | Technology |
|------|------------|
| Backend | Python, FastAPI, SQLAlchemy, Pydantic |
| Database | PostgreSQL with pgvector |
| Retrieval | tree-sitter chunking, pgvector, rank-bm25, reciprocal rank fusion |
| Models | Jina embeddings and reranker, Groq gpt-oss-120b (answers), gpt-oss-20b (helper calls) |
| Frontend | Next.js 15, React 19, TypeScript, Tailwind CSS |
| Auth | GitHub OAuth, JWT |
| Hosting | Render (backend), Supabase (database), Vercel (frontend) |

## Free-tier limits

The demo runs on free API budgets (Jina and Groq), so the code enforces limits. These are the defaults in `backend/app/config.py`. Each can be changed with an environment variable.

| Limit | Default |
|-------|---------|
| Repos per user | 3 |
| Questions per user per 24 hours | 30 |
| Questions for all users per 24 hours | 100 |
| Indexing runs per user per 24 hours | 3 |
| Indexing runs for all users per 24 hours | 5 |
| Chunks per repo | 1500 |
| Repo size | 300 MB |
| Files per repo | 5000 |
| File size | 512 KB |
| Clone timeout | 120 s |
| Question length | 2000 characters |

Only one repo can be indexed at a time. A repo that is pending or indexing makes new indexing requests wait.

## Run locally

Prerequisites: Python 3.10 or newer, Node.js 22, git, a PostgreSQL database with the pgvector extension, a Groq API key, a Jina API key and a GitHub OAuth app.

```
git clone https://github.com/pushpanathDev/DevMind.git
cd DevMind
```

GitHub OAuth app: create one in GitHub developer settings. Set the callback URL to `http://localhost:8000/auth/callback`.

Backend:

```
cd backend
python -m venv .venv
.venv\Scripts\activate          # Windows; on Linux or macOS: source .venv/bin/activate
pip install -r requirements.txt
copy .env.example .env          # on Linux or macOS: cp .env.example .env
uvicorn app.main:app --reload --reload-dir app
```

Edit `backend/.env` before starting. The variables to set:

- `DATABASE_URL`
- `GROQ_API_KEY` (or `GROQ_API_KEYS` for a pool of keys)
- `EMBEDDING_API_URL`, `EMBEDDING_API_KEY` (the reranker uses the same key)
- `GITHUB_CLIENT_ID`, `GITHUB_CLIENT_SECRET`, `GITHUB_CALLBACK_URL`
- `JWT_SECRET_KEY`, `JWT_EXPIRE_DAYS`
- `FRONTEND_URL`

The backend creates its tables on startup. Check it at http://localhost:8000/health.

Frontend, in a second terminal:

```
cd frontend
npm install
npm run dev
```

Open http://localhost:3000. The defaults work for local development. To change the backend address, copy `frontend/.env.local.example` to `frontend/.env.local` and edit it.

## Tests

```
cd backend
.venv\Scripts\python.exe -m pytest -q tests
```

On Linux or macOS use `.venv/bin/python`. The suite has 199 tests and takes about one minute. The frontend type check is `npx tsc --noEmit` in `frontend/`.

## Evaluation

`backend/scripts/eval_retrieval.py` runs the real retrieval pipeline against an indexed repo. Each question has an expected file and symbol, written down before the run. A question counts as a hit if the expected file is among the top 6 retrieved chunks. It measures retrieval only, not the quality of the written answer.

The question sets are `backend/scripts/flask_questions.json` and `backend/scripts/rag_questions.json`. `eval_answers.py` in the same folder runs the full answer path on chosen questions and prints which files were cited.

## Known limitations

- Answers to overview questions (what a repo is, how it is organized) can include general knowledge that is not in the cited code.
- Free-tier cold starts: the first request after idle time can take up to a minute.
- Public repos only. The clone runs without credentials and only accepts github.com URLs.
- Large repos are limited by the chunk, size and file caps above.
- The confidence label reflects retrieval match, not whether the answer is correct.
- The daily limits are shared across all users of the demo, so questions can be refused when the daily total is used up.
- The Jina balance is finite and also pays for embeddings. If it runs out, indexing and questions stop working.

## Deployment

- Backend on Render. It needs the variables listed under Run locally, with `GITHUB_CALLBACK_URL` and `FRONTEND_URL` set to the live addresses.
- Database on Supabase: Postgres with pgvector. Use the session pooler connection string (port 5432) as `DATABASE_URL`, not the direct host.
- Frontend on Vercel. It needs `BACKEND_URL` (server side) and `NEXT_PUBLIC_BACKEND_URL` (browser) pointing at the Render backend.
