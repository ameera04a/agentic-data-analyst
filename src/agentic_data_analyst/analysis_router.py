import logging
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query

from agentic_data_analyst.db import SessionLocal
from agentic_data_analyst.job_service import JobService

from agentic_data_analyst.analysis_repository import (
    AnalysisRepository,
)

from agentic_data_analyst.api_schemas import (
    AskRequest,
    AnalysisSubmissionResponse,
    AnalysisDetailResponse,
    AnalysisSummaryResponse,
    AnalysisHistoryResponse,
)


logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/analyses",
    tags=["Analyses"],
)


@router.post(
    "",
    response_model=AnalysisSubmissionResponse,
    status_code=202,
)
def submit_analysis(
    payload: AskRequest,
) -> AnalysisSubmissionResponse:

    try:

        service = JobService()

        submission = service.submit(
            payload.question
        )

        return AnalysisSubmissionResponse(
            analysis_id=submission.analysis_id,
            status=submission.status,
        )

    except Exception as exc:

        logger.exception(
            "Analysis submission failed"
        )

        raise HTTPException(
            status_code=500,
            detail="Unable to submit analysis.",
        ) from exc


@router.get(
    "/{analysis_id}",
    response_model=AnalysisDetailResponse,
)
def get_analysis(
    analysis_id: UUID,
) -> AnalysisDetailResponse:

    with SessionLocal() as session:

        repository = AnalysisRepository(session)

        analysis = repository.get(analysis_id)

        if analysis is None:

            raise HTTPException(
                status_code=404,
                detail="Analysis not found.",
            )

        return AnalysisDetailResponse.model_validate(
            analysis
        )


@router.get(
    "",
    response_model=AnalysisHistoryResponse,
)
def list_analyses(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> AnalysisHistoryResponse:

    with SessionLocal() as session:

        repository = AnalysisRepository(session)

        analyses = repository.list_recent(
            limit=limit + 1,
            offset=offset,
        )

        has_more = len(analyses) > limit

        return AnalysisHistoryResponse(
            items=[
                AnalysisSummaryResponse.model_validate(
                    analysis
                )
                for analysis in analyses[:limit]
            ],
            limit=limit,
            offset=offset,
            has_more=has_more,
        )