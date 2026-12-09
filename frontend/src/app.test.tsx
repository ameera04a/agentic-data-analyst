import { afterEach, beforeEach, expect, it, vi } from "vitest";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Routes, Route } from "react-router-dom";
import { AuthForm, GuestButton, Demo } from "./Public";
import { Workspace } from "./Workspace";
import { SessionProvider } from "./session";
import { Report } from "./Report";
import { orders } from "./data";
import { createElement } from "react";
beforeEach(() =>
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe() {}
      unobserve() {}
      disconnect() {}
    },
  ),
);
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
function setup(path = "/") {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  render(
    <QueryClientProvider client={client}>
      <SessionProvider>
        <MemoryRouter initialEntries={[path]}>
          <Routes>
            <Route path="/" element={<GuestButton />} />
            <Route path="/workspace/:id?" element={<Workspace />} />
            <Route path="/login" element={<AuthForm />} />
            <Route path="/demo/:id" element={<Demo />} />
          </Routes>
        </MemoryRouter>
      </SessionProvider>
    </QueryClientProvider>,
  );
  return client;
}
const json = (data: unknown, status = 200) =>
  new Response(JSON.stringify(data), { status });
const token = (seconds = 1000) =>
  "x." + btoa(JSON.stringify({ exp: Date.now() / 1000 + seconds })) + ".x";
function mockGuest(remaining: number, seconds = 1000) {
  const profile = {
    id: "guest-1",
    account_type: "guest",
    remaining,
    guest_expires_at: new Date().toISOString(),
  };
  const fetcher = vi.fn(async (url: string, options: RequestInit) => {
    if (url.endsWith("/auth/guest"))
      return json({ access_token: token(seconds) }, 201);
    if (url.endsWith("/users/me")) return json(profile);
    if (options.method === "POST")
      return json({ analysis_id: "test", status: "queued" }, 202);
    if (url.endsWith("/analyses/test"))
      return json({
        ...orders,
        id: "test",
        status: "failed",
        error: "Query failed.",
        created_at: new Date().toISOString(),
      });
    return json({ items: [], has_more: false });
  });
  vi.stubGlobal("fetch", fetcher);
  return fetcher;
}
it("renders scalar demo with no requests and exposes the SQL", async () => {
  const f = vi.fn();
  vi.stubGlobal("fetch", f);
  setup("/demo/orders");
  expect(screen.getByText(/dataset contains 99,441 orders/)).toBeTruthy();
  expect(screen.getByText("Snapshot SQL")).toBeTruthy();
  expect(f).not.toHaveBeenCalled();
});
it("protects the workspace", () => {
  setup("/workspace");
  expect(screen.getByText("Welcome back")).toBeTruthy();
});
it("expires an in-memory guest session and clears identity caches", async () => {
  mockGuest(3, 1);
  const cache = setup();
  fireEvent.click(screen.getByText("Try as Guest"));
  await screen.findByText("Guest session");
  cache.setQueryData(["private"], "private contents");
  await screen.findByText(/Your session expired/, {}, { timeout: 4000 });
  expect(cache.getQueryData(["private"])).toBeUndefined();
});
it("blocks exhausted guest submissions", async () => {
  mockGuest(0);
  setup();
  fireEvent.click(screen.getByText("Try as Guest"));
  await screen.findByText("0 live submissions left");
  fireEvent.change(screen.getByLabelText("Business question"), {
    target: { value: "Count orders" },
  });
  expect((screen.getByText("Run analysis") as HTMLButtonElement).disabled).toBe(
    true,
  );
  expect(screen.getByText("explore the public demo")).toBeTruthy();
});
it("validates, submits once and reopens a failed question", async () => {
  const f = mockGuest(3);
  setup();
  fireEvent.click(screen.getByText("Try as Guest"));
  const q = await screen.findByLabelText("Business question");
  fireEvent.change(q, { target: { value: "  " } });
  expect((screen.getByText("Run analysis") as HTMLButtonElement).disabled).toBe(
    true,
  );
  fireEvent.click(screen.getByText("Order trends"));
  fireEvent.click(screen.getByText("Run analysis"));
  await screen.findByText("Query failed.");
  expect(
    f.mock.calls.filter(
      ([u, o]) => u.endsWith("/analyses") && o.method === "POST",
    ),
  ).toHaveLength(1);
  fireEvent.click(screen.getByText("Resubmit question"));
  expect(
    ((await screen.findByLabelText("Business question")) as HTMLTextAreaElement)
      .value,
  ).toBe(orders.question);
});
it("renders safe Markdown and discloses truncation", () => {
  render(
    createElement(Report, {
      report: {
        ...orders,
        answer: "<script>bad()</script>\n\n**Done**",
        query_result: { ...orders.query_result, truncated: true },
      },
    }),
  );
  expect(screen.getByText("Done").tagName).toBe("STRONG");
  expect(document.querySelector("script")).toBeNull();
  expect(screen.getByRole("status").textContent).toContain("truncated");
});
it("shows a useful connection failure", async () => {
  vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new Error()));
  setup();
  fireEvent.click(screen.getByText("Try as Guest"));
  await waitFor(() =>
    expect(screen.getByRole("alert").textContent).toContain(
      "Cannot reach the API",
    ),
  );
});

it("ends an authenticated session after a server-side 401", async () => {
  const f = mockGuest(3);
  const initial = f.getMockImplementation()!;
  f.mockImplementation((u, o) =>
    u.includes("/analyses?")
      ? Promise.resolve(json({ detail: "Invalid credentials." }, 401))
      : initial(u, o),
  );
  const cache = setup();
  fireEvent.click(screen.getByText("Try as Guest"));
  await screen.findByText("Your session expired. Please sign in again.");
  expect(cache.getQueriesData({ queryKey: ["analyses"] })).toHaveLength(0);
});
