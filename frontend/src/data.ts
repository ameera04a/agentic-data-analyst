import snapshots from "./demo.json";
import { readResult } from "./types";
export const demos = snapshots.map((snapshot) => {
  const query_result = readResult(snapshot.query_result);
  if (!query_result) throw new Error("Invalid demo snapshot: " + snapshot.id);
  return { ...snapshot, query_result };
});
export const [monthly, states, methods, categories, orders] = demos;
