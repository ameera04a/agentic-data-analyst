import { useState } from "react";
import { Link } from "react-router-dom";
import { ArrowRight, BookOpen, Database, Download } from "lucide-react";
import { Header } from "./Public";
import snapshot from "./explorer.json";
import { Chart } from "./Chart";
import { csv, infer, type Kind } from "./visualize";
import { readResult, type Result } from "./types";

const source = "https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce";
const datasetName = "Brazilian E-Commerce Public Dataset by Olist";
const charts = snapshot.charts.map((chart) => {
  const result = readResult(chart.result);
  if (!result) throw new Error("Invalid dataset snapshot: " + chart.title);
  return { ...chart, result };
});
const groups = [...new Set(charts.map((c) => c.group))];

function Metrics() {
  return (
    <dl className="dataset-metrics">
      {Object.entries(snapshot.metrics).map(([name, value]) => (
        <div key={name}>
          <dt>{name}</dt>
          <dd>{value.toLocaleString("en-US")}</dd>
        </div>
      ))}
    </dl>
  );
}

function DatasetSummary() {
  return (
    <>
      <p>
        <a href={source}>{datasetName}</a> · Kaggle / Olist · 2016–2018
      </p>
      <Metrics />
      <small>
        Customers are distinct shoppers. Payment records include split payments
        on a single order.
      </small>
    </>
  );
}

function Aggregate({
  chart,
}: {
  chart: { title: string; note: string; result: Result };
}) {
  const [year, setYear] = useState("All years");
  const [selection, setSelection] = useState<Kind>();
  const years = chart.result.columns.includes("month")
    ? [
        ...new Set(
          chart.result.rows.map((row) => String(row.month).slice(0, 4)),
        ),
      ]
    : [];
  const result =
    year === "All years"
      ? chart.result
      : {
          ...chart.result,
          rows: chart.result.rows.filter((row) =>
            String(row.month).startsWith(year),
          ),
        };
  const kinds = infer(result).kinds;
  const kind = selection && kinds.includes(selection) ? selection : kinds[0];
  return (
    <>
      <h3>{chart.title}</h3>
      <p>{chart.note}</p>
      <div className="chart-controls">
        {years.length > 0 && (
          <label>
            Purchase year
            <select value={year} onChange={(e) => setYear(e.target.value)}>
              {["All years", ...years].map((y) => (
                <option key={y}>{y}</option>
              ))}
            </select>
          </label>
        )}
        <label>
          Visualization
          <select
            value={kind}
            onChange={(e) => setSelection(e.target.value as Kind)}
          >
            {kinds.map((k) => (
              <option key={k}>{k}</option>
            ))}
          </select>
        </label>
        <a
          className="csv-link"
          href={
            "data:text/csv;charset=utf-8," + encodeURIComponent(csv(result))
          }
          download={chart.title + ".csv"}
        >
          <Download size={15} /> Export CSV
        </a>
      </div>
      {result.rows.length ? (
        <Chart result={result} kind={kind} title={chart.title} />
      ) : (
        <p role="status">No matching records.</p>
      )}
    </>
  );
}

