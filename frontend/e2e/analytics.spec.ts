import { expect, type Page, test } from "@playwright/test";

async function login(page: Page) {
  const email = `e2e-analytics-${Date.now()}@quantedge.dev`;
  await page.goto("/register");
  await page.getByLabel("Display name").fill("E2E Analytics");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill("e2e-password-123");
  await page.getByRole("combobox").click();
  await page.getByRole("option", { name: /India/ }).click();
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page).toHaveURL(/\/overview$/);
}

async function addInstruments(page: Page, symbols: string[]) {
  for (const s of symbols) {
    await page.getByRole("button", { name: "Add instrument" }).click();
    await page.getByPlaceholder("Search symbol or company…").fill(s);
    await page.getByRole("option").filter({ hasText: "NSE" }).first().click();
    await page.keyboard.press("Escape");
  }
}

test("portfolio optimizer, risk analytics and model training on real data", async ({ page }) => {
  await login(page);

  // Optimizer: max-Sharpe over three NSE stocks with a 50% cap.
  await page.goto("/portfolio");
  await addInstruments(page, ["TCS", "HDFCBANK", "ITC"]);
  await page.getByLabel("Max weight").fill("0.5");
  await page.getByRole("button", { name: "Optimize" }).click();
  await expect(page.getByRole("heading", { name: /Maximum Sharpe weights/ })).toBeVisible({ timeout: 90_000 });
  await expect(page.getByRole("heading", { name: "Efficient frontier" })).toBeVisible();
  await expect(page.getByText("Cyan = positive correlation", { exact: false })).toBeVisible();

  // Risk on custom weights.
  await page.goto("/risk");
  await page.getByRole("combobox").filter({ hasText: "Paper account holdings" }).click();
  await page.getByRole("option", { name: "Custom weights" }).click();
  await addInstruments(page, ["INFY", "RELIANCE"]);
  await page.getByRole("button", { name: "Analyze" }).click();
  await expect(page.getByRole("heading", { name: "VaR / CVaR by method" })).toBeVisible({ timeout: 90_000 });
  await expect(page.getByRole("heading", { name: "Daily return distribution" })).toBeVisible();

  // Model Lab: train the fast baseline and see the evaluation vs naive baselines.
  await page.goto("/model-lab");
  await page.getByRole("combobox").filter({ hasText: "XGBoost" }).click();
  await page.getByRole("option", { name: /Baseline/ }).click();
  await addInstruments(page, ["TCS"]);
  await page.getByRole("button", { name: /Train/ }).click();
  await expect(page.getByText(/Model trained and evaluated|Training failed/)).toBeVisible({ timeout: 150_000 });
  await expect(page.getByRole("tab", { name: "Metrics vs baselines" })).toBeVisible();
  await expect(page.getByText("Model (out-of-sample)")).toBeVisible();
});
