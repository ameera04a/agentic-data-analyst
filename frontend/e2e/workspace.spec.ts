import { test, expect } from "@playwright/test";
import snapshots from "../src/demo.json" with { type: "json" };
test("public entry points and live session lifecycle", async ({
  page,
}, info) => {
  test.setTimeout(120_000);
  let status = "queued",
    submitted = false,
    reads = 0,
    title = "Order count",
    deleted = false,
    guest = true;
  const date = new Date().toISOString(),
    token =
      "x." +
      Buffer.from(JSON.stringify({ exp: Date.now() / 1000 + 600 })).toString(
        "base64url",
      ) +
      ".x";
  await page.route("**/auth/**", async (r) => {
    guest = r.request().url().endsWith("/guest");
    await r.fulfill({ json: { access_token: token } });
  });
  await page.route("**/users/me", (r) =>
    r.fulfill({
      json: guest
        ? {
            account_type: "guest",
            id: "guest",
            remaining: submitted ? 2 : 3,
            guest_expires_at: date,
          }
        : { id: "registered", email: "user@example.com" },
    }),
  );
  await page.route("**/analyses**", async (r) => {
    const method = r.request().method(),
      path = new URL(r.request().url()).pathname;
    const item = {
      ...snapshots[4],
      id: guest ? "guest-order-count" : "registered-order-count",
      title,
      status,
      created_at: date,
      completed_at: status === "completed" ? date : null,
    };
    if (method === "DELETE") {
      deleted = true;
      await r.fulfill({ status: 204 });
      return;
    }
    if (method === "PATCH") {
      title = r.request().postDataJSON().title;
      await r.fulfill({ json: { ...item, title } });
      return;
    }
    if (method === "POST") {
      submitted = true;
      await r.fulfill({
        status: 202,
        json: { analysis_id: item.id, status: "queued" },
      });
      return;
    }
    if (path === "/analyses") {
      await r.fulfill({
        json: { items: submitted && !deleted ? [item] : [], has_more: false },
      });
      return;
    }
    reads++;
    status = reads === 1 ? "queued" : reads === 2 ? "running" : "completed";
    await r.fulfill({
      json: {
        ...item,
        status,
        completed_at: status === "completed" ? new Date().toISOString() : null,
      },
    });
  });
  async function capture(name: string) {
    await page.evaluate(() => document.fonts.ready);
    if (name === "landing" || name === "demo") {
      await expect(
        page
          .locator(
            name === "landing" ? ".recharts-area-area" : ".recharts-line-curve",
          )
          .first(),
      ).toBeVisible();
      expect(
        (await page.locator(".recharts-wrapper").first().boundingBox())?.width,
      ).toBeGreaterThan(150);
    }
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
    ).toBe(true);
    await page.screenshot({
      path: "../docs/screenshots/" + info.project.name + "-" + name + ".png",
      fullPage: true,
    });
  }
  await page.goto("/");
  await expect(
    page.getByRole("heading", { name: "Commerce overview" }),
  ).toBeVisible();
  await capture("landing");
  await page.getByRole("link", { name: "Explore Demo", exact: true }).click();
  await page.getByText("Snapshot SQL", { exact: true }).click();
  await capture("demo");
  await page.getByRole("button", { name: "Try as Guest" }).click();
  await expect(page.getByText("Guest session", { exact: true })).toBeVisible();
  await capture("guest");
  async function visitSharedDataset() {
    if (info.project.name === "mobile") {
      await page.getByRole("button", { name: "Analysis history" }).click();
      await page
        .locator("aside")
        .getByRole("link", { name: "Dataset Explorer" })
        .click();
    } else {
      await page
        .locator("header")
        .getByRole("link", { name: "Dataset Explorer" })
        .click();
    }
    await expect(page.locator(".dataset-metrics")).toContainText("96,096");
    await page
      .locator("header")
      .getByRole("link", { name: "Workspace", exact: true })
      .click();
  }
  await visitSharedDataset();
  expect(submitted).toBe(false);
  await page.getByRole("button", { name: /Order trends/ }).click();
  await page.getByLabel("Business question").fill(snapshots[4].question);
  await page.getByRole("button", { name: "Run analysis" }).click();
  await expect(
    page.getByRole("heading", { name: "Waiting for a worker" }),
  ).toBeVisible();
  await expect(
    page.getByRole("heading", { name: "Analysis running" }),
  ).toBeVisible();
  await expect(page.getByText("Analyst answer", { exact: true })).toBeVisible();
  const terminalReads = reads;
  const detailPollReturned = page
    .waitForResponse(
      (response) =>
        /\/analyses\/[^/]+$/.test(new URL(response.url()).pathname),
      { timeout: 1_750 },
    )
    .then(
      () => true,
      () => false,
    );
  expect(await detailPollReturned).toBe(false);
  expect(reads).toBe(terminalReads);
  expect(reads).toBeGreaterThanOrEqual(3);
  await capture("completed");
  await page.getByRole("button", { name: "Log out" }).click();
  await expect(
    page.getByRole("heading", { name: "Welcome back" }),
  ).toBeVisible();
  await capture("login");
  await page.getByLabel("Email address").fill("user@example.com");
  await page.getByLabel("Password", { exact: true }).fill("test credential");
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await visitSharedDataset();
  if (info.project.name === "mobile")
    await page.getByRole("button", { name: "Analysis history" }).click();
  await page.getByRole("link", { name: /Order count/ }).click();
  await page.getByRole("button", { name: "Rename" }).click();
  await page.getByLabel("Analysis title").fill("Order review");
  await page.getByRole("button", { name: "Save title" }).click();
  await expect(
    page.getByRole("heading", { name: "Order review" }).first(),
  ).toBeVisible();
  await page.getByRole("button", { name: "Delete", exact: true }).click();
  await page.getByRole("button", { name: "Confirm delete" }).click();
  await expect(page.getByLabel("Business question")).toBeVisible();
});