export function DatasetExplorer() {
  const [group, setGroup] = useState(groups[0]);
  const [title, setTitle] = useState(charts[0].title);
  const available = charts.filter((c) => c.group === group);
  const chart = available.find((c) => c.title === title) ?? available[0];
  return (
    <>
      <Header />
      <main className="wrap dataset-page">
        <div className="over">
          <Database size={16} /> Historical dataset
        </div>
        <h1>Dataset Explorer</h1>
        <p>
          Explore precomputed summaries of Brazilian marketplace activity across
          orders, customers, payments and delivery.
        </p>
        <DatasetSummary />
        <section className="card analytics-panel">
          <h2>Explore the data</h2>
          <div className="topic-tabs" aria-label="Dataset topics">
            {groups.map((g) => (
              <button
                key={g}
                aria-pressed={group === g}
                onClick={() => {
                  setGroup(g);
                  setTitle("");
                }}
              >
                {g}
              </button>
            ))}
          </div>
          <label>
            Analysis
            <select
              value={chart.title}
              onChange={(e) => setTitle(e.target.value)}
            >
              {available.map((c) => (
                <option key={c.title}>{c.title}</option>
              ))}
            </select>
          </label>
          <Aggregate key={chart.title} chart={chart} />
        </section>
        <section className="card">
          <h2>Business table schema</h2>
          <p>
            Five tables are available for SQL analysis. Seller locations and
            review scores come from supplemental Olist files used for these
            historical summaries.
          </p>
          {snapshot.tables.map((t) => (
            <details key={t.name}>
              <summary>
                {t.name} <small>· {t.rows.toLocaleString("en-US")} rows</small>
              </summary>
              <p>{t.description}</p>
              <ul>
                {snapshot.tables.flatMap((other) =>
                  other.relationships
                    .filter(
                      (r) => other === t || r.includes("→ " + t.name + "."),
                    )
                    .map((r) => (
                      <li key={other.name + r}>
                        <code>
                          {other.name}.{r}
                        </code>
                      </li>
                    )),
                )}
              </ul>
              <div
                className="table-scroll"
                tabIndex={0}
                aria-label={t.name + " columns"}
              >
                <table>
                  <thead>
                    <tr>
                      <th>Column</th>
                      <th>SQL type</th>
                    </tr>
                  </thead>
                  <tbody>
                    {t.columns.map((c) => (
                      <tr key={c.name}>
                        <td>{c.name}</td>
                        <td>{c.type}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </details>
          ))}
        </section>
      </main>
    </>
  );
}

const stages = [
  "Natural-language question",
  "Schema retrieval",
  "AI-generated SQL",
  "SQL validation",
  "Read-only SQL execution",
  "Result evaluation and processing",
  "Natural-language answer",
  "Interactive visualizations",
];
const stack = [
  ["Frontend", "React, TypeScript, Vite, TanStack Query and Recharts"],
  ["Backend", "FastAPI, Pydantic and SQLAlchemy"],
  [
    "Database and retrieval",
    "PostgreSQL, pgvector, full-text search and reranking",
  ],
  ["AI and orchestration", "Groq and LangGraph"],
  ["Background processing", "Celery and Redis"],
  [
    "Infrastructure and testing",
    "Docker Compose, Alembic, pytest, Vitest and Playwright",
  ],
];
const architectureNodes = [
  ["ui", "Presentation", "React + TypeScript", "Vite frontend with public precomputed reports, Dataset Explorer snapshots, guest and registered workspaces, charts and result tables."],
  ["api", "API & security", "FastAPI · JWT · controls", "HTTP API authenticates users and guests, scopes analysis ownership, and applies rate limits and job admission checks."],
  ["workers", "Background processing", "Redis · Celery · Beat", "Redis carries asynchronous task messages; Celery workers execute jobs and Beat schedules recovery and cleanup tasks."],
  ["ai", "AI engineering", "LangGraph analysis flow", "Live questions use schema retrieval, embeddings and hybrid retrieval, reranking, SQL generation and validation, read-only execution, then Groq answer generation."],
  ["data", "Data", "PostgreSQL · pgvector", "Stores Olist business records, retrieval data, users and analysis records. Public demo and explorer use static verified snapshots without live AI."],
];
const architectureLinks = [["ui", "api"], ["api", "workers"], ["workers", "ai"], ["ai", "data"], ["api", "data"]];
function ArchitectureDiagram() {
  const [selected, setSelected] = useState("ui");
  const connected = new Set([selected, ...architectureLinks.flatMap(([from, to]) => from === selected ? [to] : to === selected ? [from] : [])]);
  return <div className="architecture">
    <p className="architecture-summary">The browser calls FastAPI over synchronous HTTP. Live analyses enter Redis as asynchronous tasks for Celery workers, which retrieve schema context and query PostgreSQL. Public exploration reads precomputed data.</p>
    <div className="arch-legend" aria-label="Connection types"><span><i className="http" /> HTTP</span><span><i className="async" /> Async task</span><span><i className="database" /> Database</span></div>
    <div className="arch-layers" role="group" aria-label="Interactive system architecture">
      {architectureNodes.map(([id, layer, title, detail], index) => <div className="arch-row" key={id}>
        <span className="arch-layer">{layer}</span>
        <button type="button" className={`arch-node ${connected.has(id) ? "connected" : ""} ${selected === id ? "active" : ""}`} aria-pressed={selected === id} onFocus={() => setSelected(id)} onMouseEnter={() => setSelected(id)} onClick={() => setSelected(id)}><strong>{title}</strong><span>{detail}</span></button>
        {index < architectureNodes.length - 1 && <div className={`arch-connector ${index === 0 ? "http" : index === 1 ? "async" : "database"}`} aria-hidden="true">{index === 0 ? "HTTP request" : index === 1 ? "Task message" : index === 2 ? "Worker execution" : "SQL / data"}<i /></div>}
      </div>)}
    </div>
  </div>;
}
export function About() {
  return (
    <>
      <Header />
      <main className="wrap dataset-page">
        <div className="over">
          <BookOpen size={16} /> About the application
        </div>
        <h1>Agentic Data Analyst</h1>
        <p>
          Ask business questions in natural language and explore the generated
          SQL, analytical answers, interactive visualizations, structured tables
          and AI-generated business insights.
        </p>
        <section className="card">
          <h2>System architecture</h2>
          <ArchitectureDiagram />
        </section>
        <section className="card">
          <h2>How the application works</h2>
          <ol className="workflow">
            {stages.map((s, i) => (
              <li key={s}>
                {s}
                {i < stages.length - 1 && (
                  <ArrowRight aria-hidden="true" size={15} />
                )}
              </li>
            ))}
          </ol>
        </section>
        <section className="card">
          <h2>Technology stack</h2>
          <dl className="tech-list">
            {stack.map(([k, v]) => (
              <div key={k}>
                <dt>{k}</dt>
                <dd>{v}</dd>
              </div>
            ))}
          </dl>
        </section>
        <section className="card">
          <h2>Security and architecture</h2>
          <p>
            Registered users authenticate with a password and a bearer token.
            Temporary guests have a separate session and submission limit.
            Ownership checks scope analysis history to the current account.
          </p>
          <p>
            Validated queries run with a restricted database reader. Celery
            workers process analyses in the background, rate limits bound
            requests, and recovery jobs reconcile stalled work.
          </p>
        </section>
        <section className="card">
          <h2>Project limitations</h2>
          <p>
            The analytical workspace uses the fixed 2016–2018 Olist dataset.
            Marketplace activity after this period falls outside its coverage.
            Guest sessions expire and have limited live submissions.
          </p>
        </section>
        <section className="card">
          <h2>Project links</h2>
          <p>Explore verified source details, historical coverage and static analyses in the <Link to="/dataset">Dataset Explorer</Link>.</p>
          <a href="https://github.com/ameera04a/agentic-data-analyst">
            GitHub repository
          </a>{" "}
          · <a href={source}>Original dataset on Kaggle</a>
        </section>
      </main>
    </>
  );
}
