# Exploring the Olist analysis workspace

## Start locally

The public landing page and five demo reports run with Node 24 and the committed npm lockfile. From the repository root, in PowerShell:

```powershell
cd frontend
npm ci
if (!(Test-Path .env)) { Copy-Item .env.example .env }
npm run dev -- --host 127.0.0.1
```

Copy the example only on first setup. Visit `http://127.0.0.1:5173`. The only browser setting is `VITE_API_BASE_URL=http://127.0.0.1:8000`. Vite embeds it during the build. Set the backend's `CORS_ORIGINS` to a JSON array containing the exact browser origin. Keep provider credentials, database URLs and JWT secrets in the backend environment.

For live accounts, configure the application and restricted reader DSNs, model provider, signing key and Docker worker overrides described in the [backend walkthrough](backend_walkthrough.md). The existing Olist database needs its schema registry and embeddings for live inference. To enable guest admission locally, set `GUEST_ENABLED=true` in the API environment. From the repository root, after checking the target database and backing it up, the manual startup sequence is:

```powershell
uv sync --locked
docker compose up -d --wait db redis
uv run alembic current
uv run alembic upgrade head
docker compose build worker
docker compose up -d worker beat
uv run uvicorn agentic_data_analyst.api:app --host 127.0.0.1 --port 8000 --no-access-log
```

Run Vite in a second terminal. The public demo also works while FastAPI, Redis or the worker is offline.

## Code and responsibility

### Change inventory

Each filename in the table is relative to the directory on its left.

| Created in | Files |
|---|---|
| `frontend/` | `.env.example`, `.gitignore`, `index.html`, `package.json`, `package-lock.json`, `tsconfig.json`, `vite.config.ts`, `eslint.config.js`, `playwright.config.ts` |
| `frontend/src/` | `main.tsx`, `Public.tsx`, `Workspace.tsx`, `Report.tsx`, `Chart.tsx`, `api.ts`, `session.tsx`, `types.ts`, `visualize.ts`, `data.ts`, `demo.json`, `style.css`, `app.test.tsx`, `visualize.test.ts` |
| `frontend/src/components/ui/` | `button.tsx`, `skeleton.tsx` |
| `frontend/e2e/` | `workspace.spec.ts`, `connected.spec.ts` |
| `alembic/versions/` | `a82c3f7e2190_guest_sessions.py` |
| `scripts/` | `build_frontend_demo.py` |
| `tests/` | `browser_backend.py` |
| `docs/` | `frontend_walkthrough.md` and the desktop/mobile PNGs linked under Interface captures |

| Modified in | Files |
|---|---|
| Root | `.env.example`, `README.md` |
| `src/agentic_data_analyst/` | `analysis_router.py`, `api.py`, `auth.py`, `celery_app.py`, `config.py`, `job_service.py`, `models.py`, `rate_limit.py`, `recovery_tasks.py` |
| `tests/` | `test_backend_integration.py` |
| `docs/` | `backend_walkthrough.md` |

### Frontend modules