test("public dataset filters, schema and about work offline", async ({
  page,
}, info) => {
  const calls: string[] = [];
  await page.route("http://127.0.0.1:8000/**", (r) => {
    calls.push(r.request().url());
    return r.abort();
  });
  if (info.project.name === "mobile") {
    await page.goto("/about");
    await expect(
      page.getByRole("heading", { name: "How the application works" }),
    ).toBeVisible();
    await page
      .getByRole("main")
      .getByRole("link", { name: "Dataset Explorer" })
      .click();
  } else {
    await page.goto("/dataset");
  }
  await expect(
    page.getByRole("heading", { name: "Dataset Explorer" }),
  ).toBeVisible();
  await expect(page.locator(".recharts-line-curve").first()).toBeVisible();
  await page.evaluate(() => document.fonts.ready);
  for (const name of ["dataset", "about"]) {
    if (name === "about")
      await page
        .locator("header")
        .getByRole("link", { name: "About", exact: true })
        .click();
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
    ).toBe(true);
    await page.screenshot({
      path: "../docs/screenshots/" + info.project.name + "-" + name + ".png",
      fullPage: true,
    });
    if (name === "dataset") {
      await page.getByLabel("Purchase year").selectOption("2017");
      await page.getByLabel("Visualization").selectOption("Table");
      await expect(page.getByRole("cell", { name: "2017-01" })).toBeVisible();
      await expect(page.getByRole("cell", { name: "2018-01" })).toHaveCount(0);
      const orders = page.locator("summary").filter({ hasText: /^orders / });
      await orders.focus();
      await page.keyboard.press("Enter");
      await expect(
        page.getByRole("cell", { name: "order_purchase_timestamp" }),
      ).toBeVisible();
      await page.getByLabel("Use dark theme").click();
    } else {
      await expect(
        page.getByRole("heading", { name: "How the application works" }),
      ).toBeVisible();
    }
  }
  expect(calls).toEqual([]);
});

test("demo exploration stays public in both themes", async ({ page }) => {
  test.setTimeout(120_000);
  const apiCalls: string[] = [];
  await page.route("**/analyses**", (r) => {
    apiCalls.push(r.request().url());
    return r.abort();
  });
  await page.goto("/demo/methods");
  await page.getByLabel("Use dark theme").click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await expect(page.locator(".recharts-sector").first()).toBeVisible();
  await page.getByLabel("Visualization").selectOption("Bars");
  await expect(page.locator(".recharts-bar-rectangle").first()).toBeVisible();
  const downloaded = page.waitForEvent("download");
  await page.getByRole("button", { name: "Export CSV" }).click();
  expect((await downloaded).suggestedFilename()).toBe("olist-methods.csv");
  await page.getByLabel("Visualization").selectOption("Table");
  await expect(page.getByRole("cell", { name: "credit_card" })).toBeVisible();
  expect(apiCalls).toEqual([]);
});

