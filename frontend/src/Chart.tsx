import { useState } from "react";
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  Line,
  LineChart,
  Pie,
  PieChart,
  ResponsiveContainer,
  Scatter,
  ScatterChart,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { format, label, type Result } from "./types";
import { infer, type Kind } from "./visualize";
const colors = [
  "var(--chart-blue)",
  "var(--chart-medium-blue)",
  "var(--chart-saffron)",
  "var(--chart-green)",
  "var(--chart-slate)",
  "var(--chart-purple)",
  "var(--chart-gold)",
];
const monetary =
  /(?:^|[ _])(?:price|payment[ _]value|sales|revenue|freight[ _]value|amount)$/i;
const axisLabel = (field: string) =>
  label(field) + (monetary.test(field) ? " (BRL)" : "");

function measureColors(fields: string[]) {
  const available = [...colors];
  return fields.map((field) => {
    const preferred = /customer/.test(field)
      ? "var(--chart-blue)"
      : /seller/.test(field)
        ? "var(--chart-green)"
        : /product|item|review/.test(field)
          ? "var(--chart-saffron)"
          : /estimated|payment|sales|revenue/.test(field)
            ? "var(--chart-medium-blue)"
            : "var(--chart-blue)";
    const index = available.indexOf(preferred);
    return available.splice(index < 0 ? 0 : index, 1)[0];
  });
}
export function Table({ result }: { result: Result }) {
  return (
    <div className="table-scroll" tabIndex={0} aria-label="SQL results">
      <table>
        <thead>
          <tr>
            {result.columns.map((c) => (
              <th key={c}>{label(c)}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {result.rows.map((r, i) => (
            <tr key={i}>
              {result.columns.map((c) => (
                <td
                  key={c}
                  className={
                    /(^|_)(id|uuid)$/.test(c) ? "technical" : undefined
                  }
                >
                  {r[c] === null ? "NULL" : String(r[c] ?? "")}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
export function Chart({
  result,
  kind,
  title,
  height = 260,
}: {
  result: Result;
  kind: Kind;
  title: string;
  height?: number;
}) {
  const { x, ys, data: complete } = infer(result);
  const [allRanks, setAllRanks] = useState(false);
  const limited = kind === "Ranking" && complete.length > 10;
  const data = limited && !allRanks ? complete.slice(0, 10) : complete;
  if (kind === "Table") return <Table result={result} />;
  if (!data.length) return <p>No complete values for this visualization.</p>;
  if (kind === "KPI")
    return (
      <div className="metrics">
        {ys.map((y) => (
          <div key={y}>
            <small>{label(y)}</small>
            <strong>{format(data[0][y])}</strong>
          </div>
        ))}
      </div>
    );
  const horizontal = kind === "Ranking",
    donut = kind === "Donut",
    scatter = kind === "Scatter";
  const series = measureColors(ys);
  const rankedPeak =
    horizontal && ys.length === 1
      ? Math.max(
          ...complete.map((row) =>
            typeof row[ys[0]] === "number" ? Number(row[ys[0]]) : -Infinity,
          ),
        )
      : undefined;
  const tip = (
    <Tooltip
      contentStyle={{
        background: "var(--card)",
        border: "1px solid var(--border)",
        borderRadius: 8,
        color: "var(--text)",
      }}
      itemStyle={{ color: "var(--text)" }}
      formatter={(value, name) => [
        monetary.test(String(name))
          ? Number(value).toLocaleString("en", {
              style: "currency",
              currency: "BRL",
            })
          : Number(value).toLocaleString(undefined, {
              maximumFractionDigits: 6,
            }),
        label(String(name)),
      ]}
    />
  );
  const axis = {
    tick: { fontSize: 11, fill: "var(--muted)" },
    tickLine: false,
    axisLine: false,
  };
  const axes = (
    <>
      <CartesianGrid
        stroke="var(--border)"
        strokeDasharray="3 4"
        vertical={horizontal}
        horizontal={!horizontal}
      />
      <XAxis
        {...axis}
        type={horizontal || scatter ? "number" : "category"}
        dataKey={horizontal ? undefined : x}
        name={label(horizontal ? ys[0] : x)}
        height={height >= 260 ? 48 : undefined}
        label={
          height >= 260
            ? {
                value: axisLabel(horizontal ? ys[0] : x),
                position: "insideBottom",
                fill: "var(--muted)",
                fontSize: 11,
              }
            : undefined
        }
        tickFormatter={
          horizontal
            ? (v) =>
                Intl.NumberFormat("en", { notation: "compact" }).format(
                  Number(v),
                )
            : undefined
        }
        tickMargin={8}
        minTickGap={24}
      />
      <YAxis
        {...axis}
        dataKey={horizontal ? x : scatter ? ys[0] : undefined}
        name={label(horizontal ? x : ys[0])}
        label={
          height >= 260 && !horizontal
            ? {
                value: ys.map(axisLabel).join(" / "),
                angle: -90,
                position: "insideLeft",
                fill: "var(--muted)",
                fontSize: 11,
              }
            : undefined
        }
        type={horizontal ? "category" : "number"}
        interval={horizontal ? 0 : undefined}
        width={
          horizontal
            ? Math.min(
                130,
                Math.max(34, ...data.map((r) => String(r[x]).length * 7 + 12)),
              )
            : height >= 260
              ? 62
              : 48
        }
        tickFormatter={(v) =>
          typeof v === "number"
            ? Intl.NumberFormat("en", { notation: "compact" }).format(v)
            : String(v).slice(0, 20)
        }
      />
      {tip}
      {ys.length > 1 && <Legend />}
    </>
  );
  let graph;
  if (donut)
    graph = (
      <PieChart>
        <Pie
          data={data}
          dataKey={ys[0]}
          nameKey={x}
          innerRadius="58%"
          outerRadius="86%"
          paddingAngle={1}
          isAnimationActive={false}
        >
          {data.map((_, i) => (
            <Cell key={i} fill={colors[i % colors.length]} />
          ))}
        </Pie>
        {tip}
      </PieChart>
    );
  else if (scatter)
    graph = (
      <ScatterChart>
        {axes}
        <Scatter data={data} fill={series[0]} name={label(ys[0])} />
      </ScatterChart>
    );
  else if (kind === "Line" || kind === "Area") {
    const C = kind === "Line" ? LineChart : AreaChart;
    graph = (
      <C data={data} margin={{ top: 10, left: 0, right: 34, bottom: 4 }}>
        {axes}
        {ys.map((y, i) =>
          kind === "Line" ? (
            <Line
              key={y}
              dataKey={y}
              name={label(y)}
              stroke={series[i]}
              strokeWidth={3}
              dot={false}
              isAnimationActive={false}
            />
          ) : (
            <Area
              key={y}
              dataKey={y}
              name={label(y)}
              stroke={series[i]}
              strokeWidth={3}
              fill={series[i]}
              fillOpacity={0.17}
              isAnimationActive={false}
            />
          ),
        )}
      </C>
    );
  } else
    graph = (
      <BarChart
        data={data}
        margin={{ top: 8, left: 0, right: 18, bottom: 4 }}
        layout={horizontal ? "vertical" : "horizontal"}
      >
        {axes}
        {ys.map((y, i) => (
          <Bar
            key={y}
            dataKey={y}
            name={label(y)}
            fill={series[i]}
            maxBarSize={30}
            radius={3}
            isAnimationActive={false}
          >
            {rankedPeak !== undefined &&
              data.map((row, index) => (
                <Cell
                  key={index}
                  fill={
                    row[y] === rankedPeak
                      ? colors[0]
                      : series[i] === colors[0]
                        ? colors[1]
                        : series[i]
                  }
                />
              ))}
          </Bar>
        ))}
      </BarChart>
    );
  return (
    <figure aria-label={title}>
      {limited && (
        <div className="rank-range">
          <small>
            Showing {data.length} of {complete.length} returned categories in
            result order
          </small>
          <button onClick={() => setAllRanks(!allRanks)}>
            {allRanks ? "Show first 10" : "Show all categories"}
          </button>
        </div>
      )}
      <ResponsiveContainer
        width="100%"
        height={horizontal ? Math.max(height, data.length * 25) : height}
        minWidth={0}
      >
        {graph}
      </ResponsiveContainer>
      {donut ? (
        <figcaption className="legend">
          {data.map((r, i) => {
            const percent =
              (100 * Number(r[ys[0]])) /
              data.reduce((sum, p) => sum + Number(p[ys[0]]), 0);
            return (
              <span key={i}>
                <i style={{ background: colors[i % colors.length] }} />
                {label(String(r[x]))} ·{" "}
                {percent > 0 && percent < 0.1 ? "<0.1" : percent.toFixed(1)}%
              </span>
            );
          })}
          <small>Share of returned rows by {label(ys[0]).toLowerCase()}</small>
        </figcaption>
      ) : (
        <figcaption>
          {label(x)} · {ys.map(label).join(" / ")}
        </figcaption>
      )}
    </figure>
  );
}