| Location under frontend | Role |
|---|---|
| `src/main.tsx` | Mounts React, local fonts, providers and browser routes. |
| `src/Public.tsx` | Landing page, dataset preview, guest entry, auth forms and demo library. |
| `src/session.tsx`, `src/api.ts` | In-memory login, token expiry, owner-change cache clearing, JSON requests and HTTP errors. |
| `src/Workspace.tsx` | Composer, suggestions, owned history, pagination, mutations and status polling. |
| `src/data.ts`, `src/demo.json` | Typed public access to offline Olist aggregates. |
| `src/types.ts`, `src/visualize.ts` | API shapes, chart inference, numeric transformations and CSV serialization. |
| `src/Chart.tsx`, `src/Report.tsx` | Responsive Recharts views, accessible data table, Markdown, SQL and exports. |
| `src/components/ui/button.tsx`, `src/style.css` | Local button variants, the adapted shadcn/ui loading skeleton and shared design system. [Component source](https://ui.shadcn.com/r/styles/new-york-v4/skeleton.json) |
| `src/*.test.*`, `e2e/workspace.spec.ts` | Pure data tests, rendered component tests and browser flows. |
| `vite.config.ts`, `tsconfig.json`, `eslint.config.js`, `playwright.config.ts` | Build, strict typing, lint and browser configuration. |

```mermaid
flowchart LR
    Home --> Demo
    Demo --> Snapshots[Local JSON]
    Snapshots --> Report
    Home --> Guest
    Home --> Login
    Guest --> Session
    Login --> Session
    Session --> Workspace
    Workspace --> API[Authenticated FastAPI routes]
    API --> Worker[Existing worker pipeline]
    API --> Detail[Owned analysis detail]
    Detail --> Report
    Report --> Chart
    Report --> Table
```

### Components, values and hooks

JavaScript objects hold named fields. A returned payment record might contain a state string and a decimal encoded as text. An array keeps records in their returned order. `map` converts each record into a row of table cells. `filter` picks months for the landing-page period selector. `reduce` adds the payment-method counts to give the number of payment records. Orders and payment records have different units.

TypeScript describes these values before execution. `Cell` is a union that includes null. `Detail` extends the summary with the answer and SQL. Checking for `account_type` narrows the profile to the guest shape and makes the remaining allowance available. Type annotations alone cannot validate an arbitrary server response.

A React component returns the interface for its current inputs. The report passes its result and selected chart kind as props to the chart. The chart selector uses local state, so switching the view leaves the original rows available to the export button. The composer also uses state. Clicking a suggested question changes the textarea value and leaves the submission decision with the visitor.

Hooks connect rendering to time and services. `useEffect` installs the session-expiry timer and removes it when the session changes. `useRef` identifies the current session when an old network request finishes. `useContext` gives request callers access to the current session. TanStack Query owns remote data while React Router owns the selected analysis ID.

### Routing and authentication

`/` previews the data. `/demo/:id` selects a snapshot. `/login` and `/register` use the existing credential contracts. Registration receives a user projection and then calls login to obtain the bearer token. `/workspace/:id?` renders the composer or the selected detail. A visitor opening a protected URL without a session goes to login. HTTP authorization and ownership checks run on the server for every protected operation.

Guest creation returns a signed token. Both kinds of account then call `GET /users/me`. The browser decodes expiration only to schedule a UI transition. FastAPI verifies the signature, expiry and database identity. A guest has no stored email or password. A new registered account receives its own UUID. Guest analyses stay behind when the visitor switches identities.

Tokens live in React memory. Refreshing the tab requires a new login or guest session. Registered history persists on the server. Losing a guest token removes the browser's route back to that guest history. Logout clears the query cache and session. The theme preference alone uses local storage. Logout does not revoke an otherwise valid token server-side.

### Remote state and polling

```mermaid
sequenceDiagram
    participant U as Visitor
    participant B as Browser
    participant A as API
    U->>B: Submit once
    B->>A: POST /analyses
    A-->>B: 202 and job UUID
    B->>B: Navigate to owned detail URL
    loop While queued or running
        B->>A: GET /analyses/UUID
        A-->>B: Durable status and timestamps
    end
    B->>B: Render answer or failed question
```

A query reads current data. A mutation changes server state. Creation disables automatic retry because a lost response can follow a successful insert. The server admission lock remains authoritative even if two browser events race. The selected detail polls every 1.5 seconds during active states. The visible history page checks every three seconds while it contains active rows. A terminal detail ends its polling. Other active rows can continue updating independently.

Owner UUID, page and detail ID distinguish cache entries. For example, renaming an analysis invalidates the owner's list and detail queries. Deleting requires confirmation, and an active job returns 409. Offset pagination can shift when other submissions arrive. A 401 ends the current session. Rate and queue errors include available retry timing. An unreachable API produces a connection message and the demo stays available. Guest allowance shown in the header is the identity allowance. A shared network or global budget can run out sooner.

### Demo provenance and chart choices

`scripts/build_frontend_demo.py` loads selected columns from five local CSVs into an in-memory SQLite database. It executes five fixed aggregate queries and writes only their summaries, rows and SQL. Regenerate using `uv run python scripts/build_frontend_demo.py` from the root with the source CSVs in `data/raw/`. The monthly report counts recorded purchases across all statuses, including partial months. Payment mix counts payment records, a different denominator from order count. The category ranking excludes unnamed categories and returns ten rows. The state report joins each payment to the ordering customer's state.

The display starts from ordered columns and original row objects. Numeric strings get a separate numeric representation for charts. Scalars become KPI values. Unique dates support lines and areas. Ordered categories support rankings. Two quantitative fields support a scatter plot. A single repeated measurement supports a histogram, which divides its range into equal-width bins and assigns the maximum to the last bin. Allowlisted categorical counts can form a donut, whose legend describes its denominator. Ambiguous dimensions, identifiers and repeated category labels fall back to the table. Names and values provide limited semantic evidence. The table is always available for inspection.

SQL and identifiers use JetBrains Mono, headings and KPI values use Manrope, and interface text uses Inter. Fontsource serves fonts locally. A white header and light slate sidebar frame the workspace. Terracotta identifies primary actions, selected topics and the active bar in the navy hero. In charts, order volume uses terracotta, payment values use slate blue, and customer, seller and product counts use teal, sage and ochre. A single-measure ranking highlights its highest returned value in terracotta, including ties. Donuts pair category colors with a labeled legend. White cards sit on #FAFAF7 with graphite text and #E5E7EB dividers. Dark mode uses slate surfaces, pale headings and lighter chart strokes. Keyboard focus, native form labels, responsive chart sizing and a mobile history control support smaller screens and keyboard use.

### Dataset Explorer and About

The header and both sidebars link to `/dataset` and `/about`. These routes load on demand inside the existing router and session provider. Every identity reads the same published aggregate artifact. Opening either page requires only frontend assets and consumes zero live submissions. There are no new API endpoints.

Run `uv run python scripts/build_explorer.py` from the repository root to regenerate `frontend/src/explorer.json`. The generator reads the local 2016–2018 release into an in-memory SQLite database, uses fixed SQL and exports summaries. Schema descriptions, column types and foreign keys come from the application's five allowlisted business models. Seller state and order review aggregates use supplemental source files. Raw identifiers, review text, credentials and account data have no place in the artifact.

Customers counts distinct shopper IDs across the release. Within a state or city a shopper counts once, so geographic counts can overlap. Payment charts count payments or sum BRL at payment grain. They join through an order and its customer when location is needed. Item sales sum the recorded item price before freight. Delivery means use records with the required timestamps. City and category rankings identify their top-ten scope. Order review scores belong to the order and cannot identify the reviewed product in a multi-item order.

The Explorer passes validated `Result` objects to the same chart renderer as demo and live reports. Topic and analysis controls select a fixed series. The year filter selects returned purchase months and the CSV export includes all rows matching the filter. Large horizontal rankings initially show the first ten returned categories with an option to show all. Tables and exports retain full returned precision.

Chart inference first checks completeness and measure types. Truncated results use a table and warning. Dates use chronological lines. Unique date/category pairs can pivot into two to four series with gaps. Ranking language or descending numeric values select horizontal bars in result order. Small exclusive payment or status counts support donuts when the question and SQL give no ranking or limit signal. Nulls, negative values, incompatible units, identifiers and duplicate dimensions constrain the alternatives. An SQL alias can obscure field semantics, so the original result table remains accessible.

About combines the same verified metrics with dataset provenance, the analysis workflow, implemented stack, ownership and recovery model, resource limits and project links. The figures describe the published release and require snapshot regeneration if the source changes.

### Output handling

React Markdown and remark-gfm render answer prose and semantic tables with raw HTML skipped. A display-only repair recognizes collapsed pipe tables with consistent headers, separators and row widths outside code. Matching answer tables defer to structured results. Additional narrative tables scroll inside focusable regions. The original response remains available in an expandable disclosure. Generated SQL has its own section. The CSV encoder quotes fields, doubles embedded quotes, preserves source column order and prefixes formula-like text. Null remains visible as NULL in the table and becomes an empty CSV field.

## Verification commands

### Interface captures

| Screen | Desktop | Mobile |
|---|---|---|
| Landing and dataset preview | [Desktop landing](screenshots/desktop-landing.png) | [Mobile landing](screenshots/mobile-landing.png) |
| Precomputed report | [Desktop demo](screenshots/desktop-demo.png) | [Mobile demo](screenshots/mobile-demo.png) |
| Guest composer | [Desktop composer](screenshots/desktop-guest.png) | [Mobile composer](screenshots/mobile-guest.png) |
| Registered login | [Desktop login](screenshots/desktop-login.png) | [Mobile login](screenshots/mobile-login.png) |
| Completed analysis | [Desktop result](screenshots/desktop-completed.png) | [Mobile result](screenshots/mobile-completed.png) |
| Dataset Explorer | [Desktop Explorer](screenshots/desktop-dataset.png) | [Mobile Explorer](screenshots/mobile-dataset.png) |
| About in dark mode | [Desktop About](screenshots/desktop-about.png) | [Mobile About](screenshots/mobile-about.png) |
| Ranked payments by state | [Desktop ranking](screenshots/desktop-ranking.png) | [Mobile ranking](screenshots/mobile-ranking.png) |

The account and completed-analysis captures use controlled HTTP fixtures. The landing and demo values come from the bundled Olist aggregates.

### Test and build commands

```powershell
# Repository root, dedicated tmpfs services and fake inference
docker compose -f docker-compose.test.yml up -d --wait
uv run python scripts/test_backend.py

cd frontend
npm ci
npm run lint
npm run typecheck
npm test
npm run build
npx playwright install chromium
npm run smoke
```

On Windows with Edge installed, set `$env:PLAYWRIGHT_CHANNEL='msedge'` before the smoke command to use Edge instead of downloading Chromium. Keep port 5173 free for the smoke runner. Browser specs intercept API responses to control status transitions and capture desktop and mobile screenshots in `docs/screenshots/`. Backend tests exercise the database and Redis contracts independently. A connected worker, real provider and populated analytical database require separate full-stack integration testing.

### Connected browser verification

For a connected smoke test, first run the dedicated backend test runner above so the test schema exists. From `frontend/`, use the following PowerShell commands. Playwright starts a loopback API on 8017, a Celery solo worker with a fake analyst, and Vite on 5173. The Python fixture pins the test PostgreSQL URL and uses database 12 of the disposable Redis instance. The browser obtains real tokens, submits through FastAPI, observes the decremented quota and attempts to reopen the result as a second guest.

```powershell
$env:ANALYST_CONNECTED_SMOKE='1'
npm run smoke
Remove-Item Env:ANALYST_CONNECTED_SMOKE
```

## Interview questions

1. **Why return a job ID?** The model can take longer than a normal HTTP request. The ID lets the browser fetch progress later.
2. **What does 202 mean?** PostgreSQL has accepted the job. Its answer can still be pending.
3. **Why place the selected ID in the URL?** Back and forward navigation can reopen the same report.
4. **What is a prop?** A parent supplies a value, such as the result rows passed into Chart.
5. **What is state?** A value that can change a render, such as the current chart selection.
6. **Why separate query data from UI state?** A title lives on the server. The open rename form belongs to the current browser view.
7. **What does an effect clean up?** The session effect clears its timer when the identity changes.
8. **Why use TypeScript unions?** A cell may contain text, a number, a boolean or null. Code must handle those cases.
9. **How does narrowing help?** Checking the guest field lets TypeScript allow access to the remaining-quota field.
10. **What does await do?** It suspends the async function until a promise settles while the interface can still respond.
11. **Why check response.ok?** Fetch can resolve normally even when the server returns 429.
12. **Why avoid retrying POST automatically?** A worker may already have received the first job before the response was lost.
13. **What stops polling?** The detail query observes a terminal status or an error, or the user leaves the view.
14. **How does a cache key work?** Each owner, page or detail gets a distinct lookup entry.
15. **What does invalidation do?** A successful rename marks cached data stale and active views fetch current titles.
16. **Why store tokens in memory?** The application avoids persistent browser credentials. Refreshing loses the session.
17. **Can a protected route enforce ownership?** FastAPI checks the bearer identity and filters database operations by owner. The route only manages the UI.
18. **Why keep guests in the users table?** Existing analysis ownership and worker submission already use the user UUID.
19. **How does a guest prevent another guest reading their report?** A different token resolves to a different UUID. The owned detail query returns 404.
20. **Why count IPs as well as guests?** A visitor can request new identities. Network-level limits apply across those identities.
21. **What is atomic quota reservation?** One Redis script checks all guest windows before incrementing the counters. Other clients cannot interleave operations.
22. **Why avoid deleting active jobs?** A worker or recovery task still needs their state to complete or fail them.
23. **Why convert PostgreSQL decimals for charts?** Recharts needs numeric coordinates. The table can retain the exact decimal string.
24. **Why avoid summing all numeric columns?** An order ID, postal code or average has no useful additive total.
25. **When does a donut make sense?** Exclusive payment-method counts describe a share of returned payments.
26. **Why show a truncation warning?** A chart of returned rows may cover only part of the SQL result.
27. **Why escape spreadsheet formulas?** A spreadsheet can interpret a text cell beginning with an equals sign as executable input.
28. **What does the demo prove?** It exercises the presentation and exploration paths with reproducible Olist aggregates.
29. **How do you test AI software deterministically?** Supply a fake analyst result, run the existing job lifecycle and assert persisted output and ownership.
30. **What remains for a live integration test?** Verify the configured provider, reader permissions, retrieval index, queue delivery and browser rendering together with an actual question.
31. **Which grain answers a payment-method question?** Each payment record contributes one method observation.
32. **Why avoid joining payments directly to line items?** Multiple payments and items on one order multiply the sum.
33. **Why can state-level distinct counts overlap?** One shopper can place orders in multiple states.
34. **When should a ranking use horizontal bars?** A common baseline supports magnitude comparisons while leaving space for names.
35. **What makes a donut misleading?** A partial ranking omits categories from the denominator.
36. **How should missing periods appear?** Disclose omitted months or show gaps. Filling them with zero requires evidence.
37. **How can multiple modes share a dashboard safely?** Publish one public aggregate contract and scope private history separately.
38. **Why keep source rows beside chart coordinates?** Decimal formatting and null handling for display can differ from the export.
39. **When should a chart switch reset?** Reset when the chosen type is incompatible with the new result.
40. **What makes a wide table usable on mobile?** Keep the page within the viewport and give the table a focusable horizontal scroll region.
41. **Why render the original answer separately?** Readers can inspect the stored source after a conservative display repair.
