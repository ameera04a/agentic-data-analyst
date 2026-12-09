import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import func, select

from agentic_data_analyst.analysis_repository import (
    AnalysisRepository,
)
from agentic_data_analyst.analysis_status import (
    AnalysisStatus,
)
from agentic_data_analyst.analysis_tasks import (
    execute_analysis,
)
from agentic_data_analyst.config import settings
from agentic_data_analyst.db import SessionLocal
from agentic_data_analyst.models import Analysis, User
from agentic_data_analyst.rate_limit import charge_guest

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class JobSubmission:
    analysis_id: UUID
    status: str


class CapacityExceeded(Exception):
    def __init__(self, *, global_limit: bool):
        self.global_limit = global_limit


class JobService:
    def submit(
        self, question: str, user_id: UUID, *, guest_peer: str | None = None
    ) -> JobSubmission:

        with SessionLocal.begin() as session:
            repository = AnalysisRepository(session)

            # Under READ COMMITTED, a waiter sees the previous submitter's commit
            # when its count statement runs. The lock is released at transaction end.
            session.execute(select(func.pg_advisory_xact_lock(73419021)))
            total, owned = session.execute(
                select(
                    func.count(), func.count().filter(Analysis.user_id == user_id)
                ).where(Analysis.status.in_(("queued", "running")))
            ).one()
            if owned >= (1 if guest_peer is not None else settings.user_job_limit):
                raise CapacityExceeded(global_limit=False)
            if total >= settings.global_job_limit:
                raise CapacityExceeded(global_limit=True)
            if guest_peer is not None:
                if not settings.guest_enabled:
                    raise HTTPException(403, "Live guest access is disabled.")
                owner = session.get(User, user_id, with_for_update=True)
                if (
                    not owner
                    or not owner.guest_expires_at
                    or owner.guest_expires_at <= datetime.now(UTC)
                ):
                    raise HTTPException(401, "Guest session expired.")
                charge_guest(user_id, guest_peer)
            analysis = repository.create(question, user_id)

            analysis_id = analysis.id

        try:
            execute_analysis.apply_async(
                args=[str(analysis_id)],
                task_id=str(analysis_id),
                retry=False,
                expires=settings.queue_ttl_seconds,
            )

        except Exception:  # noqa: BLE001 - recovery owns the already committed job
            logger.warning(
                "Task publication failed for analysis %s",
                analysis_id,
            )

        return JobSubmission(
            analysis_id=analysis_id,
            status=AnalysisStatus.QUEUED.value,
        )
