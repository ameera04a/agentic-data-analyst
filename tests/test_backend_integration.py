"""Integration tests for the disposable services in docker-compose.test.yml."""

import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier
from unittest.mock import Mock
from uuid import UUID, uuid4

import pytest
from celery.contrib.testing.worker import start_worker
from celery.exceptions import SoftTimeLimitExceeded
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import create_engine, delete, text
from sqlalchemy.exc import ProgrammingError

from agentic_data_analyst import analysis_tasks, recovery_tasks
from agentic_data_analyst.agent_db import create_agent_engine
from agentic_data_analyst.analyst_service import AnalysisResult
from agentic_data_analyst.api import app
from agentic_data_analyst.auth import hasher
from agentic_data_analyst.config import settings
from agentic_data_analyst.db import SessionLocal
from agentic_data_analyst.models import Analysis, User

pytestmark = pytest.mark.skipif(
    os.getenv("ANALYST_INTEGRATION") != "1", reason="requires test Compose services"
)
PASSWORD = "test credential with spaces"


@pytest.fixture
def publisher(monkeypatch):
    real_publish = analysis_tasks.execute_analysis.apply_async
    monkeypatch.setattr(analysis_tasks.execute_analysis, "apply_async", Mock())
    return real_publish


@pytest.fixture
def client(publisher):
    assert (
        settings.database_url
        == "postgresql+psycopg://tester@127.0.0.1:55439/analyst_test"
    )
    assert settings.redis_url == "redis://127.0.0.1:56389/0"
    with TestClient(app, client=(str(uuid4()), 1234)) as client:
        yield client


@pytest.fixture
def account(client):
    ids = []

    def create():
        email = f"{uuid4()}@example.com"
        body = {"email": email.upper(), "password": PASSWORD}
        registered = client.post("/auth/register", json=body)
        assert registered.status_code == 201
        user = registered.json()
        ids.append(UUID(user["id"]))
        assert user == {"id": str(ids[-1]), "email": email}
        token = client.post("/auth/login", json={**body, "email": email}).json()[
            "access_token"
        ]
        return user, {"Authorization": f"Bearer {token}"}

    yield create
    with SessionLocal.begin() as session:
        session.execute(delete(Analysis).where(Analysis.user_id.in_(ids)))
        session.execute(delete(User).where(User.id.in_(ids)))


def submit(client, headers):
    response = client.post(
        "/analyses", json={"question": "Count orders"}, headers=headers
    )
    assert response.status_code == 202
    return response.json()["analysis_id"]


def test_credentials(client, account):
    user, headers = account()
    assert client.get("/users/me", headers=headers).json() == user
    assert client.get("/health/ready").status_code == 200
    with SessionLocal() as session:
        digest = session.get(User, UUID(user["id"])).password_hash
        assert digest.startswith("$argon2id$") and hasher.verify(digest, PASSWORD)
    assert (
        client.post(
            "/auth/register", json={"email": user["email"], "password": PASSWORD}
        ).status_code
        == 409
    )
    for email in (user["email"], "unknown@example.com"):
        assert (
            client.post(
                "/auth/login", json={"email": email, "password": "incorrect"}
            ).status_code
            == 401
        )


def test_owned_lifecycle(client, account, monkeypatch):
    _, owner = account()
    _, stranger = account()
    first = submit(client, owner)
    second = submit(client, owner)
    path = "/analyses/" + first
    for method in ("get", "patch", "delete"):
        response = client.request(
            method, path, headers=stranger, json={"title": "Other"}
        )
        assert response.status_code == 404
    assert client.get("/analyses", headers=stranger).json()["items"] == []
    for offset, expected in enumerate((second, first)):
        page = client.get(f"/analyses?limit=1&offset={offset}", headers=owner).json()
        assert page["items"][0]["id"] == expected
        assert page["has_more"] == (offset == 0)
    assert client.get("/analyses?limit=101", headers=owner).status_code == 422
    assert client.patch(path, headers=owner, json={"title": "  "}).status_code == 422
    assert (
        client.patch(path, headers=owner, json={"title": " Revised "}).json()["title"]
        == "Revised"
    )
    assert client.delete(path, headers=owner).status_code == 409
    table = {
        "columns": ["count"],
        "rows": [{"count": 3}],
        "truncated": False,
        "returned_row_count": 1,
    }
    analyst = Mock()
    analyst.ask.return_value = AnalysisResult("Three", "SELECT 3", True, 0, table)
    monkeypatch.setattr(analysis_tasks, "get_worker_analyst", lambda: analyst)
    with ThreadPoolExecutor(2) as pool:
        list(pool.map(analysis_tasks.execute_analysis.run, [first, first]))
    analyst.ask.assert_called_once()
    assert client.get(path, headers=owner).json()["query_result"] == table
    assert client.delete(path, headers=owner).status_code == 204
    assert client.get(path, headers=owner).status_code == 404


