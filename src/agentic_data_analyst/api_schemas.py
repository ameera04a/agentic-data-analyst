from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from agentic_data_analyst.analysis_status import AnalysisStatus


class AskRequest(BaseModel):
    model_config = ConfigDict(
        str_strip_whitespace=True,
        extra="forbid",
    )

    question: str = Field(
        min_length=1,
        max_length=2000,
    )


class AskResponse(BaseModel):
    answer: str
    sql: str
    execution_success: bool
    retry_count: int


class HealthResponse(BaseModel):
    status: str


class AnalysisSubmissionResponse(BaseModel):
    analysis_id: UUID
    status: AnalysisStatus


class AnalysisDetailResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    question: str
    title: str
    status: AnalysisStatus

    answer: str | None
    generated_sql: str | None
    query_result: dict[str, Any] | None

    execution_success: bool | None
    retry_count: int
    error: str | None

    created_at: datetime
    started_at: datetime | None
    completed_at: datetime | None


class AnalysisSummaryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    question: str
    title: str
    status: AnalysisStatus
    created_at: datetime
    completed_at: datetime | None


class AnalysisHistoryResponse(BaseModel):
    items: list[AnalysisSummaryResponse]
    limit: int
    offset: int
    has_more: bool


class RenameRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    title: str = Field(min_length=1, max_length=200)


class ErrorResponse(BaseModel):
    detail: str
