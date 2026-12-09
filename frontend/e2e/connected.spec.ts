import { test, expect } from "@playwright/test";
test("guest completes a real queued job and another guest cannot reopen it", async ({
  page,
}) => {
  test.setTimeout(120_000);
  await page.goto("/");
  await page.getByRole("button", { name: "Try as Guest" }).click();
  await page.getByLabel("Business question").fill("How many orders are there?");
  await page.getByRole("button", { name: "Run analysis" }).click();
  await expect(
    page.getByText("The test result contains three orders."),
  ).toBeVisible({ timeout: 30_000 });
  await expect(page.getByText("2 live submissions left")).toBeVisible();
  await page.getByText("View result table").click();
  await expect(
    page.getByRole("cell", { name: "3", exact: true }),
  ).toBeVisible();
  const detail = new URL(page.url()).pathname;
  await page.getByRole("button", { name: "Log out" }).click();
  await page.getByRole("button", { name: "Try as Guest" }).click();
  await expect(page.getByText("3 live submissions left")).toBeVisible();
  // Keep the new in-memory token while navigating to the first guest's UUID.
  await page.evaluate((path) => {
    history.pushState({}, "", path);
    window.dispatchEvent(new PopStateEvent("popstate"));
  }, detail);
  await expect(page.getByRole("alert")).toContainText("Analysis not found.");
});
