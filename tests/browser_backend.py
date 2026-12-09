"""Loopback-only FastAPI + real broker/solo worker fixture for Playwright."""

import os
import secrets
from unittest.mock import Mock, patch


def main():
    # Pin every connection before importing application settings.
    os.environ.update(
        DATABASE_URL="postgresql+psycopg://tester@127.0.0.1:55439/analyst_test",
        AGENT_DATABASE_URL="postgresql+psycopg://test_reader@127.0.0.1:55439/analyst_test",
        REDIS_URL="redis://127.0.0.1:56389/12",
        GROQ_API_KEY="",
        JWT_SECRET=secrets.token_urlsafe(48),
        GUEST_ENABLED="true",
        GUEST_DAILY_LIMIT="3",
        GUEST_SESSIONS_PER_IP="1000",
        GUEST_SUBMISSIONS_PER_IP="1000",
        GUEST_GLOBAL_BUDGET="1000",
        CORS_ORIGINS='["http://127.0.0.1:5173"]',
    )
    import uvicorn
    from celery.contrib.testing.worker import start_worker

    from agentic_data_analyst import analysis_tasks
    from agentic_data_analyst.analyst_service import AnalysisResult
    from agentic_data_analyst.api import app
    from agentic_data_analyst.celery_app import celery_app

    analyst = Mock()
    analyst.ask.return_value = AnalysisResult(
        "The test result contains three orders.",
        "SELECT 3 AS orders",
        True,
        0,
        {"columns": ["orders"], "rows": [{"orders": 3}], "truncated": False},
    )
    with (
        patch.object(analysis_tasks, "get_worker_analyst", return_value=analyst),
        start_worker(celery_app, pool="solo", perform_ping_check=False),
    ):
        uvicorn.run(app, host="127.0.0.1", port=8017, access_log=False)


if __name__ == "__main__":
    main()
