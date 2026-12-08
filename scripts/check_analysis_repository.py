from uuid import uuid4

from agentic_data_analyst.analysis_repository import (
    AnalysisRepository,
)
from agentic_data_analyst.analysis_status import (
    AnalysisStatus,
)
from agentic_data_analyst.db import SessionLocal


def main():

    with SessionLocal() as session:
        repository = AnalysisRepository(session)

        try:
            from agentic_data_analyst.models import User

            user = User(email=f"{uuid4()}@example.com", password_hash="disabled")
            session.add(user)
            session.flush()
            analysis = repository.create("How many orders are there?", user.id)

            analysis_id = analysis.id

            assert analysis_id is not None

            assert analysis.status == (AnalysisStatus.QUEUED.value)

            print("PASS: Analysis created")

            retrieved = repository.get(analysis_id)

            assert retrieved is not None

            assert retrieved.question == ("How many orders are there?")

            print("PASS: Analysis retrieved")

            assert repository.get(uuid4()) is None

            print("PASS: Missing analysis handled")

            assert repository.mark_running(analysis_id) is True

            print("PASS: Job marked running")

            assert repository.mark_running(analysis_id) is False

            print("PASS: Duplicate claim rejected")

            assert (
                repository.mark_completed(
                    analysis_id=analysis_id,
                    answer="There are 100 orders.",
                    generated_sql=("SELECT COUNT(*) FROM orders"),
                    query_result={
                        "columns": ["order_count"],
                        "rows": [{"order_count": 100}],
                        "truncated": False,
                    },
                    retry_count=0,
                )
                is True
            )

            session.expire_all()

            completed = repository.get(analysis_id)

            assert completed is not None

            assert completed.status == (AnalysisStatus.COMPLETED.value)

            assert completed.execution_success is True

            assert completed.query_result["rows"] == [{"order_count": 100}]

            print("PASS: Analysis completed")

            assert repository.mark_running(analysis_id) is False

            assert (
                repository.mark_failed(
                    analysis_id,
                    error="Test error",
                )
                is False
            )

            print("PASS: Invalid transitions rejected")

            failed_analysis = repository.create("Test failure question", user.id)

            failed_id = failed_analysis.id

            assert repository.mark_running(failed_id) is True

            assert (
                repository.mark_failed(
                    failed_id,
                    error="Analysis failed.",
                )
                is True
            )

            session.expire_all()

            failed = repository.get(failed_id)

            assert failed is not None

            assert failed.status == (AnalysisStatus.FAILED.value)

            assert failed.error == "Analysis failed."

            print("PASS: Failed analysis stored")

            history = repository.list_recent(user.id, limit=20)

            assert len(history) <= 20

            assert all(
                history[i].created_at >= history[i + 1].created_at
                for i in range(len(history) - 1)
            )

            print("PASS: History pagination")

        finally:
            session.rollback()

            print("Test transaction rolled back")

    print("All repository checks passed.")


if __name__ == "__main__":
    main()
