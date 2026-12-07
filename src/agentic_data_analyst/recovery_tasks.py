import logging
from datetime import datetime, timedelta, timezone

from agentic_data_analyst.celery_app import celery_app
from agentic_data_analyst.analysis_repository import (
    AnalysisRepository,
)
from agentic_data_analyst.analysis_tasks import (
    execute_analysis,
)


logger = logging.getLogger(__name__)

QUEUED_RECOVERY_SECONDS = 300
RUNNING_TIMEOUT_SECONDS = 300
MAX_QUEUE_SECONDS = 900
RECOVERY_BATCH_SIZE = 20


@celery_app.task(name="analyses.recover")
def recover_analyses() -> None:

    from agentic_data_analyst.db import SessionLocal

    now = datetime.now(timezone.utc)

    queued_cutoff = now - timedelta(
        seconds=QUEUED_RECOVERY_SECONDS
    )

    running_cutoff = now - timedelta(
        seconds=RUNNING_TIMEOUT_SECONDS
    )

    expiry_cutoff = now - timedelta(
        seconds=MAX_QUEUE_SECONDS
    )

    with SessionLocal.begin() as session:

        repository = AnalysisRepository(session)

        expired_ids = repository.fail_expired_queued(
            older_than=expiry_cutoff,
        )

        failed_ids = repository.fail_stale_running(
            older_than=running_cutoff,
        )

        queued_ids = repository.find_stale_queued(
            older_than=queued_cutoff,
            newer_than=expiry_cutoff,
            limit=RECOVERY_BATCH_SIZE,
        )

    for analysis_id in queued_ids:

        try:

            execute_analysis.apply_async(
                args=[str(analysis_id)],
                task_id=str(analysis_id),
                retry=False,
                expires=120,
            )

        except Exception:

            logger.exception(
                "Recovery publication failed: %s",
                analysis_id,
            )

            break

    logger.info(
        "Recovery finished: queued_candidates=%s, "
        "stale_running=%s, expired_queued=%s",
        len(queued_ids),
        len(failed_ids),
        len(expired_ids),
    )