@pytest.mark.parametrize("global_limit", [False, True])
def test_concurrent_admission(client, account, monkeypatch, global_limit):
    owner = account()[1]
    other = account()[1] if global_limit else owner
    monkeypatch.setattr(settings, "user_job_limit", 5 if global_limit else 1)
    monkeypatch.setattr(settings, "global_job_limit", 1 if global_limit else 5)
    start = Barrier(4)

    def request(headers):
        start.wait(timeout=10)
        return client.post(
            "/analyses", headers=headers, json={"question": "Count orders"}
        ).status_code

    with ThreadPoolExecutor(4) as pool:
        codes = list(pool.map(request, [owner, other] * 2))
    assert sorted(codes) == [202] + [503 if global_limit else 429] * 3


def test_rate_windows(client, account, monkeypatch):
    _, owner = account()
    monkeypatch.setattr(settings, "submission_rate_limit", 1)
    submit(client, owner)
    rejected = client.post("/analyses", headers=owner, json={"question": "Another"})
    assert rejected.status_code == 429 and int(rejected.headers["Retry-After"]) > 0
    monkeypatch.setattr(settings, "auth_rate_limit", 2)
    assert (
        client.post(
            "/auth/login", json={"email": "a@example.com", "password": "x"}
        ).status_code
        == 429
    )


def test_recovery(client, account, monkeypatch):
    _, owner = account()
    publisher = analysis_tasks.execute_analysis.apply_async
    publisher.side_effect = ConnectionError("offline")
    jobs = [UUID(submit(client, owner)) for _ in range(3)]
    now = datetime.now(UTC)
    with SessionLocal.begin() as session:
        retry, expired, abandoned = [session.get(Analysis, i) for i in jobs]
        retry.created_at = now - timedelta(seconds=320)
        expired.created_at = now - timedelta(seconds=950)
        abandoned.status = "running"
        abandoned.started_at = now - timedelta(seconds=320)
    assert client.delete(f"/analyses/{jobs[2]}", headers=owner).status_code == 409
    publisher.reset_mock(side_effect=True)
    recovery_tasks.recover_analyses.run()
    recovery_tasks.recover_analyses.run()
    publisher.assert_called_once()
    assert publisher.call_args.kwargs["args"] == [str(jobs[0])]
    with SessionLocal() as session:
        assert [session.get(Analysis, i).status for i in jobs] == [
            "queued",
            "failed",
            "failed",
        ]


def test_soft_timeout(client, account, monkeypatch):
    _, owner = account()
    job = submit(client, owner)
    analyst = Mock()
    analyst.ask.side_effect = SoftTimeLimitExceeded()
    monkeypatch.setattr(analysis_tasks, "get_worker_analyst", lambda: analyst)
    with pytest.raises(SoftTimeLimitExceeded):
        analysis_tasks.execute_analysis.run(job)
    assert client.get(f"/analyses/{job}", headers=owner).json()["status"] == "failed"


def test_legacy_job_is_private(client, account):
    _, owner = account()
    with SessionLocal.begin() as session:
        legacy = Analysis(
            question="Historical job", title="Archived", status="completed"
        )
        session.add(legacy)
        session.flush()
        job_id = legacy.id
    try:
        path = f"/analyses/{job_id}"
        assert client.get(path, headers=owner).status_code == 404
        assert client.get("/analyses", headers=owner).json()["items"] == []
    finally:
        with SessionLocal.begin() as session:
            session.execute(delete(Analysis).where(Analysis.id == job_id))


def test_restricted_sql_credentials(client, monkeypatch):
    role = "reader_" + uuid4().hex
    with SessionLocal.begin() as session:
        session.execute(text(f"CREATE ROLE {role} LOGIN"))
        session.execute(text(f"GRANT SELECT ON public.orders TO {role}"))
    try:
        url = settings.database_url.replace("tester@", role + "@")
        monkeypatch.setattr(settings, "agent_database_url", SecretStr(url))
        restricted = create_agent_engine()
        try:
            with restricted.connect() as conn:
                conn.execute(text("SELECT order_id FROM public.orders LIMIT 0"))
                for table in ("users", "analyses"):
                    with pytest.raises(ProgrammingError) as denied:
                        conn.execute(text(f"SELECT * FROM app.{table} LIMIT 0"))
                    assert denied.value.orig.sqlstate == "42501"
                    conn.rollback()
        finally:
            restricted.dispose()

        monkeypatch.setattr(
            settings, "agent_database_url", SecretStr(settings.database_url)
        )
        privileged = create_agent_engine()
        try:
            with pytest.raises(RuntimeError, match="excessive"):
                privileged.connect()
        finally:
            privileged.dispose()
    finally:
        with SessionLocal.begin() as session:
            session.execute(text(f"REVOKE SELECT ON public.orders FROM {role}"))
            session.execute(text(f"DROP ROLE {role}"))


