from agentic_data_analyst.analyst_service import (
    AnalystService,
)
import pytest

from agentic_data_analyst.analyst_service import (
    AnalystBusyError,
)

class FakeGraph:
    def invoke(self, state):
        return {
            "final_answer": "There are 100 orders.",
            "generated_sql": "SELECT COUNT(*) FROM orders",
            "query_result": {
                "is_error": False,
            },
            "retry_count": 0,
        }


def test_analyst_service_success():
    graph = FakeGraph()
    service = AnalystService(graph)

    result = service.ask("How many orders?")

    assert result.answer == "There are 100 orders."
    assert result.execution_success is True
    assert result.retry_count == 0
    assert result.sql == "SELECT COUNT(*) FROM orders"

def test_analyst_service_busy():
    service = AnalystService(
        FakeGraph(),
        lock_timeout=0.01,
    )

    service.graph_lock.acquire()

    try:
        with pytest.raises(AnalystBusyError):
            service.ask("How many orders?")
    finally:
        service.graph_lock.release()