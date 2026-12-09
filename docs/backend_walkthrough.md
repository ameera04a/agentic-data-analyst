# Agentic Data Analyst backend walkthrough

An analysis UUID is both the polling handle for the browser and the identifier passed to Celery. PostgreSQL holds the question, owner, state and final result. Redis carries short-lived rate counters and Celery messages. The API can acknowledge a durable submission while the worker is offline.

## Processes and data boundaries

```mermaid
flowchart LR
    Browser -->|JSON and bearer token| API[FastAPI on host]
    API -->|users and owned analyses| App[(PostgreSQL app schema)]
    API -->|rate check and publish| Redis[(Redis)]
    Beat[Celery Beat] -->|recovery tick| Redis
    Redis --> Worker[Celery prefork worker]
    Worker -->|claim and finish| App
    Worker --> Graph[AnalystService and LangGraph]
    Graph -->|schema retrieval| Registry[(Schema registry and pgvector)]
    Graph -->|validated SQL under reader login| Olist[(Olist tables)]
    Graph -->|existing model calls| Groq
```

App, registry and Olist are logical areas in the same PostgreSQL database. The worker has an application connection for persistence and a separate login for generated SQL. Docker Compose runs PostgreSQL, Redis, one Beat scheduler and a worker with two child processes. Uvicorn runs on the host.

## Responsibility map

Python modules below live in `src/agentic_data_analyst/` unless a path is shown.

| File | Responsibility |
|---|---|
| `api.py` | Creates the FastAPI app, checks the signing key at startup, mounts routers, handles validation and dependency errors, implements CORS, request IDs and probes. |
| `auth.py` | Credential, token and public user schemas, rate-protected register/login, Argon2id hashing, JWT issuance and verification, current-user lookup. |
| `rate_limit.py` | Redis client, atomic fixed-window counter and authentication IP dependency. |
| `analysis_router.py` | Submission, detail, history, rename and delete. Maps capacity failures into HTTP responses. |
| `api_schemas.py` | Question/title validation and response contracts including tabular results and history metadata. |
| `job_service.py` | Serializes admissions, counts outstanding jobs, commits the job and attempts publication. |
| `analysis_repository.py` | Owned queries, ordering and pagination, conditional state transitions, stale-job updates and recovery reservations. |
| `analysis_status.py` | Defines the four persisted states. |
| `models.py` | SQLAlchemy metadata for Olist, schema registry, users and analyses. |
| `db.py` | Application engine and session factory, pool pre-ping and database diagnostics. |
| `agent_db.py` | Creates the restricted SQL engine and checks effective privileges on new connections. |
| `config.py` | Environment configuration, secret handling, limits and timing validation. |
| `celery_app.py` | Redis broker, serialization, prefetch, time limits, Beat schedule and child-process pool reset. |
| `analysis_tasks.py` | Claims and executes one job, filters the stored result, and handles terminal errors. |
| `recovery_tasks.py` | Expires queued rows, fails abandoned claims and republishes reserved candidates. |
| `analyst_service.py` | `AnalystService.ask` initializes graph state, serializes access to its graph instance and returns an `AnalysisResult`. |
| `analyst_graph.py`, `graph_nodes.py`, `graph_state.py` | Graph construction and SQL retry routing, analytical node implementations, state definition and initialization respectively. |
| `tools/schema_search.py`, `tools/table_schema.py`, `tools/sql_execution.py` | Schema search, schema details and bounded read-only SQL execution. `sql_validation.py` validates generated queries. |
| `hybrid_retrieval.py`, `dense_retrieval.py`, `lexical_retrieval.py`, `reranking.py` | Existing schema candidate search and ranking. `embedding_service.py` and `embedding_config.py` supply embeddings and model settings. |
| `llm_client.py` | Constructs the existing Groq client. |
| `alembic/env.py` | Uses the configured database URL and includes the public and app schemas in migration comparisons. |
| `alembic/versions/9f2cf6a1ee56_create_analyses_table.py` | Previous head, establishes the app schema, analyses and status constraints. |
| `alembic/versions/b734e09c1601_add_users_and_ownership.py` | Adds users, nullable ownership, recovery timestamp, history index and reader privilege checks. |
| `docker-compose.yml`, `Dockerfile`, `.dockerignore` | Local services, non-root Python worker image, build-context allowlist. Beat uses the worker image. |
| `docker/init.sql` | Enables pgvector on initial database creation. Existing databases keep their contents. |
| `docker-compose.test.yml`, `scripts/test_backend.py` | Separate loopback test services with temporary storage and a runner that pins test connection URLs. |
| `scripts/submit_analysis_job.py`, `scripts/check_analysis_repository.py` | Submit via bearer-authenticated HTTP or exercise the repository in a rolled-back diagnostic transaction. |
| `tests/test_api.py`, `tests/test_backend_integration.py` | HTTP boundary tests and database, broker, concurrency, migration and ACL integration tests. |
| `tests/test_analyst_service.py`, `tests/test_graph_routing.py`, `tests/test_sql_evaluator.py` | Existing regression coverage for the analytical service, routing and evaluation logic. |

