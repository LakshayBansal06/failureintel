import { api, expect, loginAs, test } from "./fixtures";

/** Full user journey from docs/ui_inventory.md §Journey. */
test("journey: login → incident → live investigation → evidence span → review → retrievable → benchmark → export", async ({
  page,
}) => {
  // 1. login through the real form
  await page.goto("/");
  await page.getByRole("listitem").filter({ hasText: "engineer" }).click();
  await page.getByLabel("Password").fill("failureintel-demo");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("heading", { name: "Overview" })).toBeVisible();

  // 2. create incident through the form (starts an investigation)
  await page.goto("/investigations?new=1");
  const dlg = page.getByRole("dialog", { name: "New incident" });
  await expect(dlg).toBeVisible();
  await dlg.getByRole("combobox", { name: "Asset" }).click();
  await page.getByRole("option", { name: /^FAN-310/ }).click();
  await dlg.getByRole("combobox", { name: "Component" }).click();
  await page.getByRole("option", { name: /bearing DE/i }).click();
  const title = `E2E grinding DE bearing ${Date.now()}`;
  await dlg.getByLabel("Title").fill(title);
  await dlg
    .getByLabel("Observation")
    .fill("Grinding noise and impacting at the DE bearing of the supply fan; temperature rising during the shift.");
  await dlg.getByRole("button", { name: "Grinding noise" }).click();
  await dlg.getByRole("button", { name: "Impacting / high kurtosis" }).click();
  await dlg.getByRole("button", { name: "Create & investigate" }).click();
  await expect(page.getByText(/Investigation INV-.* started/)).toBeVisible();

  // 3. watch streaming: ribbon reaches REPORT and the report renders
  const ribbon = page.getByRole("list", { name: "Investigation workflow states" });
  await expect(ribbon).toBeVisible();
  await expect(page.getByLabel("Workflow event log")).toContainText("Report ready for human review", {
    timeout: 120_000,
  });
  await expect(page.getByText("ranked hypotheses (scores are uncalibrated)")).toBeVisible({ timeout: 60_000 });
  const invId = new URL(page.url()).searchParams.get("inv")!;
  expect(invId).toMatch(/^INV-/);

  // 4. inspect an evidence span: open the evidence tab, open a document citation if present, else an incident
  await page.getByRole("tab", { name: /Evidence/ }).click();
  const cite = page.locator("table button").first();
  await expect(cite).toBeVisible();
  await cite.click();
  await expect(page.getByRole("complementary", { name: "Inspector" })).toBeVisible();
  await page.getByRole("button", { name: "Close inspector (Esc)" }).click();

  // 5. submit human review with actual cause + outcome
  await page.getByRole("tab", { name: "Review" }).click();
  await page.getByRole("combobox", { name: "Actual cause" }).click();
  await page.getByRole("option", { name: "Rolling-element defect" }).click();
  await page.getByRole("combobox", { name: "Intervention" }).click();
  await page.getByRole("option", { name: "Replace bearing" }).click();
  await page.getByRole("combobox", { name: "Outcome" }).click();
  await page.getByRole("option", { name: "Verified successful" }).click();
  await page.getByRole("button", { name: "Submit review" }).click();
  await expect(page.getByText(/now part of the failure memory|now retrievable/).first()).toBeVisible();

  // 6. new outcome becomes retrievable (UI search on the memory page)
  const inv = await api<{ incident_id: string }>(page, "engineer", `/api/v1/investigations/${invId}`);
  await page.goto(`/memory?q=${encodeURIComponent(title + " FAN-310 grinding DE bearing supply fan")}`);
  await expect(page.getByRole("list", { name: "Retrieved evidence" })).toContainText(inv.incident_id, {
    timeout: 60_000,
  });

  // 7. export report
  await page.goto(`/investigations?inv=${invId}`);
  const [pdf] = await Promise.all([
    page.waitForEvent("download"),
    page.getByRole("button", { name: "Export PDF" }).click(),
  ]);
  expect(pdf.suggestedFilename()).toBe(`${invId}.pdf`);
  const [json] = await Promise.all([
    page.waitForEvent("download"),
    page.getByRole("button", { name: "Export JSON" }).click(),
  ]);
  expect(json.suggestedFilename()).toBe(`${invId}.json`);
});

test("journey: run benchmark and view comparison (reliability role)", async ({ page }) => {
  await loginAs(page, "reliability");
  await page.goto("/benchmark");
  await page.getByRole("button", { name: "B1", exact: true }).click(); // deselect all but B0
  for (const c of ["B2", "B3", "B4", "B5"]) await page.getByRole("button", { name: c, exact: true }).click();
  await page.getByRole("button", { name: /Run 1 config on dev/ }).click();
  await expect(page.getByText("Benchmark queued")).toBeVisible();
  await expect(page.getByText(/B0:(queued|running)/)).toBeVisible();
  await expect(page.getByText(/B0:(queued|running)/)).toBeHidden({ timeout: 170_000 });
  await page.getByRole("tab", { name: /All runs/ }).click();
  await expect(page.getByRole("table", { name: "benchmark-runs" })).toContainText("B0");
  await page.getByRole("tab", { name: "Compare" }).click();
  await expect(page.getByRole("img", { name: /Grouped bar chart/ })).toBeVisible();
});
