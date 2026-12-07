from dataclasses import dataclass
from threading import Lock
from typing import Any, Protocol

from agentic_data_analyst.graph_state import (
    initial_analyst_state,
)


class AnalystGraph(Protocol):
    def invoke(
        self,
        state: dict[str, Any],
    ) -> dict[str, Any]:
        ...


@dataclass(frozen=True)
class AnalysisResult:
    answer: str
    sql: str
    execution_success: bool
    retry_count: int
    query_result: dict[str, Any]

class AnalystBusyError(Exception):
    pass


class AnalystService:
    def __init__(
        self,
        graph: AnalystGraph,
        lock_timeout: float = 5.0,
    ):
        self.graph = graph
        self.graph_lock = Lock()
        self.lock_timeout = lock_timeout

    def ask(self, question: str) -> AnalysisResult:
        state = initial_analyst_state(question)

        acquired = self.graph_lock.acquire(
            timeout=self.lock_timeout
        )

        if not acquired:
            raise AnalystBusyError(
                "The analyst is currently busy."
            )

        try:
            result = self.graph.invoke(state)
        finally:
            self.graph_lock.release()

        execution_success = not result[
            "query_result"
        ]["is_error"]

        return AnalysisResult(
            answer=(
                result["final_answer"]
                if execution_success
                else "Unable to complete the SQL query."
            ),
            sql=result["generated_sql"],
            execution_success=execution_success,
            retry_count=result["retry_count"],
            query_result=result["query_result"],
        )