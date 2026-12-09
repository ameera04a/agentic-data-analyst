import type { Cell, Result, Row } from "./types";
export type Kind =
  | "KPI"
  | "Ranking"
  | "Bars"
  | "Line"
  | "Area"
  | "Donut"
  | "Scatter"
  | "Histogram"
  | "Table";
export type View = { kinds: Kind[]; x: string; ys: string[]; data: Row[] };
const identifier =
  /(^|_)(id|uuid|identifier|code|zip|postal|prefix|sku|year|month|quarter|sequential|type|status|state|category|rank)(_|$)/i;
export function numeric(value: Cell): number | null {
  if (
    typeof value === "string" &&
    !/^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:e[+-]?\d+)?$/i.test(value.trim())
  )
    return null;
  if (typeof value !== "number" && typeof value !== "string") return null;
  const n = Number(value);
  return Number.isFinite(n) && Math.abs(n) <= Number.MAX_SAFE_INTEGER
    ? n
    : null;
}
// Share an axis only when field names provide evidence of comparable units.
function unit(column: string) {
  if (
    /(^|_)(orders|items|payments|customers|count|quantity|qty|units)(_|$)/i.test(
      column,
    )
  )
    return "count";
  if (/(^|_)(value|price|sales|revenue|amount|cost|freight)(_|$)/i.test(column))
    return "value";
  return column.match(/(?:^|_)(days|hours|kg|cm|percent|ratio)$/i)?.[1];
}
export function infer(
  result: Result,
  context?: { question?: string; sql?: string | null },
): View {
  const { columns, rows } = result;
  const table: View = { kinds: ["Table"], x: "", ys: [], data: rows };
  if (!rows.length || !columns.length || result.truncated) return table;
  const ys = columns.filter(
    (c) =>
      !identifier.test(c) &&
      rows.some((r) => r[c] != null) &&
      rows.every((r) => r[c] == null || numeric(r[c]) !== null),
  );
  const dims = columns.filter((c) => !ys.includes(c));
  const data = rows.map((row) => ({
    ...row,
    ...Object.fromEntries(ys.map((c) => [c, numeric(row[c])])),
  }));
  if (!dims.length && ys.length && rows.length === 1)
    return { kinds: ["KPI", "Table"], x: "", ys, data };
  if (!dims.length && ys.length === 2 && rows.length > 1)
    return {
      kinds: ["Scatter", "Table"],
      x: ys[0],
      ys: ys.slice(1),
      data: data.filter((r) => ys.every((c) => r[c] != null)),
    };
  if (!dims.length && ys.length === 1 && rows.length >= 5) {
    const values = data
      .map((r) => r[ys[0]])
      .filter((v): v is number => typeof v === "number");
    const min = Math.min(...values),
      max = Math.max(...values);
    if (max === min) return table;
    const bins = Math.min(10, Math.ceil(Math.sqrt(values.length))),
      width = (max - min) / bins;
    const buckets = Array.from({ length: bins }, (_, i) => ({
      range: `${Number((min + i * width).toPrecision(5))} – ${Number((min + (i + 1) * width).toPrecision(5))}`,
      frequency: 0,
    }));
    values.forEach(
      (n) =>
        buckets[Math.min(bins - 1, Math.floor((n - min) / width))].frequency++,
    );
    return {
      kinds: ["Histogram", "Table"],
      x: "range",
      ys: ["frequency"],
      data: buckets,
    };
  }
  if (dims.length === 2 && ys.length === 1) {
    const date = dims.find((c) =>
      data.every(
        (r) =>
          /^\d{4}-\d\d(?:-\d\d(?:[ T].*)?)?$/.test(String(r[c])) &&
          Number.isFinite(Date.parse(String(r[c]))),
      ),
    );
    const category = dims.find((c) => c !== date)!;
    if (
      !date ||
      (identifier.test(category) &&
        /(^|_)(id|uuid|zip|postal|code)(_|$)/i.test(category))
    )
      return table;
    const labels = [...new Set(data.map((r) => r[category]))];
    if (
      labels.length < 2 ||
      labels.length > 4 ||
      labels.some((v) => typeof v !== "string" || !v.trim())
    )
      return table;
    const series = labels.map((v) => ys[0] + " · " + v);
    const periods = new Map<string, Row>();
    for (const row of data) {
      const key = String(row[date]);
      const point = periods.get(key) ?? { [date]: key };
      const field = series[labels.indexOf(row[category])];
      if (Object.hasOwn(point, field)) return table;
      point[field] = row[ys[0]];
      periods.set(key, point);
    }
    if (periods.size < 2) return table;
    return {
      kinds: ["Line", "Bars", "Table"],
      x: date,
      ys: series,
      data: [...periods.values()].sort(
        (a, b) => Date.parse(String(a[date])) - Date.parse(String(b[date])),
      ),
    };
  }
  if (dims.length !== 1 || !ys.length || ys.length > 4) return table;
  if (
    ys.length > 1 &&
    (!unit(ys[0]) || !ys.every((y) => unit(y) === unit(ys[0])))
  )
    return table;
  const x = dims[0],
    keys = data.map((r) => r[x]);
  if (keys.some((v) => v == null) || new Set(keys).size !== rows.length)
    return table;
  const years =
    /(^|_)year$/i.test(x) && keys.every((v) => /^\d{4}$/.test(String(v)));
  const dates =
    years ||
    keys.every(
      (v) =>
        /^\d{4}-\d\d(?:-\d\d(?:[ T].*)?)?$/.test(String(v)) &&
        Number.isFinite(Date.parse(String(v))),
    );
  if (dates)
    return {
      kinds: ["Line", "Area", "Bars", "Table"],
      x,
      ys,
      data: data.sort(
        (a, b) => Date.parse(String(a[x])) - Date.parse(String(b[x])),
      ),
    };
  if (
    /(^|_)(id|uuid|identifier|zip|postal|prefix|sku|code)(_|$)/i.test(x) ||
    rows.length > 35 ||
    keys.some((k) => typeof k !== "string")
  )
    return table;
  const ranking = /\b(top|rank(?:ed|ing)?|highest|lowest|ordered by)\b/i.test(
    context?.question ?? "",
  );
  const limited = /\b(limit|fetch first)\b/i.test(context?.sql ?? "");
  const sorted =
    ys.length === 1 &&
    data.every((r, i) => !i || Number(r[ys[0]]) <= Number(data[i - 1][ys[0]]));
  const kinds: Kind[] =
    ranking || sorted ? ["Ranking", "Bars"] : ["Bars", "Ranking"];
  const additiveCount =
    x === "payment_type"
      ? ["payments", "payment_count", "count"].includes(ys[0])
      : x === "order_status" &&
        ["orders", "order_count", "count"].includes(ys[0]);
  if (
    ys.length === 1 &&
    additiveCount &&
    !result.truncated &&
    !limited &&
    !ranking &&
    rows.length <= 8 &&
    data.every((r) => typeof r[ys[0]] === "number" && Number(r[ys[0]]) >= 0) &&
    data.some((r) => Number(r[ys[0]]) > 0)
  )
    kinds.unshift("Donut");
  return { kinds: [...kinds, "Table"], x, ys, data };
}
export function csv(result: Result) {
  const quote = (v: Cell) => {
    let s = String(v ?? "");
    if (
      /^[\s\uFEFF]*[=+@＝＋－＠-]|^[\t\r\n]/.test(s) &&
      !(typeof v === "number" && v < 0)
    )
      s = "'" + s;
    return '"' + s.replaceAll('"', '""') + '"';
  };
  return [
    result.columns,
    ...result.rows.map((r) => result.columns.map((c) => r[c])),
  ]
    .map((row) => row.map(quote).join(","))
    .join("\r\n");
}
