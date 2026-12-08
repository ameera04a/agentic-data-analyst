import logging
from datetime import UTC, datetime, timedelta

from agentic_data_analyst.analysis_repository import (
    AnalysisRepository,
)
from agentic_data_analyst.analysis_tasks import (
    execute_analysis,
)
from agentic_data_analyst.celery_app import celery_app
from agentic_data_analyst.config import settings

logger = logging.getLogger(__name__)


@celery_app.task(name="analyses.recover")
def recover_analyses() -> None:

    from agentic_data_analyst.db import SessionLocal

    now = datetime.now(UTC)

    queued_cutoff = now - timedelta(seconds=settings.recovery_delay_seconds)

    running_cutoff = now - timedelta(seconds=settings.running_timeout_seconds)

    expiry_cutoff = now - timedelta(seconds=settings.queue_ttl_seconds)

    with SessionLocal.begin() as session:
        repository = AnalysisRepository(session)

        expired_ids = repository.fail_expired_queued(
            older_than=expiry_cutoff,
        )

        failed_ids = repository.fail_stale_running(
            older_than=running_cutoff,
        )

        queued_ids = repository.reserve_stale_queued(
            older_than=queued_cutoff,
            newer_than=expiry_cutoff,
            limit=settings.recovery_batch_size,
        )

    for analysis_id in queued_ids:
        try:
            execute_analysis.apply_async(
                args=[str(analysis_id)],
                task_id=str(analysis_id),
                retry=False,
                expires=120,
            )

        except Exception:  # noqa: BLE001 - the reservation will expire for another attempt
            logger.warning(
                "Recovery publication failed: %s",
                analysis_id,
            )

            continue

    logger.info(
        "Recovery finished: queued_candidates=%s, stale_running=%s, expired_queued=%s",
        len(queued_ids),
        len(failed_ids),
        len(expired_ids),
    )
