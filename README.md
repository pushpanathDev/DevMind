# DevMind

Ask questions about a public GitHub repository and get answers that point to the exact lines of code.

**Live demo:** https://devmind.pushpanath.dev

The backend runs on a free tier. After idle time the first request can take up to a minute.

![A finished answer with the cited code open beside it](assets/answer.png)

## Why

When you ask a general chatbot about a repository, the answer often comes from the README, a few top-level files and what the model already knows about the project. DevMind reads the code itself: it splits every function and class into its own piece, records which function calls which, and answers only from the code it found. Every claim carries a `file:start-end` citation that opens the code next to the answer.

## What it does

- **Quick mode:** one search over the whole repo, then an answer. About 7 seconds.
- **Agent mode:** follows the code step by step (search, open a definition, find callers, follow calls, read lines) before it answers. About 14 seconds.
- **Citations you can check:** the cited lines open beside the answer. When the retrieved code does not cover a question, the answer says so.
- **You see the work:** adding a repo and searching it are shown as animations drawn from the repo's own files, functions and calls.
- **Your own space:** sign in with GitHub; repos and chats are separate for each user.

| Adding a repo | Agent mode at work |
|---|---|
| ![The calls between functions as a globe](assets/indexing.png) | ![Callers of a function lined up as cards](assets/search.png) |

## How it works

**Adding a repo**

1. **Copy:** a shallow clone from github.com, deleted again after indexing.
2. **Split:** tree-sitter cuts source files into functions, classes and methods. Docs, templates and config files are cut into overlapping windows.
3. **Learn:** each piece gets a 768-dimensional embedding, stored in Postgres with pgvector.
4. **Connect:** a call graph records which function calls which, and on which line.

**Answering a question**

```
question
   |
   +--> vector search (pgvector) --+
   |                               +--> rank fusion --> reranker --> + named symbols
   +--> keyword search (BM25) -----+                                 + call-graph neighbours
                                                                          |
              Quick mode ------------------------------------------------>+
              Agent mode:  plan --> use a tool --> plan ... --> pick ---->+
                           (at most 7 tool calls and 60 seconds)          |
                                                                          v
                         citations checked <-- answer written from the chosen code
```

- The agent is a small LangGraph graph with a planner, a tools node and a final step that picks the evidence. It starts from the same search as Quick mode.
- If the agent fails or is busy, the question is still answered with Quick mode's code.
- After the answer is written, citation marks are turned into one format, line ranges are limited to the code the model was shown, and file names that are not in the repo are marked.

## Results

All questions and expected files were written down before the runs. They are in [`backend/scripts`](backend/scripts).

**Agent against Quick**, on questions whose answer is spread over several files:

| Repository | Questions | Expected files found, Quick | Expected files found, Agent | Time, Quick | Time, Agent |
|---|---|---|---|---|---|
| psf/requests | 10 | 78% | **87%** | 7.0 s | 13.6 s |
| Flask and LangGraph (earlier version) | 12 | 60% | **76%** | 7.0 s | 16.6 s |

Each set also has two questions about features the repository does not have. Both modes said correctly that the code does not contain them.

**Search alone:** the expected file is among the top 6 pieces for 15 of 15 Flask questions and 21 of 22 LangGraph questions.

These are small sets. Finding the right file is also not the same as a right answer: one agent answer had every expected term in it and still explained one step wrongly.

## Tech stack

| Part | Technology |
|---|---|
| Backend | Python, FastAPI, SQLAlchemy, Pydantic |
| Database | PostgreSQL with pgvector (Supabase) |
| Search | tree-sitter, pgvector, rank-bm25, reciprocal rank fusion, Jina reranker |
| Agent | LangGraph |
| Models | Jina `jina-embeddings-v2-base-code`; on Groq `gpt-oss-120b` for answers, `gpt-oss-20b` for query rewrites, `qwen3.8-27b` for the agent's steps |
| Frontend | Next.js 15, React 19, TypeScript, Tailwind CSS, Canvas 2D |
| Sign-in | GitHub OAuth, JWT |
| Hosting | Render (backend), Vercel (frontend) |

Functions and calls are read from Python, JavaScript, TypeScript, Go, Rust, Java, C, C++, C#, Ruby, PHP, Kotlin, Scala and Swift. Python is tested the most.

## Known limits

- **Call graph:** it works by name. Calls through decorators, or between functions that share a name, can be missing.
- **Agent mode:** it does not always find the last file it needs, so read the cited lines before you rely on an answer.
- **Overview questions** ("what is this project?") lean more on the docs than questions about code do.
- **The match label** says how well the found code fits the question, not whether the answer is correct.
- **Public repositories only**, up to 1,500 pieces of code. Flask has about 1,250 and takes about 3 minutes.

The demo runs on free API budgets, so it has limits. All of them are settings in `backend/app/config.py`:

| Per 24 hours | One user | Everyone |
|---|---|---|
| Questions | 30 | 100 |
| of these in Agent mode | 5 | 30 |
| Repos added or re-indexed | 3 | 5 |

Each user can keep 3 repos.

## Run it locally

You need Python 3.10 or newer, Node.js 22.6 or newer, git, PostgreSQL with the pgvector extension, a Groq API key, a Jina API key and a GitHub OAuth app with the callback URL `http://localhost:8000/auth/callback`.

```
git clone https://github.com/pushpanathDev/DevMind.git
cd DevMind/backend
python -m venv .venv
.venv\Scripts\activate          # Linux or macOS: source .venv/bin/activate
pip install -r requirements.txt
copy .env.example .env          # Linux or macOS: cp .env.example .env
```

Fill in `backend/.env`. The file explains each setting. Then start the backend, which creates its tables by itself:

```
uvicorn app.main:app --reload --reload-dir app
```

In a second terminal:

```
cd DevMind/frontend
npm install
npm run dev
```

Open http://localhost:3000.

**Tests**

```
cd backend
.venv\Scripts\python.exe -m pytest -q tests      # Linux or macOS: .venv/bin/python

cd ../frontend
npm test
npx tsc --noEmit
```

## Deployment

- **Backend on Render:** the settings from `.env.example`, with `GITHUB_CALLBACK_URL` and `FRONTEND_URL` set to the live addresses.
- **Database on Supabase:** use the session pooler connection string (port 5432) as `DATABASE_URL`, not the direct host.
- **Frontend on Vercel:** `BACKEND_URL` (server) and `NEXT_PUBLIC_BACKEND_URL` (browser) point at the backend.
