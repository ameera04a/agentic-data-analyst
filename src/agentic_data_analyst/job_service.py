import logging
from dataclasses import dataclass
from uuid import UUID

from agentic_data_analyst.db import SessionLocal
from agentic_data_analyst.analysis_repository import (
    AnalysisRepository,
)
from agentic_data_analyst.analysis_tasks import (
    execute_analysis,
)
from agentic_data_analyst.analysis_status import (
    AnalysisStatus,
)


logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class JobSubmission:
    analysis_id: UUID
    status: str


class JobService:

    def submit(self, question: str) -> JobSubmission:

        with SessionLocal.begin() as session:

            repository = AnalysisRepository(session)

            analysis = repository.create(question)

            analysis_id = analysis.id

        try:

            execute_analysis.apply_async(
                args=[str(analysis_id)],
                task_id=str(analysis_id),
                retry=False,
            )

        except Exception:

            logger.exception(
                "Task publication failed for analysis %s",
                analysis_id,
            )

        return JobSubmission(
            analysis_id=analysis_id,
            status=AnalysisStatus.QUEUED.value,
        )