def test_upgrade_with_existing_history_and_reader(client):
    # Create a private scratch database on the fixed test cluster. Never migrate
    # backwards over a shared database to simulate a previous release.
    suffix = uuid4().hex
    database = "migration_" + suffix
    role = "legacy_reader_" + suffix
    admin = create_engine(settings.database_url, isolation_level="AUTOCOMMIT")
    scratch_url = settings.database_url.rsplit("/", 1)[0] + "/" + database
    scratch = create_engine(scratch_url)
    env = {
        **os.environ,
        "DATABASE_URL": scratch_url,
        "AGENT_DATABASE_URL": scratch_url.replace("tester@", role + "@"),
    }
    with admin.connect() as conn:
        conn.execute(text(f"CREATE DATABASE {database}"))
        conn.execute(text(f"CREATE ROLE {role}"))
    try:
        with scratch.begin() as conn:
            conn.execute(text("CREATE EXTENSION vector"))

        def upgrade(revision):
            subprocess.run(
                [sys.executable, "-m", "alembic", "upgrade", revision],
                env=env,
                check=True,
            )

        upgrade("9f2cf6a1ee56")
        with scratch.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO app.analyses (id,question,title) VALUES (:id,'old','old')"
                ),
                {"id": uuid4()},
            )
            conn.execute(text(f"GRANT USAGE ON SCHEMA app TO {role}"))
            conn.execute(text(f"GRANT SELECT ON app.analyses TO {role}"))
        upgrade("b734e09c1601")
        original_owner = uuid4()
        with scratch.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO app.users (id, email, password_hash) VALUES (:id, 'existing@example.org', 'original-hash')"
                ),
                {"id": original_owner},
            )
            conn.execute(
                text(
                    "INSERT INTO app.analyses (id,user_id,question,title) VALUES (:id,:owner,'owned','owned')"
                ),
                {"id": uuid4(), "owner": original_owner},
            )
        upgrade("head")
        with scratch.connect() as conn:
            assert conn.execute(
                text(
                    "SELECT email,password_hash,guest_expires_at FROM app.users WHERE id=:id"
                ),
                {"id": original_owner},
            ).one() == ("existing@example.org", "original-hash", None)
            assert (
                conn.scalar(
                    text("SELECT user_id FROM app.analyses WHERE question='owned'")
                )
                == original_owner
            )
            assert conn.execute(
                text("SELECT user_id,question FROM app.analyses WHERE question='old'")
            ).one() == (None, "old")
            for table in ("users", "analyses"):
                assert not conn.scalar(
                    text("SELECT has_table_privilege(:role,:table,'SELECT')"),
                    {"role": role, "table": f"app.{table}"},
                )
    finally:
        scratch.dispose()
        with admin.connect() as conn:
            conn.execute(text(f"DROP DATABASE {database}"))
            conn.execute(text(f"DROP ROLE {role}"))
        admin.dispose()


def test_broker_delivery(client, account, publisher, monkeypatch):
    from agentic_data_analyst.celery_app import celery_app

    _, headers = account()
    analyst = Mock()
    analyst.ask.return_value = AnalysisResult(
        "Three", "SELECT 3", True, 0, {"rows": [{"count": 3}]}
    )
    monkeypatch.setattr(analysis_tasks, "get_worker_analyst", lambda: analyst)
    monkeypatch.setattr(analysis_tasks.execute_analysis, "apply_async", publisher)
    with start_worker(celery_app, pool="solo", perform_ping_check=False):
        job = submit(client, headers)
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            detail = client.get(f"/analyses/{job}", headers=headers).json()
            if detail["status"] == "completed":
                break
            time.sleep(0.1)
        assert detail["answer"] == "Three"
        analyst.ask.assert_called_once_with("Count orders")


@pytest.fixture
def guests(client, monkeypatch):
    from agentic_data_analyst.rate_limit import redis_client

    monkeypatch.setattr(settings, "guest_enabled", True)
    redis_client.delete("guest:budget")  # fixture client asserts dedicated test Redis
    ids = []

    def create():
        response = client.post("/auth/guest")
        assert response.status_code == 201
        headers = {"Authorization": "Bearer " + response.json()["access_token"]}
        profile = client.get("/users/me", headers=headers).json()
        assert (
            profile["account_type"] == "guest"
            and profile["remaining"] == settings.guest_daily_limit
        )
        ids.append(UUID(profile["id"]))
        return ids[-1], headers

    yield create
    with SessionLocal.begin() as session:
        session.execute(delete(Analysis).where(Analysis.user_id.in_(ids)))
        session.execute(delete(User).where(User.id.in_(ids)))
    redis_client.delete("guest:budget")


