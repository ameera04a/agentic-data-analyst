from typing import Any
from uuid import UUID
from datetime import datetime
from sqlalchemy import select, update, func
from sqlalchemy.orm import Session

from agentic_data_analyst.analysis_status import (
    AnalysisStatus,
)
from agentic_data_analyst.models import Analysis


class AnalysisRepository:

    def __init__(self, session: Session):
        self.session = session

    def create(self, question: str) -> Analysis:

        analysis = Analysis(
            question=question,
            title=question[:200],
            status=AnalysisStatus.QUEUED.value,
        )

        self.session.add(analysis)
        self.session.flush()

        return analysis

    def get(
        self,
        analysis_id: UUID,
    ) -> Analysis | None:

        return self.session.get(
            Analysis,
            analysis_id,
        )

    def list_recent(
        self,
        limit: int = 20,
        offset: int = 0,
    ) -> list[Analysis]:

        statement = (
            select(Analysis)
            .order_by(
                Analysis.created_at.desc(),
                Analysis.id.desc(),
            )
            .limit(limit)
            .offset(offset)
        )

        return list(
            self.session.scalars(statement).all()
        )

    def mark_running(
        self,
        analysis_id: UUID,
    ) -> bool:

        statement = (
            update(Analysis)
            .where(
                Analysis.id == analysis_id,
                Analysis.status
                == AnalysisStatus.QUEUED.value,
            )
            .values(
                status=AnalysisStatus.RUNNING.value,
                started_at=func.now(),
            )
            .returning(Analysis.id)
        )

        return (
            self.session.execute(statement)
            .scalar_one_or_none()
            is not None
        )

    def mark_completed(
        self,
        analysis_id: UUID,
        answer: str,
        generated_sql: str,
        query_result: dict[str, Any],
        retry_count: int,
    ) -> bool:

        statement = (
            update(Analysis)
            .where(
                Analysis.id == analysis_id,
                Analysis.status
                == AnalysisStatus.RUNNING.value,
            )
            .values(
                status=AnalysisStatus.COMPLETED.value,
                answer=answer,
                generated_sql=generated_sql,
                query_result=query_result,
                execution_success=True,
                retry_count=retry_count,
                completed_at=func.now(),
                error=None,
            )
            .returning(Analysis.id)
        )

        return (
            self.session.execute(statement)
            .scalar_one_or_none()
            is not None
        )

    def mark_failed(
        self,
        analysis_id: UUID,
        error: str,
        generated_sql: str | None = None,
        execution_success: bool | None = None,
        retry_count: int = 0,
    ) -> bool:

        statement = (
            update(Analysis)
            .where(
                Analysis.id == analysis_id,
                Analysis.status
                == AnalysisStatus.RUNNING.value,
            )
            .values(
                status=AnalysisStatus.FAILED.value,
                error=error,
                generated_sql=generated_sql,
                execution_success=execution_success,
                retry_count=retry_count,
                completed_at=func.now(),
            )
            .returning(Analysis.id)
        )

        return (
            self.session.execute(statement)
            .scalar_one_or_none()
            is not None
        )
    def find_stale_queued(
        self,
        older_than: datetime,
        newer_than: datetime,
        limit: int = 20,
    ) -> list[UUID]:

        statement = (
            select(Analysis.id)
            .where(
                Analysis.status
                == AnalysisStatus.QUEUED.value,
                Analysis.created_at <= older_than,
                Analysis.created_at > newer_than,
            )
            .order_by(Analysis.created_at.asc())
            .limit(limit)
        )

        return list(
            self.session.scalars(statement).all()
        )
    def fail_stale_running(
        self,
        older_than: datetime,
    ) -> list[UUID]:

        statement = (
            update(Analysis)
            .where(
                Analysis.status
                == AnalysisStatus.RUNNING.value,
                Analysis.started_at <= older_than,
            )
            .values(
                status=AnalysisStatus.FAILED.value,
                error="Analysis execution was interrupted.",
                completed_at=func.now(),
            )
            .returning(Analysis.id)
        )

        return list(
            self.session.scalars(statement).all()
        )
    def fail_expired_queued(
        self,
        older_than: datetime,
    ) -> list[UUID]:

        statement = (
            update(Analysis)
            .where(
                Analysis.status
                == AnalysisStatus.QUEUED.value,
                Analysis.created_at <= older_than,
            )
            .values(
                status=AnalysisStatus.FAILED.value,
                error="Analysis exceeded the queue time limit.",
                completed_at=func.now(),
            )
            .returning(Analysis.id)
        )

        return list(
            self.session.scalars(statement).all()
        )