import { expect, type Page, test } from "@playwright/test";

/** Pick an NSE instrument from an instrument picker popover that is already open. */
async function pickInstrument(page: Page, query: string) {
  await page.getByPlaceholder("Search symbol or company…").fill(query);
  await page.getByRole("option").filter({ hasText: "NSE" }).first().click();
}

test("core research → backtest → paper trading journey", async ({ page }) => {
  const email = `e2e-${Date.now()}@quantedge.dev`;

  // Register (India default market) and land on the overview.
  await page.goto("/register");
  await page.getByLabel("Display name").fill("E2E Tester");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill("e2e-password-123");
  await page.getByRole("combobox").click();
  await page.getByRole("option", { name: /India/ }).click();
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page).toHaveURL(/\/overview$/);
  await expect(page.getByRole("heading", { name: "Overview" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Market sessions" })).toBeVisible();

  // Global search → instrument research with chart and provenance.
  await page.keyboard.press("Control+k");
  await page.getByPlaceholder("Symbol, company or page…").fill("RELIANCE");
  await page.getByRole("option").filter({ hasText: "NSE" }).first().click();
  await expect(page).toHaveURL(/\/research\/\d+$/);
  await expect(page.getByRole("img", { name: /Price chart/ })).toBeVisible();
  await page.getByRole("tab", { name: "Data provenance" }).click();
  await expect(page.getByText("Adjustment policy", { exact: true })).toBeVisible();

  // Strategy Lab: create from the catalogue, then backtest it.
  await page.getByRole("link", { name: "Strategy Lab" }).click();
  await page.getByRole("button", { name: "New strategy" }).first().click();
  await page.getByRole("dialog").getByRole("button", { name: "Create" }).click();
  await expect(page.getByText(/created \(v1\)/)).toBeVisible();
  await page.getByRole("button", { name: "Backtest" }).click();
  await expect(page).toHaveURL(/\/backtests\?strategy=\d+/);
  await page.getByRole("button", { name: "Add instrument" }).click();
  await pickInstrument(page, "RELIANCE");
  await page.keyboard.press("Escape");
  await page.getByRole("button", { name: "Run backtest" }).click();
  await expect(page).toHaveURL(/\/backtests\/\d+$/, { timeout: 120_000 });
  await expect(page.getByText("Final equity", { exact: true })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Growth of capital" })).toBeVisible();
  await page.getByRole("tab", { name: "Data & reproducibility" }).click();
  await expect(page.getByRole("columnheader", { name: "SHA-256" })).toBeVisible();

  // Paper trading: create an INR account and submit a simulated order.
  await page.getByRole("link", { name: "Paper Trading" }).click();
  await expect(page.getByText("SIMULATION ONLY", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "New account" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Create" }).click();
  await expect(page.getByText(/Paper account .* created/)).toBeVisible();
  await page.getByRole("combobox").filter({ hasText: "Select instrument" }).click();
  await pickInstrument(page, "INFY");
  await page.getByRole("button", { name: "Review simulated order" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Submit" }).click();
  await expect(page.getByText(/Simulated fill|queued|next eligible session|session/i).first()).toBeVisible();
  await page.getByRole("tab", { name: /Orders/ }).click();
  await expect(page.getByRole("cell", { name: "INFY" })).toBeVisible();
  await page.getByRole("tab", { name: "Ledger" }).click();
  await expect(page.getByText(/Reconciliation passed/)).toBeVisible();

  // Sign out returns to the login page.
  await page.getByRole("button", { name: "Account menu" }).click();
  await page.getByRole("menuitem", { name: "Sign out" }).click();
  await expect(page).toHaveURL(/\/login/);
});

test("unauthenticated visitors are redirected to login with a safe return path", async ({ page }) => {
  await page.goto("/risk");
  await expect(page).toHaveURL(/\/login\?next=%2Frisk$/);
  await expect(page.getByRole("heading", { name: "Sign in" })).toBeVisible();
});