test("state ranking and a wide analyst answer stay readable", async ({
  page,
}, info) => {
  await page.route("**/auth/guest", (r) =>
    r.fulfill({
      json: {
        access_token:
          "x." +
          Buffer.from(
            JSON.stringify({ exp: Date.now() / 1000 + 600 }),
          ).toString("base64url") +
          ".x",
      },
    }),
  );
  await page.route("**/users/me", (r) =>
    r.fulfill({
      json: {
        id: "fixture",
        account_type: "guest",
        remaining: 3,
        guest_expires_at: new Date().toISOString(),
      },
    }),
  );
  const report = snapshots[1];
  const rows = report.query_result.rows.filter(
    (row) => "customer_state" in row,
  );
  const table =
    "| Customer state | Payment value |\n|---|---|\n" +
    rows
      .map((r) => "|" + r.customer_state + "|" + r.payment_value + "|")
      .join("\n");
  const item = {
    ...report,
    id: "states",
    status: "completed",
    created_at: new Date().toISOString(),
    answer: report.answer + "\n\n" + table,
  };
  await page.route("**/analyses**", (r) =>
    r.fulfill({
      json: /\/states(?:-wide)?$/.test(new URL(r.request().url()).pathname)
        ? item
        : { items: [item], has_more: false },
    }),
  );
  await page.goto("/");
  await page.getByRole("button", { name: "Try as Guest" }).click();
  await expect(page.getByText("Guest session", { exact: true })).toBeVisible();
  if (info.project.name === "mobile")
    await page.getByRole("button", { name: "Analysis history" }).click();
  await page.locator("aside").getByRole("link", { name: report.title }).click();
  await expect(page.getByLabel("Visualization")).toHaveValue("Ranking");
  await expect(page.locator(".recharts-bar-rectangle")).toHaveCount(10);
  await expect(
    page.locator("figure").getByText("SP", { exact: true }),
  ).toBeVisible();
  await expect(
    page.locator("figure").getByText("Payment value (BRL)", { exact: true }),
  ).toBeVisible();
  await expect(page.locator(".answer table")).toHaveCount(0);
  await page.screenshot({
    path: "../docs/screenshots/" + info.project.name + "-ranking.png",
    fullPage: true,
  });
  // Exercise a wide narrative table with independent columns.
  item.answer =
    "| First | Second | Third | Fourth | Fifth | Sixth |\n|---|---|---|---|---|---|\n|1|2|3|4|5|6|";
  item.id = "states-wide";
  if (info.project.name === "mobile") {
    await page.getByRole("button", { name: "Analysis history" }).click();
    await page
      .locator("aside")
      .getByRole("link", { name: "Dataset Explorer" })
      .click();
  } else {
    await page
      .locator("header")
      .getByRole("link", { name: "Dataset Explorer" })
      .click();
  }
  await page.getByRole("link", { name: "Workspace", exact: true }).click();
  await page.evaluate(() => {
    history.pushState({}, "", "/workspace/states-wide");
    window.dispatchEvent(new PopStateEvent("popstate"));
  });
  const region = page.getByRole("region", { name: "Answer table" });
  await expect(region).toBeVisible();
  if (info.project.name === "mobile")
    expect(await region.evaluate((el) => el.scrollWidth > el.clientWidth)).toBe(
      true,
    );
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBe(true);
});

test("registration, invalid credentials and protected workspace", async ({
  page,
}) => {
  test.setTimeout(120_000);
  let registered = false;
  await page.route("**/auth/register", (r) => {
    const status = registered ? 201 : 409;
    registered = true;
    return r.fulfill({
      status,
      json:
        status === 409
          ? { detail: "Email already registered." }
          : { id: "user", email: "user@example.com" },
    });
  });
  await page.route("**/auth/login", (r) => {
    const ok = r.request().postDataJSON().password === "valid test password";
    return r.fulfill({
      status: ok ? 200 : 401,
      json: ok
        ? {
            access_token:
              "x." +
              Buffer.from(
                JSON.stringify({ exp: Date.now() / 1000 + 600 }),
              ).toString("base64url") +
              ".x",
          }
        : { detail: "Invalid credentials." },
    });
  });
  await page.route("**/users/me", (r) =>
    r.fulfill({ json: { id: "user", email: "user@example.com" } }),
  );
  await page.route("**/analyses?**", (r) =>
    r.fulfill({ json: { items: [], has_more: false } }),
  );
  await page.goto("/register");
  await page.getByLabel("Email address").fill("user@example.com");
  await page.getByLabel("Password", { exact: true }).fill("a test password");
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page.getByRole("alert")).toContainText(
    "Email already registered.",
  );
  await page.getByRole("link", { name: "Already registered? Sign in" }).click();
  await expect(page.getByRole("heading", { name: "Welcome back" })).toBeVisible();
  await page.getByLabel("Email address").fill("user@example.com");
  await page.getByLabel("Password", { exact: true }).fill("invalid password");
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page.getByRole("alert")).toContainText("Invalid credentials.");
  await page.getByLabel("Password", { exact: true }).fill("valid test password");
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page).toHaveURL(/\/workspace$/);
  await expect(
    page.getByRole("heading", { name: "What would you like to analyze?" }),
  ).toBeVisible();
  await page.reload();
  await expect(
    page.getByRole("heading", { name: "Welcome back" }),
  ).toBeVisible();
});
