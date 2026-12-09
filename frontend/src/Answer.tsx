import { useState } from "react";
import Markdown from "react-markdown";
import remarkGfm from "remark-gfm";
import type { Element, ElementContent } from "hast";
import type { Result } from "./types";

const divider = /^\|?\s*:?-{3,}:?\s*(?:\|\s*:?-{3,}:?\s*)+\|?$/;
const cells = (line: string) => line.trim().slice(1, -1).split("|");

// Repair a single flattened, pipe-framed GFM table only if its rows agree
// with the separator width. Leave code, escaped pipes and prose untouched.
export function repairTables(text: string) {
  let fence = "";
  return text
    .split("\n")
    .map((line) => {
      const marker = line.match(/^ {0,3}(`{3,}|~{3,})/);
      if (marker) {
        if (!fence) fence = marker[1];
        else if (marker[1].startsWith(fence)) fence = "";
        return line;
      }
      if (fence || /[`\\]/.test(line) || /^ {4}/.test(line)) return line;
      const start = line.indexOf("|");
      if (start < 0 || !line.trimEnd().endsWith("|")) return line;
      let rows = line
        .slice(start)
        .trim()
        .split(/(?<=\|)\s*(?=\|)/);
      if (rows.length === 1) {
        const fields = cells(rows[0]);
        const separator = (field: string) => /^\s*:?-{3,}:?\s*$/.test(field);
        const width = fields.findIndex(separator);
        if (
          width < 2 ||
          fields.length < width * 3 ||
          fields.length % width ||
          !fields.slice(width, width * 2).every(separator)
        )
          return line;
        rows = Array.from(
          { length: fields.length / width },
          (_, i) =>
            "|" + fields.slice(i * width, (i + 1) * width).join("|") + "|",
        );
      }
      if (
        rows.length < 3 ||
        !divider.test(rows[1]) ||
        !rows.every((r) => cells(r).length === cells(rows[0]).length)
      )
        return line;
      const prefix = line.slice(0, start).trimEnd();
      return (prefix ? prefix + "\n\n" : "") + rows.join("\n");
    })
    .join("\n");
}

function content(node: ElementContent): string {
  if (node.type === "text") return node.value;
  return node.type === "element" ? node.children.map(content).join("") : "";
}
function duplicates(node: Element | undefined, result: Result | null) {
  if (!node || !result) return false;
  const elements = (el: Element, tag: string) =>
    el.children.filter(
      (c): c is Element => c.type === "element" && c.tagName === tag,
    );
  const rows = ["thead", "tbody"].flatMap((section) =>
    elements(node, section).flatMap((el) => elements(el, "tr")),
  );
  if (rows.length < 2 || rows.length - 1 > result.rows.length) return false;
  const names = elements(rows[0], "th").map((el) =>
    content(el).trim().toLowerCase().replace(/\s+/g, "_"),
  );
  const columns = names.map(
    (name) =>
      result.columns.find((c) => c.toLowerCase() === name) ??
      (result.columns.filter((c) => c.toLowerCase().endsWith("_" + name))
        .length === 1
        ? result.columns.find((c) => c.toLowerCase().endsWith("_" + name))
        : undefined),
  );
  if (
    !columns.length ||
    columns.some((c) => !c) ||
    new Set(columns).size !== columns.length
  )
    return false;
  return rows.slice(1).every((row, i) =>
    elements(row, "td").every((el, j) => {
      const expected = result.rows[i][columns[j]!];
      const shown = content(el).trim();
      const number = shown.replace(/^(?:R\$|BRL)\s*/, "");
      return (
        shown === String(expected) ||
        (typeof expected !== "boolean" &&
          expected != null &&
          /^-?(?:\d+|\d{1,3}(?:,\d{3})+)(?:\.\d+)?$/.test(number) &&
          Number(number.replaceAll(",", "")) === Number(expected))
      );
    }),
  );
}

export function Answer({
  text,
  result,
}: {
  text: string;
  result: Result | null;
}) {
  const [original, setOriginal] = useState(false);
  return (
    <div className="answer-prose">
      <Markdown
        skipHtml
        remarkPlugins={[remarkGfm]}
        disallowedElements={["img", "input"]}
        components={{
          table: ({ node, children }) =>
            duplicates(node, result) ? (
              <p className="table-reference">
                See the structured result table below.
              </p>
            ) : (
              <div
                className="table-scroll"
                role="region"
                aria-label="Answer table"
                tabIndex={0}
              >
                <table>{children}</table>
              </div>
            ),
        }}
      >
        {repairTables(text)}
      </Markdown>
      <details onToggle={(e) => setOriginal(e.currentTarget.open)}>
        <summary>Original answer</summary>
        {original && <pre>{text}</pre>}
      </details>
    </div>
  );
}
