import * as fs from "node:fs";
import * as path from "node:path";
import { expect, test, type Page } from "@playwright/test";

/** Silent product walkthrough with on-screen captions. Read-only: nothing is created or changed. */
const OUT = path.resolve(process.cwd(), "../../docs/media");

async function caption(page: Page, text: string, ms = 3500) {
  await page.evaluate((t) => {
    let el = document.getElementById("demo-caption");
    if (!el) {
      el = document.createElement("div");
      el.id = "demo-caption";
      el.setAttribute(
        "style",
        "position:fixed;left:50%;bottom:28px;transform:translateX(-50%);z-index:99999;max-width:1100px;" +
          "padding:12px 20px;border-radius:10px;background:rgba(8,10,14,.88);color:#f3f4f6;" +
          "font:500 20px/1.35 system-ui,sans-serif;box-shadow:0 8px 30px rgba(0,0,0,.45);pointer-events:none;text-align:center",
      );
      document.body.appendChild(el);
    }
    el.textContent = t;
  }, text);
  await page.waitForTimeout(ms);
}

async function ask(page: Page, question: string, wait = 6500) {
  await page.getByLabel("Question").fill(question);
  await page.getByRole("button", { name: "Ask", exact: true }).click();
  await expect(page.getByText(/^(answer|abstained)$/).first()).toBeVisible({ timeout: 60_000 });
  await page.waitForTimeout(wait);
}

test("walkthrough", async ({ page }) => {
  await page.goto("/");
  await caption(page, "FAILUREINTEL: evidence-grounded failure intelligence for bearings and rotating machinery", 3000);
  await page.getByRole("listitem").filter({ hasText: "engineer" }).click();
  await page.getByLabel("Password").fill("failureintel-demo");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("heading", { name: "Overview" })).toBeVisible();
  await caption(page, "Fleet overview: live 3D machine view, sensor history you can scrub through time", 5000);
  await page.getByRole("button", { name: "Play through time" }).click();
  await page.waitForTimeout(4000);
  await page.getByRole("button", { name: "Pause playback" }).click();

  await page.goto("/memory");
  await page.getByRole("radio", { name: "Ask" }).click();
  await caption(
    page,
    "Ask the failure memory in plain English. Every sentence is checked against cited records.",
    3000,
  );
  // each caption is set just before its question, so it describes the answer on screen
  await caption(
    page,
    "Machine history: dated incidents, confirmed causes, actions and outcomes, each with a citation",
    300,
  );
  await ask(page, "Give me the timeline for GBX-113, from first problem to latest fix.", 7000);
  await caption(page, "Fleet comparisons are counted from the records, not guessed", 300);
  await ask(page, "Which is worse for bearing failures, the pumps or the fans?", 6500);
  await caption(page, "It refuses when the records can't answer: unknown machine...", 300);
  await ask(page, "Is PMP-999 due for a bearing change?", 4500);
  await caption(page, "...or facts the records don't hold, such as costs, warranty, forecasts", 300);
  await ask(page, "What did we spend on bearings for the pumps last quarter?", 4500);

  await page.goto("/sensors");
  await caption(page, "Sensors: spectrum, envelope and model views for each monitored machine", 2500);
  await page.getByRole("list", { name: "Monitored assets" }).getByRole("button").nth(2).click();
  await page.waitForTimeout(2500);
  for (const t of ["Envelope", "Model"]) {
    await page.getByRole("tab", { name: t }).click();
    await page.waitForTimeout(2500);
  }
  await caption(
    page,
    "Models trained only on simulated runs, then tested on real NASA IMS and CWRU bearing data",
    4500,
  );

  await page.goto("/graph");
  await caption(page, "Knowledge graph: machines, components, incidents and failure modes over time", 8000);

  await page.goto("/benchmark");
  await caption(page, "Benchmark: 6 retrieval configurations compared on held-out and reworded questions", 6000);
  await caption(
    page,
    "Results, limitations and the independent question test are in docs/. Decision support only.",
    4000,
  );

  fs.mkdirSync(OUT, { recursive: true });
});

test.afterEach(async ({ page }, info) => {
  await page.close();
  const v = page.video();
  if (v) await v.saveAs(path.join(OUT, "failureintel-demo.webm"));
  void info;
});