The remaining modules support the existing analytical workflow or developer tooling. `schema_sync.py`, `schema_documents.py`, `schema_introspection.py` and `business_metadata.py` maintain and describe the searchable catalog. `ingestion.py` and `validation.py` support the existing Olist dataset. `agent_loop.py`, `agent_prompt.py`, `langchain_agent.py`, `langchain_tools.py`, `langchain_run_summary.py` and `tools/registry.py` support earlier analytical entry points. `retrieval_eval_cases.py`, `retrieval_evaluation.py`, `sql_eval_cases.py` and `sql_evaluator.py` belong to the evaluation harness. The public API exposes the job routes listed below.

## Register, log in and verify a request

1. Send JSON with `email` and `password` to `POST /auth/register`. In `rate_limit.py`, `limit_auth` charges the connection's peer address. In `auth.py`, `Registration` validates the email and accepts a password of 12–256 characters. Whitespace in a password is significant.
2. `register` hashes the password outside the database transaction. Argon2 generates a fresh salt and stores parameters, salt and digest in the encoded hash. A single PostgreSQL insert lowercases the validated email and uses `ON CONFLICT DO NOTHING RETURNING`. The unique constraint handles two concurrent registrations. A conflict returns 409. Success returns 201 with only the user's UUID and email.
3. `POST /auth/login` accepts the same JSON fields. `login` finds the normalized email, closes the session, then verifies the password. Unknown users undergo a dummy hash verification. A mismatch returns 401. Success returns `{"access_token":"<JWT>","token_type":"bearer"}`.
4. Send `Authorization: Bearer <JWT>` to `GET /users/me` or any analyses route. The `Authenticated` dependency resolves to `current_user`. PyJWT verifies the signature with the server's configured HS256 key, requires both subject and expiration, and checks expiration. The dependency parses the subject as a UUID and loads the user. Missing, invalid or expired credentials receive 401 and a Bearer challenge.
5. The public `UserInfo` projection crosses the HTTP boundary. Request validation failures return a generic 422 because validation inputs can contain submitted passwords. The signing key belongs to this API and should be generated independently for each deployment.

## Submit, execute and poll

```mermaid
sequenceDiagram
    participant B as Browser
    participant A as API
    participant P as PostgreSQL
    participant R as Redis broker
    participant W as Worker
    B->>A: POST /analyses with question
    A->>R: Consume per-user rate quota
    A->>P: Lock admission, count open jobs, insert queued, commit
    A->>R: Publish analyses.execute(UUID)
    A-->>B: 202 with analysis_id and queued
    R->>W: Deliver task
    W->>P: Conditional queued to running, read question, commit
    W->>W: AnalystService.ask
    W->>P: Conditional running to completed or failed, commit
    B->>A: GET /analyses/{id}
    A->>P: Select by UUID and authenticated owner
    A-->>B: State, timestamps and result
```

`analysis_router.submit_analysis` accepts a stripped question of 1–2,000 characters and calls `enforce_rate`. `job_service.JobService.submit` obtains a transaction-scoped PostgreSQL advisory lock shared by every API process. One count returns the global and owner-specific totals for queued and running rows. The engine uses READ COMMITTED so the next count sees the previous lock holder's commit. The owner limit produces 429. Global saturation produces 503. `AnalysisRepository.create` flushes the new row to obtain its UUID. Leaving `SessionLocal.begin()` commits before any publication.

`execute_analysis.apply_async` sends a JSON message containing the UUID. `analysis_tasks.execute_analysis` calls `AnalysisRepository.mark_running`, an update conditional on ID, queued state and age. The winning worker reads the question and commits. A duplicate delivery returns immediately. Inference runs outside that transaction. `get_worker_analyst` caches a service per child. `build_analyst_graph` wires `discover_schema`, `generate_sql`, `execute_sql` and `answer_question`. `route_after_sql` controls the existing SQL retry path.

