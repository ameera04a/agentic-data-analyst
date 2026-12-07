import logging
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, Request

from agentic_data_analyst.analyst_graph import (
    build_analyst_graph,
)
from agentic_data_analyst.analyst_service import (
    AnalystService,
)
from agentic_data_analyst.api_schemas import (
    AskRequest,
    AskResponse,
    HealthResponse,
)

from agentic_data_analyst.analyst_service import (
    AnalystService,
    AnalystBusyError,
)

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    graph = build_analyst_graph()

    app.state.analyst_service = AnalystService(graph)

    try:
        yield
    finally:
        del app.state.analyst_service


app = FastAPI(
    title="Agentic Data Analyst",
    description="Natural-language business intelligence API",
    version="1.0.0",
    lifespan=lifespan,
    telemetry={"logs": False},
)


def get_analyst_service(request: Request) -> AnalystService:
    return request.app.state.analyst_service


@app.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    return HealthResponse(status="ok")


@app.post("/ask", response_model=AskResponse)
def ask(
    payload: AskRequest,
    service: AnalystService = Depends(get_analyst_service),
) -> AskResponse:

    try:
        result = service.ask(payload.question)

        return AskResponse(
            answer=result.answer,
            sql=result.sql,
            execution_success=result.execution_success,
            retry_count=result.retry_count,
        )
    except AnalystBusyError as exc:
        raise HTTPException(
            status_code=503,
            detail="The analyst is busy. Please try again.",
            headers={"Retry-After": "5"},
        ) from exc
    except Exception as exc:
        logger.exception("Analyst request failed")

        raise HTTPException(
            status_code=500,
            detail="The analyst could not process the request.",
        ) from exc