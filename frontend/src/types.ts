export type Cell = string | number | boolean | null;
export type Row = Record<string, Cell>;
export type Result = { columns: string[]; rows: Row[]; truncated?: boolean };
export function readResult(value: unknown): Result | null {
  if (
    !value ||
    typeof value !== "object" ||
    !("rows" in value) ||
    !Array.isArray(value.rows)
  )
    return null;
  const rows: Row[] = [];
  for (const row of value.rows) {
    if (
      !row ||
      typeof row !== "object" ||
      Array.isArray(row) ||
      Object.values(row).some(
        (cell) =>
          cell !== null &&
          !["string", "number", "boolean"].includes(typeof cell),
      )
    )
      return null;
    rows.push(row);
  }
  const columns =
    "columns" in value
      ? value.columns
      : [...new Set(rows.flatMap(Object.keys))];
  if (!Array.isArray(columns) || !columns.every((c) => typeof c === "string"))
    return null;
  return {
    columns,
    rows,
    truncated: "truncated" in value && value.truncated === true,
  };
}
export type Status = "queued" | "running" | "failed" | "completed";
export type Summary = {
  id: string;
  title: string;
  question: string;
  status: Status;
  created_at: string;
  completed_at: string | null;
};
export type Report = {
  id: string;
  title: string;
  question: string;
  answer: string | null;
  generated_sql: string | null;
  query_result: Result | null;
};
export type Detail = Summary &
  Report & { started_at: string | null; error: string | null };
export type Profile =
  | { id: string; email: string }
  | {
      id: string;
      account_type: "guest";
      remaining: number;
      guest_expires_at: string;
    };
export const active = (status?: Status) =>
  status === "queued" || status === "running";
export const label = (s: string) =>
  s.replaceAll("_", " ").replace(/^./, (c) => c.toUpperCase());
export const format = (value: Cell) =>
  typeof value === "number" ? value.toLocaleString() : String(value ?? "—");
