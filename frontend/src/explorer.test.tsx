import { afterEach, expect, it } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { Answer, repairTables } from "./Answer";
import snapshot from "./explorer.json";
import { methods, monthly, states } from "./data";
import { infer } from "./visualize";
import { readResult } from "./types";

afterEach(cleanup);
it("exposes the five loaded business schemas and verified source metrics", () => {
  expect(
    Object.fromEntries(snapshot.tables.map((t) => [t.name, t.rows])),
  ).toEqual({
    orders: 99441,
    order_items: 112650,
    order_payments: 103886,
    customers: 99441,
    products: 32951,
  });
  expect(Object.values(snapshot.metrics)).toEqual([
    99441, 103886, 96096, 3095, 32951, 27, 5,
  ]);
  expect(
    snapshot.tables.every((t) => t.columns.every((c) => c.name && c.type)),
  ).toBe(true);
});
it("reconciles order and payment aggregates with the existing demo reports", () => {
  for (const [title, report] of [
    ["Monthly orders", monthly],
    ["Payment method distribution", methods],
    ["Payment value by state", states],
  ] as const) {
    expect(snapshot.charts.find((c) => c.title === title)?.result.rows).toEqual(
      report.query_result.rows,
    );
  }
  for (const chart of snapshot.charts) {
    expect(infer(readResult(chart.result)!).kinds[0], chart.title).not.toBe(
      "Table",
    );
  }
});
it("keeps limited distributions and explicit rankings out of donuts", () => {
  expect(
    infer(methods.query_result, { question: "Rank payment types" }).kinds[0],
  ).toBe("Ranking");
  expect(
    infer(methods.query_result, { sql: "SELECT ... LIMIT 2" }).kinds,
  ).not.toContain("Donut");
  expect(infer({ ...methods.query_result, truncated: true }).kinds).toEqual([
    "Table",
  ]);
  expect(
    infer(states.query_result, { question: states.question }).kinds[0],
  ).toBe("Ranking");
});
it("reconciles geographic, item, review and payment populations", () => {
  function sum(title: string, measure: string) {
    const result = readResult(
      snapshot.charts.find((c) => c.title === title)?.result,
    )!;
    return result.rows.reduce((total, row) => total + Number(row[measure]), 0);
  }
  expect(sum("Orders by status", "orders")).toBe(
    snapshot.metrics["Total orders"],
  );
  expect(sum("Orders by customer state", "orders")).toBe(
    snapshot.metrics["Total orders"],
  );
  expect(sum("Sellers by state", "sellers")).toBe(snapshot.metrics.Sellers);
  expect(sum("Item price distribution", "items")).toBe(112650);
  expect(sum("Review scores", "reviews")).toBe(99224);
  for (const title of ["Monthly payment value", "Payment value by method"]) {
    expect(sum(title, "payment_value")).toBeCloseTo(
      sum("Payment value by state", "payment_value"),
      2,
    );
  }
});
it("pivots unique period/category pairs and leaves gaps unfilled", () => {
  const result = {
    columns: ["month", "channel", "sales"],
    rows: [
      { month: "2018-01", channel: "A", sales: 3 },
      { month: "2018-01", channel: "B", sales: 4 },
      { month: "2018-02", channel: "A", sales: 0 },
    ],
  };
  const view = infer(result);
  expect(view.kinds[0]).toBe("Line");
  expect(view.data[1][view.ys[1]]).toBeUndefined();
  expect(
    infer({ ...result, rows: [...result.rows, result.rows[0]] }).kinds,
  ).toEqual(["Table"]);
});
it("renders flattened Markdown in a focusable scrolling table", () => {
  render(
    <Answer
      result={null}
      text={"**Summary** | State | Sales | | --- | --- | | SP | 4 |"}
    />,
  );
  expect(screen.getByRole("columnheader", { name: "State" })).toBeTruthy();
  expect(screen.getByRole("region", { name: "Answer table" }).tabIndex).toBe(0);
  expect(screen.getByText("Summary").tagName).toBe("STRONG");
});
it("preserves distinct findings and collapses matching result tables", () => {
  const rows = Array.from({ length: 35 }, (_, i) => ({
    city: "City " + i,
    sales: i + 1,
  }));
  const text =
    "| City | Sales |\n|---|---|\n" +
    rows.map((r) => "|" + r.city + "|" + r.sales + "|").join("\n");
  const view = render(
    <Answer text={text} result={{ columns: ["city", "sales"], rows }} />,
  );
  expect(screen.queryByRole("table")).toBeNull();
  expect(screen.getByText("Original answer")).toBeTruthy();
  view.rerender(<Answer text={text} result={null} />);
  expect(screen.getAllByRole("row")).toHaveLength(36);
});
it("keeps code examples literal and drops executable HTML", () => {
  const code = "~~~sql\n| A | B | | --- | --- | | 1 | 2 |\n~~~";
  expect(repairTables(code)).toBe(code);
  render(
    <Answer text={code + '\n\n<img src=x onerror="alert(1)">'} result={null} />,
  );
  expect(document.querySelector("img")).toBeNull();
  expect(document.querySelector("pre code")).toBeTruthy();
});
