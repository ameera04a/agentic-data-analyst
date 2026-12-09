import { useState } from "react";
import { Answer } from "./Answer";
import {
  Braces,
  Check,
  Copy,
  Database,
  Download,
  Sparkles,
} from "lucide-react";
import { Button } from "./components/ui/button";
import { Chart, Table } from "./Chart";
import { label, format, readResult, type Report as Data } from "./types";
import { infer, csv, type Kind } from "./visualize";
export function Report({
  report,
  demo = false,
}: {
  report: Data;
  demo?: boolean;
}) {
  const result = readResult(report.query_result);
  const view = result
    ? infer(result, { question: report.question, sql: report.generated_sql })
    : undefined;
  const kinds = view?.kinds ?? [];
  const measure = view?.ys[0];
  const peak =
    view &&
    measure &&
    view.ys.length === 1 &&
    view.x &&
    view.kinds.some((k) => k === "Line" || k === "Ranking")
      ? view.data
          .filter((r) => r[measure] !== null)
          .reduce<(typeof view.data)[number] | undefined>(
            (best, r) =>
              !best || Number(r[measure]) > Number(best[measure]) ? r : best,
            undefined,
          )
      : undefined;
  const [selected, select] = useState<Kind>(),
    [copy, setCopy] = useState("");
  const kind = selected && kinds.includes(selected) ? selected : kinds[0];
  function download() {
    if (!result) return;
    const url = URL.createObjectURL(
      new Blob(["\uFEFF", csv(result)], { type: "text/csv;charset=utf-8" }),
    );
    const a = document.createElement("a");
    a.href = url;
    a.download = "olist-" + report.id + ".csv";
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  return (
    <>
      <section className="answer card">
        <h2 className="answer-heading">
          <Sparkles size={18} />
          {demo ? "Snapshot findings" : "Analyst answer"}
        </h2>
        <Answer
          text={report.answer || "No narrative answer was returned."}
          result={result}
        />
      </section>
      {!result && <p>No tabular result is available for this analysis.</p>}
      {result && (
        <section className="card">
          <div className="section-head">
            <div>
              <div className="over">Query results</div>
              <h2>{report.title}</h2>
            </div>
            {kinds.length > 1 && (
              <select
                aria-label="Visualization"
                value={kind}
                onChange={(e) => select(e.target.value as Kind)}
              >
                {kinds.map((k) => (
                  <option key={k}>{k}</option>
                ))}
              </select>
            )}
          </div>
          {result.truncated && (
            <p role="status">
              Result truncated. Charts and exports cover returned rows only.
            </p>
          )}
          {peak && view && measure && (
            <div className="peak">
              <small>
                Highest {label(measure).toLowerCase()} among returned rows
              </small>
              <strong>{format(peak[measure])}</strong>
              <span>
                {label(view.x)} · {String(peak[view.x])}
              </span>
            </div>
          )}
          {result.rows.length ? (
            <Chart result={result} kind={kind} title={report.title} />
          ) : (
            <p>No rows matched this question.</p>
          )}
          <div className="section-head foot">
            <small>
              <Database size={14} /> Olist · {result.rows.length} returned{" "}
              {result.rows.length === 1 ? "row" : "rows"}
            </small>
            <Button variant="outline" onClick={download}>
              <Download size={15} /> Export CSV
            </Button>
          </div>
          {kind !== "Table" && (
            <details>
              <summary>View result table</summary>
              <Table result={result} />
            </details>
          )}
        </section>
      )}
      {report.generated_sql && (
        <details className="card">
          <summary>
            <Braces size={17} /> {demo ? "Snapshot SQL" : "Generated SQL"}
          </summary>
          <pre>{report.generated_sql}</pre>
          <Button
            variant="outline"
            onClick={async () => {
              try {
                await navigator.clipboard.writeText(report.generated_sql!);
                setCopy("Copied");
              } catch {
                setCopy("Select the SQL above to copy.");
              }
            }}
          >
            {copy === "Copied" ? <Check size={16} /> : <Copy size={16} />}{" "}
            {copy || "Copy SQL"}
          </Button>
        </details>
      )}
    </>
  );
}
