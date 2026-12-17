# Retrieval accuracy eval — 2026-11-15

**Result: 13/15 (86.7%)** of questions had the expected file in the top 6 retrieved chunks.
11/15 had it at rank 1.

## Setup

- **Repo:** `pallets/flask`, as indexed in DevMind (repo id `e4f68b59ceaf4609ab5f53b18feb2263`):
  204 files, 1,314 chunks, 2,748 call edges.
- **Pipeline:** the production retrieval path, `query_service.retrieve(..., final_k=6)`:
  HyDE, hybrid dense (Jina `jina-embeddings-v2-base-code`) + BM25, local cross-encoder
  rerank, call-graph stitching. Only the first 6 returned chunks are graded.
- **Grading:** a hit means the expected file path appears among the top 6 chunks.
  The expected file and symbol for each question were fixed in the script before the run.
  Each expected symbol is confirmed to exist in that file in the indexed chunk metadata.
- **Script:** [backend/scripts/eval_retrieval.py](../backend/scripts/eval_retrieval.py)

## Reproduce

```bash
cd backend
.venv/Scripts/python.exe scripts/eval_retrieval.py <repo_id> <user_id> eval.json
```

Results can vary slightly between runs. HyDE and query rewriting use an LLM, and the
embedding API rate-limits under load.

## Results

Times are wall-clock seconds for retrieval only. Question 1 includes one-time model loading.

| # | Question | Expected file | Expected symbol | Result | Rank | Time (s) |
|---|----------|---------------|-----------------|--------|------|----------|
| 1 | How does Flask load configuration from a file named in an environment variable? | `src/flask/config.py` | `Config.from_envvar` | Hit | 1 | 49.5 |
| 2 | How are config values read from environment variables that start with FLASK_? | `src/flask/config.py` | `Config.from_prefixed_env` | Hit | 1 | 6.2 |
| 3 | When I run `flask run` without --app, how does the CLI find the application object? | `src/flask/cli.py` | `find_best_app` | Hit | 1 | 19.5 |
| 4 | How are .env and .flaskenv files loaded before the app starts? | `src/flask/cli.py` | `load_dotenv` | Hit | 1 | 4.4 |
| 5 | How is the session cookie signed and serialized? | `src/flask/sessions.py` | `SecureCookieSessionInterface` | Hit | 1 | 7.3 |
| 6 | How do flashed messages get stored and read back on the next request? | `src/flask/helpers.py` | `flash / get_flashed_messages` | Hit | 1 | 9.1 |
| 7 | How does Flask safely serve a file from a directory without path traversal? | `src/flask/helpers.py` | `send_from_directory` | Hit | 1 | 10.4 |
| 8 | How are tuples, bytes and datetimes preserved when the session is serialized to JSON? | `src/flask/json/tag.py` | `TaggedJSONSerializer` | Hit | 4 | 19.6 |
| 9 | How does a class-based view dispatch to a method named after the HTTP verb? | `src/flask/views.py` | `MethodView.dispatch_request` | Hit | 1 | 6.9 |
| 10 | How is a template rendered and when is the template_rendered signal sent? | `src/flask/templating.py` | `_render / render_template` | **Miss** | — | 6.0 |
| 11 | How does the test client build the WSGI environ and keep the request context? | `src/flask/testing.py` | `FlaskClient / EnvironBuilder` | Hit | 3 | 10.8 |
| 12 | How does Flask create its logger and decide whether to add a default handler? | `src/flask/logging.py` | `create_logger / has_level_handler` | Hit | 1 | 9.4 |
| 13 | How does the @app.route decorator register a view function? | `src/flask/sansio/scaffold.py` | `Scaffold.route` | Hit | 2 | 10.2 |
| 14 | What happens when an application context is pushed and popped? | `src/flask/ctx.py` | `push / pop` | **Miss** | — | 9.0 |
| 15 | How is the maximum allowed request body size determined for a request? | `src/flask/wrappers.py` | `Request.max_content_length` | Hit | 1 | 8.8 |

## Misses

**Q10:** the top 6 were `src/flask/signals.py`, `docs/api.rst` (×2) and `docs/signals.rst` (×3).
The word "signal" pulled in the signal definitions and docs, and the rendering code in
`templating.py` was not retrieved.

**Q14:** the top 6 were `src/flask/sansio/app.py:teardown_appcontext`,
`src/flask/app.py:app_context`, `docs/appcontext.rst` (×2), `docs/lifecycle.rst` and
`docs/api.rst`. The results are related, but the `push`/`pop` code in `ctx.py` was outranked
by prose docs.

Both misses are cases where documentation chunks outrank implementation code for a
"how does X work" question.
