"""Central configuration for DevMind.

Model names, search sizes, limits and the allowed clone hosts: everything that can
be changed with an environment variable or the ``.env`` file. Numbers that belong
to one module only are constants at the top of that module.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

# backend/app/config.py -> parents[1] == backend/
_BACKEND_DIR = Path(__file__).resolve().parents[1]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(_BACKEND_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # --- Authentication / frontend ---
    database_url: str = Field(
        validation_alias="DATABASE_URL",
        description="Required database connection URL",
    )
    github_client_id: str
    github_client_secret: str
    github_callback_url: str
    jwt_secret_key: str
    jwt_expire_days: int = 7
    frontend_url: str

    # --- LLM (Groq) ---
    # Model options available on the configured Groq account:
    #   openai/gpt-oss-120b — strongest general-purpose option
    #   openai/gpt-oss-20b  — faster, lower resource usage
    #   qwen/qwen3.8-27b   — strong alternative
    groq_api_key: str = Field(default="", description="Single Groq API key (legacy)")
    groq_api_keys: str = Field(
        default="",
        description="Comma-separated Groq API keys for rotation pool. "
                    "Takes precedence over GROQ_API_KEY when set.",
    )
    groq_model: str = "openai/gpt-oss-120b"
    groq_temperature: float = 0.1
    groq_max_tokens: int = 1536
    # Small helper calls (query rewrites) use a
    # smaller model with low reasoning effort: Groq rate limits are per model,
    # and with gpt-oss-120b the reasoning used up the small max_tokens, leaving
    # empty output (e.g. no query rewrites).
    groq_helper_model: str = "openai/gpt-oss-20b"
    groq_helper_reasoning_effort: str = "low"   # "" to omit the parameter
    # The agent's planner and select calls; the model must support strict JSON output.
    groq_agent_model: str = "qwen/qwen3.8-27b"
    groq_agent_reasoning_effort: str = "none"   # "low" for openai/gpt-oss-120b

    @property
    def groq_key_list(self) -> list[str]:
        """Deduplicated, non-empty list of all configured Groq keys."""
        keys: list[str] = []
        if self.groq_api_keys:
            for k in self.groq_api_keys.split(","):
                k = k.strip()
                if k and k not in keys:
                    keys.append(k)
        if self.groq_api_key and self.groq_api_key not in keys:
            keys.append(self.groq_api_key)
        return keys

    # --- Context window guards (keep prompt within safe Groq limits) ---
    # max chars per individual code chunk sent to the LLM
    max_chunk_chars: int = 1200
    # max total chars for all chunks combined in one prompt (~4k tokens)
    max_context_chars: int = 14000

    # --- Embeddings / reranking ---
    # Embeddings come from an OpenAI-compatible embeddings API (Jina).
    embedding_api_url: str = ""
    embedding_api_key: str = ""
    embedding_api_timeout_s: int = 120
    embedding_model: str = "jina-embeddings-v2-base-code"

    # Reranker provider:
    #   "jina" — Jina rerank API, uses EMBEDDING_API_KEY
    #   "none" — skip reranking (keep the RRF fusion order)
    reranker_provider: str = "jina"
    reranker_model: str = "jina-reranker-v2-base-multilingual"
    reranker_url: str = "https://api.jina.ai/v1/rerank"
    reranker_api_timeout_s: float = 10.0

    # Free tier embedding and database budget; set MAX_CHUNKS in .env to
    # index bigger repos for testing.
    max_chunks: int = 1500

    # Usage limits (protect the free Jina and Groq budgets)
    max_repos_per_user: int = 3
    max_questions_per_user_per_day: int = 30
    max_questions_per_day_total: int = 100
    max_agent_questions_per_user_per_day: int = 5
    max_agent_questions_per_day_total: int = 30
    max_indexes_per_user_per_day: int = 3
    max_indexes_per_day_total: int = 5

    # --- Paths (defaults under backend/data) ---
    data_dir: Path = _BACKEND_DIR / "data"

    # --- Clone safety / allowlist ---
    allowed_hosts: list[str] = ["github.com"]
    clone_timeout_s: int = 120
    max_repo_mb: int = 300
    max_files: int = 5000
    max_file_kb: int = 512
    delete_repo_after_index: bool = True

    # --- Chunking ---
    max_chunk_lines: int = 200
    window_lines: int = 60
    window_overlap: int = 10

    # --- Retrieval ---
    dense_k: int = 30
    sparse_k: int = 30
    rrf_k: int = 60  # how much the first ranks count when lists are fused (hybrid.py)
    rerank_top_n: int = 20
    final_k: int = 10

    # --- API guards ---
    max_question_len: int = 2000

    @property
    def repos_dir(self) -> Path:
        return self.data_dir / "repos"

    def ensure_dirs(self) -> None:
        for path in (self.data_dir, self.repos_dir):
            path.mkdir(parents=True, exist_ok=True)


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    settings.ensure_dirs()
    return settings
