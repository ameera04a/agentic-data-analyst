import json
import logging
from contextlib import asynccontextmanager
from uuid import UUID, uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from redis.exceptions import RedisError
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from agentic_data_analyst.analysis_router import router
from agentic_data_analyst.api_schemas import (
    ErrorResponse,
    HealthResponse,
)
from agentic_data_analyst.auth import router as auth_router
from agentic_data_analyst.auth import signing_key
from agentic_data_analyst.config import settings
from agentic_data_analyst.db import SessionLocal
from agentic_data_analyst.models import Analysis, User
from agentic_data_analyst.rate_limit import redis_client


@asynccontextmanager
async def lifespan(app: FastAPI):
    signing_key()
    yield


app = FastAPI(
    lifespan=lifespan,
    responses={
        422: {"model": ErrorResponse},
        503: {"model": ErrorResponse},
        500: {"model": ErrorResponse},
    },
    title="Agentic Data Analyst",
    description="Natural-language business intelligence API",
    version="1.0.0",
    telemetry={"logs": False},
)


app.include_router(auth_router)
app.include_router(router)


@app.middleware("http")
async def correlate(request: Request, call_next):
    try:
        request_id = UUID(request.headers.get("X-Request-ID", ""))
    except ValueError:
        request_id = uuid4()
    error_type = None
    try:
        response = await call_next(request)
    except Exception as exc:  # noqa: BLE001 - keep credentials out of error bodies and tracebacks
        error_type = type(exc).__name__
        response = JSONResponse({"detail": "Internal server error."}, status_code=500)
    response.headers["X-Request-ID"] = str(request_id)
    route = request.scope.get("route")
    logging.getLogger("uvicorn.error").log(
        logging.ERROR if error_type else logging.INFO,
        json.dumps(
            {
                "request_id": str(request_id),
                "method": request.method,
                "route": getattr(route, "path", None),
                "status": response.status_code,
                "error_type": error_type,
            }
        ),
    )
    return response


app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_methods=["GET", "POST", "PATCH", "DELETE"],
    allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
    expose_headers=["X-Request-ID", "Retry-After"],
)


@app.exception_handler(RequestValidationError)
async def invalid_input(request, exc):
    # Validation details can contain submitted passwords, even for malformed JSON.
    return JSONResponse({"detail": "Invalid request."}, status_code=422)


@app.exception_handler(SQLAlchemyError)
@app.exception_handler(RedisError)
async def unavailable(request, exc):
    return JSONResponse({"detail": "Backend service unavailable."}, status_code=503)


@app.api_route(
    "/health/ready",
    methods=["GET", "HEAD"],
    response_model=HealthResponse,
    tags=["Health"],
)
def ready():
    with SessionLocal() as session:
        session.execute(select(User.id, User.password_hash, User.guest_expires_at).limit(0))
        session.execute(select(Analysis.user_id, Analysis.last_recovery_at).limit(0))
    redis_client.ping()
    return HealthResponse(status="ready")


@app.get("/health/live", response_model=HealthResponse, tags=["Health"])
@app.get(
    "/health",
    response_model=HealthResponse,
    tags=["Health"],
)
def health() -> HealthResponse:

    return HealthResponse(status="ok")
