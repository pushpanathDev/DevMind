"""Re-index an existing repo without the HTTP layer.

Usage (from the backend/ directory):

    python scripts/ingest.py <repo_id>
"""

from __future__ import annotations

import sys
from pathlib import Path

# Allow running as a plain script: ensure backend/ is importable.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.db import Repo, SessionLocal  # noqa: E402
from app.services import ingestion_service  # noqa: E402


def main() -> None:
    repo_id = sys.argv[1]
    ingestion_service.reindex_repo(repo_id)
    ingestion_service.run_ingestion(repo_id)
    with SessionLocal() as session:
        repo = session.get(Repo, repo_id)
        print(repo.status, repo.file_count, repo.chunk_count, repo.edge_count)


if __name__ == "__main__":
    main()
