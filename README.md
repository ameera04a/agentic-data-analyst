# Agentic Data Analyst

**Ask business questions in natural language. Get grounded answers, executable SQL, tables and interactive charts.**

[Live application](https://agentic-data-analyst.centralindia.cloudapp.azure.com/) · [Architecture](#system-architecture) · [Evaluation](#evaluation) · [Local setup](#local-development) · [Operations](deploy/OPERATIONS.md)

[![CI](https://github.com/ameera04a/agentic-data-analyst/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/ameera04a/agentic-data-analyst/actions/workflows/ci.yml)

An end-to-end analytics platform built on the Brazilian Olist e-commerce dataset. Rather than asking an LLM to invent an answer, the system retrieves database schema context, generates and validates SQL, executes it with restricted privileges, and synthesizes an answer from actual query results.

![Completed analysis workspace](docs/screenshots/desktop-completed.png)

## Highlights

| AI engineering | Software and production engineering |
|---|---|
| LangGraph orchestration and bounded SQL correction | FastAPI, React and TypeScript |
| Dense and lexical schema retrieval, RRF and cross-encoder reranking | Durable asynchronous jobs with PostgreSQL, Redis and Celery |
| SQL AST validation and grounded answer synthesis | JWT authentication, guest quotas and ownership isolation |
| Retrieval and SQL evaluation harnesses | Docker, Azure, HTTPS, CI, scripted delivery and monitoring |

## Try the application

Open the [live workspace](https://agentic-data-analyst.centralindia.cloudapp.azure.com/). Explore the public dataset and precomputed demo reports, or use guest access when enabled to submit a live question. Registered users can retain their analysis history.

Example: **Which five customer states have the highest total payment value?**

![Dataset explorer](docs/screenshots/desktop-dataset.png)

## Diagram guide

**Blue** = user interface · **Teal** = API and security · **Orange** = asynchronous jobs · **Purple** = AI and retrieval · **Sky blue** = data · **Slate** = operations · **Amber** = decisions · **Green** = success · **Red** = failure or recovery. The lifecycle diagram uses numbered phases to show the order of events.

## System architecture

The Azure VM hosts Nginx and five Compose services. React is served as static assets; the browser executes the application. The LLM provider is external. The database areas shown below are logical boundaries within one PostgreSQL instance.

```mermaid
flowchart TB
    B[Browser: React + TypeScript]
    G[GitHub Actions CI]
    U[External uptime monitor]
    L[Groq inference API]
    subgraph VM[Azure Ubuntu VM]
      N[Nginx: HTTPS and rate limits]
      F[Static frontend build]
      subgraph D[Docker Compose]
        A[FastAPI: auth and job API]
        R[(Redis: broker and quotas)]
        W[Celery worker: AnalystService]
        T[Celery Beat]
        H[LangGraph and analytical tools]
        subgraph P[PostgreSQL + pgvector]
          AP[(App users and analyses)]
          S[(Schema registry)]
          O[(Olist business tables)]
        end
      end
      C[Cron: monitoring and backups]
      CD[Operator-triggered deployment script]
      BK[Private backup and release artifacts]
    end
    B <-->|HTTPS| N
    N --> F
    N <-->|API proxy| A
    A <--> AP
    A <--> R
    T --> R
    R --> W
    W <--> AP
    W --> H
    H --> S
    H -->|Restricted read-only SQL| O
    H <--> L
    U --> N
    G -->|Exact commit CI status| CD
    CD --> A
    CD --> W
    CD --> T
    CD --> F
    CD --> BK
    C --> BK
    C --> A
    C --> W
    classDef ui fill:#DBEAFE,stroke:#1D4ED8,color:#172554,stroke-width:2px;
    class B,F ui;
    classDef api fill:#CCFBF1,stroke:#0F766E,color:#134E4A,stroke-width:2px;
    class N,A api;
    classDef queue fill:#FFEDD5,stroke:#C2410C,color:#7C2D12,stroke-width:2px;
    class R,W,T queue;
    classDef ai fill:#EDE9FE,stroke:#7C3AED,color:#3B0764,stroke-width:2px;
    class H,L ai;
    classDef data fill:#E0F2FE,stroke:#0369A1,color:#0C4A6E,stroke-width:2px;
    class AP,S,O data;
    classDef ops fill:#E2E8F0,stroke:#475569,color:#1E293B,stroke-width:2px;
    class G,U,C,CD,BK ops;
```

## End-to-end analysis lifecycle

The submission is durable before task publication. The browser receives an analysis UUID and polls rather than keeping a long inference request open.

```mermaid
sequenceDiagram
    actor User
    participant UI as React browser
    participant N as Nginx
    participant API as FastAPI
    participant DB as PostgreSQL
    participant R as Redis
    participant W as Celery worker
    participant AI as LangGraph
    rect rgb(219, 234, 254)
    Note over User,API: 1. Submit and authorize
    User->>UI: Submit business question
    UI->>N: POST /api/analyses + bearer token
    N->>API: Proxy request
    API->>DB: Resolve identity and ownership
    API->>R: Check rate limits and guest quotas
    end
    rect rgb(255, 237, 213)
    Note over API,W: 2. Persist and queue
    API->>DB: Lock admission, check capacity, commit queued job
    API->>R: Attempt to publish analysis UUID
    API-->>N: 202 + analysis ID
    N-->>UI: Queued response
    R->>W: Deliver task
    W->>DB: Conditionally claim queued job as running
    end
    rect rgb(237, 233, 254)
    Note over UI,AI: 3. Analyze and poll
    W->>AI: Analyze question
    loop While analysis is active
      UI->>N: GET /api/analyses/{id}
      N->>API: Forward poll
      API->>DB: Read owned analysis
      API-->>N: Current status
      N-->>UI: Queued or running
    end
    AI-->>W: SQL, result, answer or error
    end
    rect rgb(220, 252, 231)
    Note over UI,DB: 4. Save and display results
    W->>DB: Persist completed or failed state
    UI->>N: Poll analysis detail
    N->>API: Forward poll
    API->>DB: Read owned result
    API-->>N: Terminal result
    N-->>UI: Answer, SQL and tabular data
    UI-->>User: Render report and suitable chart
    end
```

The selected active analysis polls every 1.5 seconds; active history refreshes every three seconds. Conditional state transitions prevent duplicate task deliveries from claiming the same job twice. Beat schedules recovery of abandoned or unpublished jobs and guest cleanup.

## Agentic AI workflow

The production path is a controlled four-node LangGraph state machine. Schema discovery invokes tools directly; it is not an unrestricted autonomous tool loop.

```mermaid
flowchart TD
    Q([Natural-language question]) --> D[1. Discover schema]
    D --> S[Search and rerank schema documents]
    S --> T[Fetch verified table details and deduplicate]
    T --> G[2. Generate SQL: question + schema + previous error]
    G --> E[3. Execute SQL]
    E --> V{SQL AST validation passes?}
    V -->|Yes| X[Restricted PostgreSQL read-only execution]
    V -->|No| F[Record error and increment retry counter]
    X -->|Error| F
    F --> C{Retry counter below 2?}
    C -->|Yes| G
    C -->|No| A[4. Answer: failure message]
    X -->|Success| B[4. Answer: LLM synthesis from rows]
    A --> Z([Return analysis result])
    B --> Z
    classDef ui fill:#DBEAFE,stroke:#1D4ED8,color:#172554,stroke-width:2px;
    class Q,Z ui;
    classDef ai fill:#EDE9FE,stroke:#7C3AED,color:#3B0764,stroke-width:2px;
    class D,S,T,G,B ai;
    classDef api fill:#CCFBF1,stroke:#0F766E,color:#134E4A,stroke-width:2px;
    class E api;
    classDef decision fill:#FEF3C7,stroke:#B45309,color:#78350F,stroke-width:2px;
    class V,C decision;
    classDef data fill:#E0F2FE,stroke:#0369A1,color:#0C4A6E,stroke-width:2px;
    class X data;
    classDef err fill:#FEE2E2,stroke:#B91C1C,color:#7F1D1D,stroke-width:2px;
    class F,A err;
```

The graph permits at most two failed SQL attempts (initial attempt plus one correction). SQL generation and answer synthesis use the configured Groq model, defaulting to `openai/gpt-oss-120b`. SQL execution is limited to 100 returned rows with a five-second statement timeout; truncated results are identified.

## Hybrid schema retrieval

Retrieval operates on database schema documents, not arbitrary user documents or raw business rows.

```mermaid
flowchart TD
    Q[Question] --> E[BGE embedding: 384 dimensions]
    Q --> K[Lexical query]
    E --> D[pgvector dense similarity]
    K --> L[PostgreSQL full-text ranking]
    D --> R[Reciprocal Rank Fusion: k=60]
    L --> R
    R --> C[MiniLM cross-encoder reranking]
    C --> T[Up to five schema candidates]
    T --> V[Verified table metadata]
    V --> P[SQL generation context]
    classDef ui fill:#DBEAFE,stroke:#1D4ED8,color:#172554,stroke-width:2px;
    class Q ui;
    classDef ai fill:#EDE9FE,stroke:#7C3AED,color:#3B0764,stroke-width:2px;
    class E,K,C,R ai;
    classDef data fill:#E0F2FE,stroke:#0369A1,color:#0C4A6E,stroke-width:2px;
    class D,L,T,V data;
    classDef ok fill:#DCFCE7,stroke:#15803D,color:#14532D,stroke-width:2px;
    class P ok;
```

- Embeddings: `BAAI/bge-small-en-v1.5`, normalized, ONNX CPU execution.
- Lexical retrieval: PostgreSQL `websearch_to_tsquery` and `ts_rank_cd`.
- Fusion: reciprocal rank scores across dense and lexical results.
- Reranking: `cross-encoder/ms-marco-MiniLM-L-6-v2`.
- Schema synchronization maintains searchable descriptions and embeddings; table details are fetched before generation.

## Evaluation

The committed [SQL evaluation report](reports/sql_evaluation.json) records one curated 10-question benchmark run.

| Metric | Result |
|---|---:|
| Correct SQL results | 10/10 (100%) |
| Execution success | 10/10 (100%) |
| Retry rate | 0% |
| Mean latency | 12.43 s |

Cases include counts, aggregation, rankings, joins and per-order averages. These results describe this benchmark only, not guaranteed accuracy or latency on arbitrary questions. The separate retrieval harness compares dense, lexical, hybrid and reranked search using Hit@1, Recall@3 and MRR; numerical retrieval results are not published here because no saved report was supplied.

```bash
uv run python scripts/evaluate_retrieval.py
uv run python scripts/run_sql_eval.py
```

Run evaluations against a configured development dataset and provider; live SQL evaluation consumes inference quota.

## Security and reliability

- Argon2 password hashing, signed JWTs, expiring guest sessions and owner-scoped analysis access.
- Redis rate limits, guest budgets and database-backed admission control.
- SQLGlot AST validation rejects multiple statements and forbidden write expressions; a restricted database login and read-only transactions provide additional enforcement.
- Durable queued/running/completed/failed state, conditional claims, recovery sweeps and bounded execution.
- Non-root Docker runtime, HTTPS, loopback API binding and private production database/broker networking.

## Delivery and operations

```mermaid
flowchart TD
    P[Push to GitHub] --> CI[Backend, frontend and connected tests]
    CI --> A{Exact commit passed?}
    A -->|No| STOP[Stop release]
    A -->|Yes| M[Operator triggers deploy script]
    M --> B[Backup and preserve running image]
    B --> I[Build image and smoke-test API import]
    I --> F[Build frontend]
    F --> D[Forward migrations and app cutover]
    D --> H{Readiness checks pass?}
    H -->|Yes| S[Record deployed commit]
    H -->|No| R[Inspect and approve compatible rollback]
    classDef ui fill:#DBEAFE,stroke:#1D4ED8,color:#172554,stroke-width:2px;
    class P,M ui;
    classDef ops fill:#E2E8F0,stroke:#475569,color:#1E293B,stroke-width:2px;
    class CI,B,I,F,D ops;
    classDef decision fill:#FEF3C7,stroke:#B45309,color:#78350F,stroke-width:2px;
    class A,H decision;
    classDef err fill:#FEE2E2,stroke:#B91C1C,color:#7F1D1D,stroke-width:2px;
    class STOP,R err;
    classDef ok fill:#DCFCE7,stroke:#15803D,color:#14532D,stroke-width:2px;
    class S ok;
```

GitHub Actions runs backend regression and integration tests, migration checks, ShellCheck, frontend lint/type checks, unit tests, production builds and Playwright desktop/mobile smoke tests. Connected browser tests use isolated services and fake inference. Production delivery is manually triggered, not automatic deployment on every push.

The Azure deployment uses a 2-vCPU, approximately 4-GiB VM. CPU-only dependencies and BuildKit caching reduce build overhead. Scheduled health checks inspect HTTP readiness, worker response, containers, RAM, swap and disk. PostgreSQL backups use custom-format archives, validation and logged SHA-256 checksums. External uptime alerts complement local checks.

### Engineering lessons from production

| Failure | Resolution |
|---|---|
| Celery health check falsely failed with `pipefail` and early `grep -q` exit | Capture full command output before matching the response. |
| New image was built but existing containers were not recreated | Force recreation of application services and preserve the actual running image for recovery. |
| PostgreSQL 16 host utility could not read a PostgreSQL 17 dump | Validate archives using the matching utility inside the database container. |
| Restrictive deployment umask made changed Python files unreadable by the non-root runtime | Restore the previous application, scope checkout permissions, normalize source permissions in the image and add a pre-cutover import check. |

Application rollback has been exercised in production without restoring or downgrading the database. See the [operations walkthrough](deploy/OPERATIONS.md) for deployment, recovery and backup procedures.

## Local development

Requirements: Python 3.12+, uv, Docker Compose, Node.js/npm, Olist CSVs and Groq credentials for live inference.

For a frontend-only preview, from the repository root:

```bash
cd frontend
npm ci
npm run dev -- --host 127.0.0.1
```

For the complete application, follow the [backend setup](docs/backend_walkthrough.md) and [frontend setup](docs/frontend_walkthrough.md). Configure `.env` from `.env.example`, the restricted analytical login, and worker connection overrides before starting services. Load and validate the Olist data and synchronize the schema index as described in the walkthroughs. Never commit credentials or raw backups.

### Tests

```bash
docker compose -f docker-compose.test.yml up -d --wait
uv run python scripts/test_backend.py
docker compose -f docker-compose.test.yml down -v
```

The last command removes **only the disposable test stack**. Never substitute the production Compose file.

```bash
cd frontend
npm ci
npm run lint
npm run typecheck
npm test
npm run build
npx playwright install chromium
npm run smoke
```

## Documentation

| Guide | Contents |
|---|---|
| [Backend walkthrough](docs/backend_walkthrough.md) | API contracts, data boundaries, authentication, job lifecycle and setup |
| [Frontend walkthrough](docs/frontend_walkthrough.md) | Workspace, demo reports, guest access, polling and browser tests |
| [Operations](deploy/OPERATIONS.md) | Azure delivery, monitoring, backup and recovery |
| [SQL evaluation](reports/sql_evaluation.json) | Per-case SQL, correctness and latency |

## Scope and limitations

Version 1 targets the fixed Olist dataset, not arbitrary database uploads. LLM responses can be incorrect; generated SQL and results remain visible for inspection. Guest access and inference are quota-limited. Browser tokens are held in memory, so refresh requires a new session. Deployment can briefly interrupt availability; migrations require compatibility review. Backups remain on the VM; off-server disaster recovery and full isolated restoration are not claimed as verified here. The public demo depends on available cloud and inference credits.

Potential future work: broader evaluation coverage, configurable datasets, off-server recovery and more granular observability.

[License](LICENSE)
