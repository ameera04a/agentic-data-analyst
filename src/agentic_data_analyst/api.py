import logging

from fastapi import FastAPI

from agentic_data_analyst.analysis_router import router

from agentic_data_analyst.api_schemas import (
    HealthResponse,
)


logger = logging.getLogger(__name__)


app = FastAPI(
    title="Agentic Data Analyst",
    description="Natural-language business intelligence API",
    version="1.0.0",
    telemetry={"logs": False},
)


app.include_router(router)


@app.get(
    "/health",
    response_model=HealthResponse,
    tags=["Health"],
)
def health() -> HealthResponse:

    return HealthResponse(status="ok")