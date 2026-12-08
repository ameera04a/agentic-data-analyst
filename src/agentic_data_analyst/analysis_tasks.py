import logging
from functools import lru_cache
from uuid import UUID

from celery.exceptions import SoftTimeLimitExceeded

from agentic_data_analyst.analysis_repository import (
    AnalysisRepository,
)
from agentic_data_analyst.celery_app import celery_app

logger = logging.getLogger(__name__)


@lru_cache(maxsize=1)
def get_worker_analyst():

    from agentic_data_analyst.analyst_graph import (
        build_analyst_graph,
    )
    from agentic_data_analyst.analyst_service import (
        AnalystService,
    )

    return AnalystService(build_analyst_graph())


@celery_app.task(
    name="analyses.execute",
    acks_late=True,
)
def execute_analysis(
    analysis_id: str,
) -> None:

    from agentic_data_analyst.db import SessionLocal

    job_id = UUID(analysis_id)

    with SessionLocal.begin() as session:
        repository = AnalysisRepository(session)

        if not repository.mark_running(job_id):
            return

        analysis = repository.get(job_id)

        if analysis is None:
            raise RuntimeError("Analysis not found")

        question = analysis.question

    try:
        analyst = get_worker_analyst()

        result = analyst.ask(question)

        with SessionLocal.begin() as session:
            repository = AnalysisRepository(session)

            if result.execution_success:
                safe_result = {
                    key: result.query_result[key]
                    for key in (
                        "columns",
                        "rows",
                        "truncated",
                        "returned_row_count",
                    )
                    if key in result.query_result
                }

                updated = repository.mark_completed(
                    analysis_id=job_id,
                    answer=result.answer,
                    generated_sql=result.sql,
                    query_result=safe_result,
                    retry_count=result.retry_count,
                )

            else:
                updated = repository.mark_failed(
                    analysis_id=job_id,
                    error="Unable to complete the SQL query.",
                    generated_sql=result.sql,
                    execution_success=False,
                    retry_count=result.retry_count,
                )

            if not updated:
                logger.warning(
                    "Analysis status could not be updated: %s",
                    job_id,
                )

    except SoftTimeLimitExceeded:
        with SessionLocal.begin() as session:
            repository = AnalysisRepository(session)

            repository.mark_failed(
                analysis_id=job_id,
                error="Analysis exceeded the time limit.",
            )

        raise

    except Exception:  # noqa: BLE001 - sanitize model and database errors at the task boundary
        logger.error(
            "Analysis execution failed: %s",
            job_id,
        )

        with SessionLocal.begin() as session:
            repository = AnalysisRepository(session)

            repository.mark_failed(
                analysis_id=job_id,
                error="Analysis could not be completed.",
            )

        raise RuntimeError("Analysis execution failed.") from None
