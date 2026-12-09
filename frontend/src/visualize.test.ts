import { describe, expect, it } from "vitest";
import { infer, csv, numeric } from "./visualize";
import type { Row } from "./types";
import { readResult } from "./types";
it("recovers legacy column order and rejects malformed results", () => {
  expect(readResult({ rows: [{ count: 3 }] })).toEqual({
    columns: ["count"],
    rows: [{ count: 3 }],
    truncated: false,
  });
  expect(readResult({ rows: "error" })).toBeNull();
  expect(readResult({ rows: [null] })).toBeNull();
});
const view = (rows: Row[]) =>
  infer({ columns: Object.keys(rows[0] || {}), rows });
describe("chart inference", () => {
  it("keeps counts and prices off a shared axis", () =>
    expect(view([{ month: "2018-01", orders: 12, price: 200 }]).kinds).toEqual([
      "Table",
    ]));
  it("recognizes annual trends", () =>
    expect(
      view([
        { year: 2018, count: 3 },
        { year: 2017, count: 1 },
      ]).data[0].year,
    ).toBe(2017));
  it("shows an empty table for zero rows", () =>
    expect(view([]).kinds).toEqual(["Table"]));
  it("converts a PostgreSQL decimal only in chart data", () => {
    const row = { value: "13.40" };
    expect(view([row])).toMatchObject({
      kinds: ["KPI", "Table"],
      data: [{ value: 13.4 }],
    });
    expect(row.value).toBe("13.40");
  });
  it.each([
    "customer_id",
    "zip_code",
    "customer_zip_code_prefix",
    "payment_sequential",
    "year",
  ])("keeps %s out of scalar measures", (c) =>
    expect(view([{ [c]: "12345" }]).kinds).toEqual(["Table"]),
  );
  it("sorts months and retains multiple measures", () =>
    expect(
      view([
        { month: "2018-10", orders: "10", items: 0 },
        { month: "2018-01", orders: null, items: -1 },
      ]),
    ).toMatchObject({
      kinds: ["Line", "Area", "Bars", "Table"],
      data: [
        { month: "2018-01", orders: null, items: -1 },
        { month: "2018-10", orders: 10, items: 0 },
      ],
    }));
  it("chooses horizontal rankings and ordinary comparisons", () => {
    expect(
      view([
        { state: "SP", value: 9 },
        { state: "RJ", value: 2 },
      ]).kinds[0],
    ).toBe("Ranking");
    expect(
      view([
        { state: "SP", value: 2 },
        { state: "RJ", value: 9 },
      ]).kinds[0],
    ).toBe("Bars");
  });
  it("only offers donuts for non-negative additive counts of exclusive categories", () => {
    const rows = [
      { payment_type: "card", payments: 2 },
      { payment_type: "cash", payments: 1 },
    ];
    expect(view(rows).kinds[0]).toBe("Donut");
    expect(view(rows.map((r) => ({ ...r, payments: 0 }))).kinds).not.toContain(
      "Donut",
    );
    expect(view([{ ...rows[0], payments: -1 }]).kinds).not.toContain("Donut");
    expect(view([{ payment_type: "card", average: 4 }]).kinds).not.toContain(
      "Donut",
    );
  });
  it("omits incomplete scatter pairs", () =>
    expect(
      view([
        { weight: 3, price: 5 },
        { weight: 4, price: null },
      ]),
    ).toMatchObject({
      kinds: ["Scatter", "Table"],
      data: [{ weight: 3, price: 5 }],
    }));
  it("bins all non-null measurements including the upper endpoint", () => {
    const v = view([-5, -1, 0, 1, 5, null].map((v) => ({ v })));
    expect(v.kinds[0]).toBe("Histogram");
    expect(v.data.reduce((s, r) => s + Number(r.frequency), 0)).toBe(5);
  });
  it("keeps duplicate categories, multiple dimensions and all-null values in tables", () => {
    for (const rows of [
      [
        { k: "A", n: 1 },
        { k: "A", n: 2 },
      ],
      [{ a: "A", b: "B", n: 2 }],
      [{ n: null }],
    ])
      expect(view(rows).kinds).toEqual(["Table"]);
  });
  it.each(["", " ", "nan", "123abc", "0x07", "9007199254740999", null, false])(
    "rejects unsafe numeric conversion of %s",
    (v) => expect(numeric(v)).toBeNull(),
  );
  it("quotes CSV, preserves decimals, guards formulas in headings and cells", () =>
    expect(
      csv({
        columns: ["=x", "v"],
        rows: [
          { "=x": "  =BAD()", v: "1.00" },
          { "=x": 'a,"b"', v: null },
        ],
      }),
    ).toBe('"\'=x","v"\r\n"\'  =BAD()","1.00"\r\n"a,""b""",""'));
});
