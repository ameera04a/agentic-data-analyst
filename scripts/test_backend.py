"""Run migrations and the full suite against docker-compose.test.yml services."""

import os
import secrets
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    env = {
        **os.environ,
        "DATABASE_URL": "postgresql+psycopg://tester@127.0.0.1:55439/analyst_test",
        "AGENT_DATABASE_URL": "postgresql+psycopg://test_reader@127.0.0.1:55439/analyst_test",
        "REDIS_URL": "redis://127.0.0.1:56389/0",
        "JWT_SECRET": secrets.token_urlsafe(48),
        "GROQ_API_KEY": "",
        "ANALYST_INTEGRATION": "1",
    }
    for args in (
        ["alembic", "upgrade", "head"],
        ["alembic", "check"],
        ["pytest", "-q", "-p", "no:cacheprovider", *sys.argv[1:]],
    ):
        subprocess.run([sys.executable, "-m", *args], cwd=ROOT, env=env, check=True)


if __name__ == "__main__":
    main()
