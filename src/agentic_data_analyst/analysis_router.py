from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Request, Response

from agentic_data_analyst.analysis_repository import (
    AnalysisRepository,
)
from agentic_data_analyst.api_schemas import (
    AnalysisDetailResponse,
    AnalysisHistoryResponse,
    AnalysisSubmissionResponse,
    AnalysisSummaryResponse,
    AskRequest,
    RenameRequest,
)
from agentic_data_analyst.auth import Authenticated, GuestInfo
from agentic_data_analyst.config import settings
from agentic_data_analyst.db import SessionLocal
from agentic_data_analyst.job_service import CapacityExceeded, JobService
from agentic_data_analyst.rate_limit import enforce_rate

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
    payload: AskRequest, user: Authenticated, request: Request
) -> AnalysisSubmissionResponse:
    enforce_rate(f"submit:{user.id}", settings.submission_rate_limit)
    try:
        peer = request.client.host if request.client else "unknown"
        job = JobService().submit(
            payload.question,
            user.id,
            guest_peer=peer if isinstance(user, GuestInfo) else None,
        )
    except CapacityExceeded as exc:
        if exc.global_limit:
            raise HTTPException(
                503, "Analysis queue is full.", headers={"Retry-After": "15"}
            ) from None
        raise HTTPException(
            429, "Outstanding job limit reached.", headers={"Retry-After": "5"}
        ) from None
    return AnalysisSubmissionResponse(analysis_id=job.analysis_id, status=job.status)


@router.get(
    "/{analysis_id}",
    response_model=AnalysisDetailResponse,
)
def get_analysis(
    analysis_id: UUID,
    user: Authenticated,
) -> AnalysisDetailResponse:

    with SessionLocal() as session:
        repository = AnalysisRepository(session)

        analysis = repository.owned(analysis_id, user.id)

        if analysis is None:
            raise HTTPException(
                status_code=404,
                detail="Analysis not found.",
            )

        return AnalysisDetailResponse.model_validate(analysis)


@router.get(
    "",
    response_model=AnalysisHistoryResponse,
)
def list_analyses(
    user: Authenticated,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> AnalysisHistoryResponse:

    with SessionLocal() as session:
        repository = AnalysisRepository(session)

        analyses = repository.list_recent(
            user_id=user.id,
            limit=limit + 1,
            offset=offset,
        )

        has_more = len(analyses) > limit

        return AnalysisHistoryResponse(
            items=[
                AnalysisSummaryResponse.model_validate(analysis)
                for analysis in analyses[:limit]
            ],
            limit=limit,
            offset=offset,
            has_more=has_more,
        )


@router.patch("/{analysis_id}", response_model=AnalysisDetailResponse)
def rename_analysis(analysis_id: UUID, payload: RenameRequest, user: Authenticated):
    with SessionLocal.begin() as session:
        analysis = AnalysisRepository(session).owned(analysis_id, user.id, lock=True)
        if analysis is None:
            raise HTTPException(404, "Analysis not found.")
        analysis.title = payload.title
        return AnalysisDetailResponse.model_validate(analysis)


@router.delete("/{analysis_id}", status_code=204)
def delete_analysis(analysis_id: UUID, user: Authenticated):
    with SessionLocal.begin() as session:
        analysis = AnalysisRepository(session).owned(analysis_id, user.id, lock=True)
        if analysis is None:
            raise HTTPException(404, "Analysis not found.")
        if analysis.status in ("queued", "running"):
            raise HTTPException(409, "Active analyses cannot be deleted.")
        session.delete(analysis)
    return Response(status_code=204)