In a new transaction, `mark_completed` stores the answer, SQL, retry count and JSONB result. The worker allows `columns`, `rows`, `truncated` and `returned_row_count` through to the frontend. Preserve column order from `columns` when rendering tables. SQL execution serializes decimals and dates as strings. On unsuccessful SQL, `mark_failed` stores a public error and the generated SQL. Both terminal updates require a running row.

## Ownership, pagination and edits

| Operation | Contract |
|---|---|
| `POST /analyses` | Body `{"question":"How many orders are there?"}`. Returns 202 and an analysis UUID. The authenticated UUID supplies ownership. |
| `GET /analyses/{id}` | Returns the owned detail. Poll until `completed` or `failed`. Question, title, result and timestamps are available according to state. |
| `GET /analyses?limit=20&offset=0` | `list_recent` filters by owner, then orders by creation time and UUID descending. The route reads one extra row to produce `has_more`. Limit is 1–100, offset is nonnegative. |
| `PATCH /analyses/{id}` | Body `{"title":"Order count"}`. Accepts 1–200 stripped characters. Returns the updated detail. |
| `DELETE /analyses/{id}` | Returns 204 with an empty body for a terminal job. Queued and running jobs return 409. |
| `GET /health/live`, `GET /health` | Return `{"status":"ok"}` while the API can serve requests. |
| `GET /health/ready` | Checks the application columns in both tables and pings Redis. Returns ready or 503. |

`AnalysisRepository.owned` applies both predicates in SQL. A missing ID and another user's ID have the same 404. Rename and delete use `SELECT ... FOR UPDATE` so their decision and write occur under one row lock. Old records keep a null owner. They continue through recovery and count toward global capacity while remaining invisible in user queries. The owner/created-at/UUID composite index supports history scans.

## Redis, failure paths and operations

- `rate_limit.enforce_rate` runs a Lua script containing the increment, first-hit expiry and rejection check. Authentication shares one counter per peer across register and login. Submission uses a separate key per user. Rejection includes the remaining window in `Retry-After`. A capacity rejection still consumes the submission attempt.
- A failed Redis limit check returns 503 before job creation or password hashing. Owner reads and edits use PostgreSQL and can still work during a Redis outage. Database errors get a generic 503. SQLAlchemy hides bound parameters.
- A crash between commit and publish leaves a queued row. A publish exception also leaves the durable job queued and the HTTP request accepted. `recover_analyses` can repair both. There is no transaction spanning Redis and PostgreSQL.
- Beat publishes `analyses.recover` every 60 seconds, with a 55-second message expiry. Run one scheduler. `reserve_stale_queued` locks a bounded batch with `SKIP LOCKED` and writes `last_recovery_at` before publishing outside the transaction. Another sweep must wait for the recovery delay to pass before republishing the same row. An interrupted recovery reservation expires naturally.
- A soft timeout at 120 seconds marks the job failed. A hard timeout at 150 seconds or an abrupt worker exit may leave it running. Recovery fails abandoned running rows once their start time exceeds the configured threshold. A late terminal write cannot overwrite recovery's decision. Stale running jobs are terminal to avoid automatically repeating a potentially billed inference.
- Queued rows older than their lifetime are ineligible for worker claims and are failed by recovery. Recovery needs a working worker, broker and database. Delays under backlog can extend the time before the client sees failure.
- Celery uses late acknowledgements for execution, prefetch one per worker slot, JSON payloads and no Celery result backend. `reset_child_pool` disposes inherited pool references with `close=False` during prefork initialization. Database sessions are short-lived. AI service construction happens inside the child.
- `api.correlate` accepts a UUID request ID or generates one. Completed requests emit JSON fields for route template, method, status and ID. The ID returns as `X-Request-ID`. Worker messages use the analysis UUID for tracing. The run command disables Uvicorn's separate access log, which would otherwise include query strings.

## Configuration, migration and startup

Keep the project's existing database, Compose project name, volumes, model cache and worker credentials. Set these values in local untracked configuration. Substitute actual local values for angle-bracket placeholders. URL-encode credentials where necessary.

```dotenv
POSTGRES_DB=<existing-olist-db>
POSTGRES_USER=<existing-db-owner>
POSTGRES_PASSWORD=<existing-db-password>
POSTGRES_PORT=<existing-host-port>
DATABASE_URL=postgresql+psycopg://<app-user>:<password>@127.0.0.1:<port>/<db>
AGENT_DATABASE_URL=postgresql+psycopg://<olist-reader>:<password>@127.0.0.1:<port>/<db>
REDIS_URL=redis://127.0.0.1:6379/0
JWT_SECRET=<random-signing-key-at-least-32-characters>
GROQ_API_KEY=<worker-model-api-key>
```