def test_guest_ownership_expiry_cleanup(client, guests, account, monkeypatch):
    owner, headers = guests()
    _, other = guests()
    reg, registered = account()
    registered_job = submit(client, registered)
    job = submit(client, headers)
    for actor, target in [(other, job), (registered, job), (headers, registered_job)]:
        for method in ("get", "patch", "delete"):
            assert (
                client.request(
                    method,
                    "/analyses/" + target,
                    headers=actor,
                    json={"title": "Change"},
                ).status_code
                == 404
            )
    with SessionLocal.begin() as session:
        user = session.get(User, owner)
        assert user.email is None and user.password_hash is None
        user.guest_expires_at = datetime.now(UTC) - timedelta(seconds=2)
    assert client.get("/analyses", headers=headers).status_code == 401
    recovery_tasks.cleanup_guests.run()
    with SessionLocal() as session:
        assert session.get(Analysis, UUID(job))
    fake = Mock()
    fake.ask.return_value = AnalysisResult(
        "Three", "SELECT 3", True, 0, {"rows": [{"count": 3}]}
    )
    monkeypatch.setattr(analysis_tasks, "get_worker_analyst", lambda: fake)
    analysis_tasks.execute_analysis.run(job)
    recovery_tasks.cleanup_guests.run()
    with SessionLocal() as session:
        assert (
            session.get(User, owner) is None
            and session.get(Analysis, UUID(job)) is None
        )
        assert session.get(User, UUID(reg["id"])) and session.get(
            Analysis, UUID(registered_job)
        )


@pytest.mark.parametrize(
    "scope", ["identity", "network", "budget", "outstanding", "capacity"]
)
def test_concurrent_guest_limits(client, guests, monkeypatch, scope):
    if scope in ("identity", "network", "budget"):
        monkeypatch.setattr(
            settings,
            {
                "identity": "guest_daily_limit",
                "network": "guest_submissions_per_ip",
                "budget": "guest_global_budget",
            }[scope],
            1,
        )
    if scope == "capacity":
        monkeypatch.setattr(settings, "global_job_limit", 1)
    owner = guests()[1]
    other = owner if scope in ("identity", "outstanding") else guests()[1]
    start = Barrier(4)

    def post(headers):
        start.wait(timeout=10)
        return client.post(
            "/analyses", headers=headers, json={"question": "How many orders?"}
        )

    with ThreadPoolExecutor(4) as pool:
        actors = (
            [owner, other, guests()[1], guests()[1]]
            if scope == "capacity"
            else [owner, other] * 2
        )
        replies = list(pool.map(post, actors))
    assert (
        sorted(r.status_code for r in replies)
        == [202] + [503 if scope == "capacity" else 429] * 3
    )
    assert all("Retry-After" in r.headers for r in replies if r.status_code != 202)
    if scope in ("identity", "network", "budget"):
        job = next(r.json()["analysis_id"] for r in replies if r.status_code == 202)
        with SessionLocal.begin() as session:
            session.get(Analysis, UUID(job)).status = "completed"
        again = client.post("/analyses", headers=other, json={"question": "More?"})
        assert again.status_code == 429 and "outstanding" not in again.text.lower()


def test_guest_creation_controls(client, guests, monkeypatch):
    from redis.exceptions import ConnectionError

    from agentic_data_analyst import rate_limit

    monkeypatch.setattr(settings, "guest_sessions_per_ip", 1)
    _, headers = guests()
    assert client.post("/auth/guest").status_code == 429
    monkeypatch.setattr(rate_limit, "reserve", Mock(side_effect=ConnectionError()))
    assert client.post("/auth/guest").status_code == 503
    assert (
        client.post(
            "/analyses", headers=headers, json={"question": "Count?"}
        ).status_code
        == 503
    )
    monkeypatch.setattr(settings, "guest_enabled", False)
    assert client.post("/auth/guest").status_code == 403
    assert (
        client.post(
            "/analyses", headers=headers, json={"question": "Count?"}
        ).status_code
        == 403
    )


def test_guest_token_expiry_and_kind(client, guests):
    import jwt

    owner, headers = guests()
    secret = settings.jwt_secret.get_secret_value()
    claims = jwt.decode(
        headers["Authorization"].split()[1], secret, algorithms=["HS256"]
    )
    assert claims["kind"] == "guest" and claims["sub"] == str(owner)
    assert 0 < claims["exp"] - time.time() <= settings.guest_token_minutes * 60
    for invalid in ({**claims, "exp": 1}, {**claims, "kind": "registered"}):
        token = jwt.encode(invalid, secret, algorithm="HS256")
        assert (
            client.get(
                "/users/me", headers={"Authorization": "Bearer " + token}
            ).status_code
            == 401
        )
