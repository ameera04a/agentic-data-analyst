"""Run inside the worker image on the isolated test Compose network."""

import signal
import time
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from celery.contrib.testing.worker import start_worker
from sqlalchemy import delete

from agentic_data_analyst import analysis_tasks, recovery_tasks
from agentic_data_analyst.analysis_repository import AnalysisRepository
from agentic_data_analyst.analyst_service import AnalysisResult
from agentic_data_analyst.celery_app import celery_app
from agentic_data_analyst.config import settings
from agentic_data_analyst.db import SessionLocal
from agentic_data_analyst.models import Analysis, User


class FakeAnalyst:
    def ask(self, question):
        if question == "hard timeout":
            # Exercise the parent process's hard deadline even if a library
            # swallows the soft signal. This handler exists only in the test child.
            signal.signal(signal.SIGUSR1, signal.SIG_IGN)
        if question.endswith("timeout"):
            time.sleep(30)
        return AnalysisResult("ok", "SELECT 1", True, 0, {"rows": [{"value": 1}]})


def wait_for(job_id, status):
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        with SessionLocal() as session:
            if session.get(Analysis, job_id).status == status:
                return
        time.sleep(0.1)
    raise AssertionError(f"Job {job_id} did not reach {status}")


def main():
    assert settings.database_url == "postgresql+psycopg://tester@db:5432/analyst_test"
    assert settings.redis_url == "redis://redis:6379/0"
    queue = "prefork-" + uuid4().hex
    analysis_tasks.get_worker_analyst = FakeAnalyst
    with SessionLocal.begin() as session:
        user = User(email=f"{uuid4()}@example.com", password_hash="disabled")
        session.add(user)
        session.flush()
        repo = AnalysisRepository(session)
        soft, hard, healthy = [
            repo.create(q, user.id).id
            for q in ("soft timeout", "hard timeout", "healthy")
        ]
    try:
        with start_worker(
            celery_app,
            pool="prefork",
            concurrency=1,
            queues=[queue],
            perform_ping_check=False,
        ):
            for job in (soft, hard, healthy):
                analysis_tasks.execute_analysis.apply_async(
                    args=[str(job)], queue=queue, soft_time_limit=2, time_limit=4
                )
            wait_for(healthy, "completed")
            wait_for(soft, "failed")
            with SessionLocal.begin() as session:
                assert (
                    session.get(Analysis, soft).error
                    == "Analysis exceeded the time limit."
                )
                abandoned = session.get(Analysis, hard)
                assert abandoned.status == "running"
                abandoned.started_at = datetime.now(UTC) - timedelta(seconds=400)
            recovery_tasks.recover_analyses.run()
            wait_for(hard, "failed")
    finally:
        with SessionLocal.begin() as session:
            session.execute(delete(Analysis).where(Analysis.user_id == user.id))
            session.execute(delete(User).where(User.id == user.id))
    print("Prefork soft timeout, hard timeout, replacement child and recovery passed.")


if __name__ == "__main__":
    main()