On PowerShell, `$env:JWT_SECRET = python -c "import secrets; print(secrets.token_urlsafe(48))"` sets a random key in the current shell. Persist a single generated value in your private API configuration for tokens to survive restarts. For containers, `.env.worker` overrides the two PostgreSQL URLs with host `db` and port `5432`, and Redis with `redis://redis:6379/0`. Use the existing dedicated analytical login with SELECT on the Olist business tables. The app-schema owner runs migrations. A misconfigured privileged analytical login can cause migration or worker connection checks to fail.

| Environment setting | Default | Meaning |
|---|---:|---|
| ACCESS_TOKEN_MINUTES | 30 | Bearer token lifetime |
| CORS_ORIGINS | localhost and 127.0.0.1 on port 5173 | JSON list of allowed React origins including scheme and port |
| RATE_WINDOW_SECONDS | 60 | Window beginning with the first attempt |
| AUTH_RATE_LIMIT / SUBMISSION_RATE_LIMIT | 10 / 10 | Authentication attempts per peer / submissions per user per window |
| USER_JOB_LIMIT / GLOBAL_JOB_LIMIT | 3 / 50 | Outstanding rows allowed |
| RECOVERY_DELAY_SECONDS / QUEUE_TTL_SECONDS | 300 / 900 | Minimum republish interval / maximum queued age |
| RUNNING_TIMEOUT_SECONDS | 300 | Abandonment threshold, must exceed 150 |
| RECOVERY_BATCH_SIZE | 20 | Maximum republish candidates per sweep |
| GROQ_MODEL | openai/gpt-oss-120b | Existing analytical model configuration |

From the repository root, after configuring those values, run the following in order. On an existing deployment, pause old API and worker processes before upgrading and restart them with the new code.

```powershell
uv sync --locked
docker compose config --quiet
docker compose up -d --wait db redis
uv run alembic current
uv run alembic upgrade head
uv run alembic current
docker compose build worker
docker compose up -d worker beat
uv run uvicorn agentic_data_analyst.api:app --host 127.0.0.1 --port 8000 --no-access-log
```

Revision `b734e09c1601` extends `9f2cf6a1ee56`. It leaves Olist tables and rows intact. PostgreSQL enforces unique normalized emails and the analysis foreign key. The migration revokes public app access, removes explicit schema/table grants for the configured reader when present, and checks inherited access. The restricted engine checks privileges again when opening a physical connection. For a database with pre-existing tables but no Alembic revision, inspect its migration history before running upgrades. Downgrading the new revision removes users and ownership and loses account data.

Open `http://127.0.0.1:8000/docs` for interactive OpenAPI. Register, log in, enter the bearer token in Authorize, then submit a question and poll its detail. A live model run additionally requires the existing Olist data, synchronized registry, model cache or model downloads, and working provider credentials.

## Test strategy

```powershell
docker compose -f docker-compose.test.yml up -d --wait
uv run python scripts/test_backend.py
docker compose -f docker-compose.test.yml stop
```

The runner upgrades the dedicated test database, runs `alembic check`, and executes `python -m pytest -q -p no:cacheprovider`. It points at a loopback-only PostgreSQL test cluster on 55439 and Redis on 56389. The test services use tmpfs. Stopping them discards their temporary state. To run only offline regressions and boundary tests with application configuration loaded, use `uv run pytest -q -p no:cacheprovider tests/test_api.py tests/test_graph_routing.py tests/test_analyst_service.py tests/test_sql_evaluator.py`.

HTTP tests cover missing/invalid/expired bearer tokens, validation redaction and service outages. Integration tests use distinct users and real PostgreSQL transactions and Redis counters. A barrier releases concurrent submitters together. Two threads deliver the same analysis to the worker function. Most tests stub publication to control delivery order. A solo Celery worker exercises a real broker round trip with a fake analyst. Recovery tests move timestamps in the isolated database. The migration test creates its own database on the test cluster, seeds a prior-revision job and reader grants, upgrades, checks preserved data and ACLs, and removes its scratch database. No test requires provider credentials.

To reproduce the Linux prefork check, keep the test services running after the pytest suite. From PowerShell:

```powershell
docker build --quiet -t analyst-backend-review:local .
Get-Content -Raw tests/prefork_smoke.py | docker run --rm -i --network agentic-analyst-tests_default -e DATABASE_URL=postgresql+psycopg://tester@db:5432/analyst_test -e REDIS_URL=redis://redis:6379/0 analyst-backend-review:local python -
```

`tests/prefork_smoke.py` starts a real Linux prefork pool with one slot on a unique queue. A fake analyst sleeps through accelerated two- and four-second deadlines. The second job ignores the soft signal, forcing the parent to kill its child. A replacement child completes a third job. The check advances the abandoned row's timestamp, invokes the same recovery task Beat schedules, and verifies the failed state. Celery's timeout and child-exit error logs are expected during this check.

## Interview questions and answers

1. **What does HTTP 202 guarantee here?** `JobService.submit` has committed the queued row. Execution and even successful broker publication can still be pending.
2. **What would go wrong if publication came first?** A fast worker could query an uncommitted UUID, skip it, and leave the later committed row undispatched.
3. **What closes the opposite crash window?** Beat eventually schedules a scan of stale committed rows. The scan republishes eligible UUIDs.
4. **Why does the task carry only a UUID?** The worker fetches the authoritative question after claiming the row. Questions and result data stay out of broker payloads.
5. **Can identical Celery task IDs prevent duplicate execution?** The decisive check is the conditional SQL update in `mark_running`. Only one delivery can change queued to running.
6. **How do two API processes enforce the same capacity?** Both acquire the same PostgreSQL transaction advisory lock before reading counts and inserting. The lock releases on commit or rollback.
7. **Why explicitly choose READ COMMITTED?** Each count needs a fresh statement snapshot after waiting for the previous transaction to finish.
8. **What releases a job slot?** A durable transition from queued or running into a terminal status removes it from the count.
9. **Why keep admission counts in PostgreSQL?** The counted rows and the insert share one transaction. A separate Redis semaphore would require reconciliation after partial failures.
10. **Why is the rate counter in Redis?** Its lifetime is short and all API processes need the same expiring counter. One Lua invocation handles increment and expiry atomically.
11. **How does the API respond to a Redis outage?** Register, login and submission fail closed with 503 at their rate checks. A valid token can still read an owned result if PostgreSQL is healthy.
12. **How is an email collision handled during concurrent registration?** The database unique constraint arbitrates the conflict and the losing insert returns no row, producing 409.
13. **How are passwords protected at rest?** Argon2id stores a salted, parameterized hash. `login` verifies the supplied value using the encoded parameters.
14. **Why hash a dummy credential?** Unknown-account login attempts still incur a password verification, reducing timing differences that reveal which emails exist.
15. **Which token fields identify the caller?** `sub` contains the UUID. `exp` limits validity. `current_user` verifies HS256 and looks up the subject before resolving the dependency.
16. **How does the server stop an IDOR?** The detail and mutation queries include the authenticated owner in SQL. A guessed UUID belonging to someone else yields 404.
17. **What happened to development history created before registration?** Its owner remains NULL. Equality with an authenticated UUID never matches those rows.
18. **Why reject active deletion?** The worker and recovery need the persistent state to claim, finish or fail the job. A 409 keeps that contract explicit.
19. **Why lock the row during rename or deletion?** The mutation and state check remain coherent with other writers, including concurrent terminal deletion.
20. **What makes pagination deterministic?** Creation time orders the history and the UUID breaks ties. Reading one extra row supplies `has_more` without a count query.
21. **What if the worker dies during inference?** Its committed running row remains. A duplicate cannot take over. A later sweep marks it failed after the abandonment threshold.
22. **What if a worker completes after recovery has marked the job failed?** The terminal write matches only running rows. It updates zero rows and the worker logs the missed transition.
23. **What prevents two sweeps flooding the queue?** Row reservations use `SKIP LOCKED` and a persisted cooldown timestamp. Publication happens after the reservation commits.
24. **Why reset the pool in a child process?** Forking can copy socket descriptors. Disposing the inherited pool with `close=False` makes the child establish its own connections.
25. **How do the two health endpoints differ operationally?** Liveness can succeed during a database outage. Readiness requires both app-table queries and a Redis ping.
26. **Why have a restricted SQL login when the tool validates SQL?** PostgreSQL independently enforces app-data permissions. `create_agent_engine` rejects a login with app access or excessive ownership privileges.
27. **How can a frontend build a chart without parsing the answer?** It reads typed JSON rows and the ordered columns from `query_result`, checks `truncated`, and chooses suitable fields.
28. **What does the concurrency test establish?** Four overlapping requests compete for one remaining slot. One receives 202 and the rest receive 429 or 503 according to the saturated limit.
29. **What does a fake analyst leave untested?** It exercises persistence, task handling and result serialization while leaving provider availability, model quality and real inference latency for separate evaluation.

