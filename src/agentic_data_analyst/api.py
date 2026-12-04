import logging
from contextlib import asynccontextmanager
from threading import Lock

from fastapi import FastAPI, HTTPException, Request

from agentic_data_analyst.analyst_graph import (
    build_analyst_graph,
)
from agentic_data_analyst.graph_state import (
    initial_analyst_state,
)
from agentic_data_analyst.api_schemas import (
    AskRequest,
    AskResponse,
    HealthResponse,
)


logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.graph = build_analyst_graph()
    app.state.graph_lock = Lock()

    try:
        yield
    finally:
        del app.state.graph
        del app.state.graph_lock


app = FastAPI(
    title="Agentic Data Analyst",
    description="Natural-language business intelligence API",
    version="1.0.0",
    lifespan=lifespan,
    telemetry={"logs": False},
)


@app.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    return HealthResponse(status="ok")


@app.post("/ask", response_model=AskResponse)
def ask(
    payload: AskRequest,
    request: Request,
) -> AskResponse:

    graph = request.app.state.graph
    graph_lock = request.app.state.graph_lock

    try:
        state = initial_analyst_state(
            payload.question
        )

        with graph_lock:
            result = graph.invoke(state)

        execution_success = not result[
            "query_result"
        ]["is_error"]

        return AskResponse(
            answer=(
                result["final_answer"]
                if execution_success
                else "Unable to complete the SQL query."
            ),
            sql=result["generated_sql"],
            execution_success=execution_success,
            retry_count=result["retry_count"],
        )

    except Exception as exc:
        logger.exception("Analyst request failed")

        raise HTTPException(
            status_code=500,
            detail="The analyst could not process the request.",
        ) from exc