## Remaining limitations

### Temporary guest extension

Revision `a82c3f7e2190` follows `b734e09c1601`. Existing users have a NULL guest expiry and keep their email and hash. PostgreSQL requires both credentials for those users. A guest has a non-null indexed expiry, with both credential columns NULL. Normal login only selects a matching email. Registration always inserts a fresh registered identity. Downgrading refuses to restore non-null credentials while guest rows exist. Use the manual startup sequence above to apply the upgrade to the intended database after backup.

`POST /auth/guest` takes no credentials, charges the peer's session window and returns HTTP 201 with the usual bearer-token shape. Guest JWTs carry an explicit guest kind and short expiration. Each authenticated lookup verifies the signature, token expiry, database expiry and matching identity kind. Guest `GET /users/me` returns id, account_type, guest_expires_at and remaining. Registered responses retain their original fields. Switching accounts leaves guest results under the original UUID.

| Environment | Default | Meaning |
|---|---:|---|
| GUEST_ENABLED | false | Enable new guest sessions and live guest submissions. Existing unexpired sessions can still read their history. |
| GUEST_TOKEN_MINUTES | 30 | Session and token lifetime, 1 through 1440 minutes. |
| GUEST_DAILY_LIMIT | 3 | Identity submission cap, 1 through 3. |
| GUEST_SESSIONS_PER_IP | 5 | Sessions per peer in a 24-hour fixed window. |
| GUEST_SUBMISSIONS_PER_IP | 9 | Live submissions per peer in a 24-hour fixed window. |
| GUEST_GLOBAL_BUDGET | 30 | Total guest submissions across peers in a 24-hour fixed window. |
| GUEST_CLEANUP_BATCH | 25 | Maximum expired accounts per cleanup transaction, 1 through 500. |
| GUEST_CLEANUP_SECONDS | 600 | Beat interval for cleanup. |

The existing per-user submission rate check applies first. Inside the existing PostgreSQL admission lock, the service checks the outstanding limits, locks the guest identity, rechecks expiry and reserves the three daily quotas with one Redis Lua script. At most one guest job can be outstanding. The existing global queue cap still applies to every job. Each daily counter expires 86,400 seconds after its first use. A cap returns 429 with Retry-After. Global job saturation returns 503. A Redis outage fails admission closed. A database failure after Redis reservation can consume an allowance without creating a job. The conservative charge bounds spend across the two services. Keep the supplied Redis persistence and no-eviction settings. Lost Redis state can reset limits.

The Beat task `guests.cleanup` shares the admission lock. It selects a bounded batch of expired guest UUIDs with no queued or running jobs, deletes their terminal analyses and then their user rows in one transaction. Registered users cannot satisfy the expiry predicate. Every guest can submit at most three analyses during its maximum one-day lifetime, bounding records per selected identity. Recovery must settle abandoned jobs before cleanup can remove their owners. Run the updated worker and Beat image even if guest creation is later disabled.

One peer may represent a school or office behind NAT. Switching networks can bypass an IP limit and a fresh session gets a fresh identity allowance. The shared inference budget bounds exposure across both. Configure Uvicorn to trust forwarding headers only from the actual reverse proxy. The browser receives no API keys, password hashes or configurable owner IDs.

Access tokens expire without refresh or individual token revocation. Duplicate registration discloses that an email exists. IP-based auth limits can group users behind a NAT. When deploying behind a proxy, configure Uvicorn's trusted proxy addresses to match the actual network boundary. Use HTTPS for traffic outside loopback.

The admission lock serializes submissions. Offset pagination can shift during concurrent inserts. An HTTP retry after losing a successful submission response can create another job. A unique client submission key would be needed for idempotent request retries. Rate windows reset at expiry, allowing closely spaced bursts around that boundary.

Readiness measures database and Redis connectivity. It does not establish that Beat is scheduling, workers are consuming, Groq is available or model downloads have finished. Recovery and execution share a queue. Long backlogs can delay maintenance. There is no job cancellation or automatic replay of interrupted inference. The integration suite exercises a real solo worker. The separate Linux smoke check covers forced prefork termination and child replacement. Live provider quality, sustained production load and an extended Beat scheduling run remain outside these checks.
