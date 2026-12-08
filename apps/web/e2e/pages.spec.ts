import AxeBuilder from "@axe-core/playwright";
import * as fs from "node:fs";
import * as path from "node:path";
import { expect, loginAs, test } from "./fixtures";
import type { Page } from "@playwright/test";

/** Inventory-driven interaction tests (docs/ui_inventory.md), axe checks, screenshots and fps probes. */
const SHOTS = path.resolve(process.cwd(), "../../docs/screenshots");
const FPS_OUT = path.resolve(process.cwd(), "../../docs/verification");
fs.mkdirSync(SHOTS, { recursive: true });
fs.mkdirSync(FPS_OUT, { recursive: true });

async function axe(page: Page, name: string) {
  const r = await new AxeBuilder({ page }).disableRules(["region"]).analyze();
  const bad = r.violations.filter((v) => v.impact === "serious" || v.impact === "critical");
  fs.writeFileSync(
    path.join(FPS_OUT, `axe-${name}.json`),
    JSON.stringify(
      r.violations.map((v) => ({ id: v.id, impact: v.impact, nodes: v.nodes.length })),
      null,
      1,
    ),
  );
  expect(bad.map((v) => `${v.id} (${v.impact}) ×${v.nodes.length}: ${v.nodes[0]?.target}`)).toEqual([]);
}

test("overview: KPIs, hero scrubber, part card, asset select, ranking → inspector", async ({ page }) => {
  await loginAs(page, "engineer");
  await page.goto("/");
  await expect(page.getByRole("region", { name: "Fleet KPIs" })).toContainText("assets");
  const scrub = page.getByRole("slider", { name: "Time through sensor history" });
  await expect(scrub).toBeVisible();
  await scrub.focus();
  await page.keyboard.press("Home");
  await expect(page.getByText(/rms accel\./)).toBeVisible();
  await page.getByRole("button", { name: "Play through time" }).click();
  await page.getByRole("button", { name: "Pause playback" }).click();
  await page.getByRole("combobox", { name: "Monitored asset" }).click();
  await page.getByRole("option").nth(1).click();
  await page.locator("ol li button").first().click();
  await expect(page.getByRole("complementary", { name: "Inspector" })).toBeVisible();
  await page.keyboard.press("Escape");
  await page.getByRole("button", { name: "Export PNG" }).first().click();
  await axe(page, "overview");
});

test("shell: command palette, help overlay, theme, perf mode, rail, shortcuts", async ({ page }) => {
  await loginAs(page, "engineer");
  await page.goto("/");
  await page.keyboard.press("Control+k");
  const pal = page.getByRole("dialog", { name: "Command palette" });
  await expect(pal).toBeVisible();
  await page.keyboard.type("PMP-314");
  await pal
    .getByRole("option", { name: /^\s*PMP-314/ })
    .first()
    .click();
  await expect(page).toHaveURL(/\/assets\?asset=PMP-314/);
  await page.keyboard.press("?");
  await expect(page.getByRole("dialog", { name: "Keyboard shortcuts" })).toBeVisible();
  await page.getByRole("button", { name: "Close dialog" }).click();
  await page.getByRole("button", { name: /Switch to paper theme/ }).click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "light");
  await page.keyboard.press("t");
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await page.getByRole("button", { name: /Performance mode off/ }).click();
  await expect(page.getByRole("button", { name: /Performance mode on/ })).toBeVisible();
  await page.keyboard.press("p");
  await page.getByRole("button", { name: /Collapse navigation/ }).click();
  await page.getByRole("button", { name: /Expand navigation/ }).click();
  await page.keyboard.press("g");
  await page.keyboard.press("m");
  await expect(page).toHaveURL(/\/memory/);
  await page.getByRole("button", { name: /Account menu/ }).click();
  await expect(page.getByRole("menuitem", { name: "Sign out" })).toBeVisible();
  await page.keyboard.press("Escape");
});

test("assets: tree, presets, explode, tabs, component table, timeline incident", async ({ page }) => {
  await loginAs(page, "engineer");
  await page.goto("/assets?asset=MTR-105");
  await page.getByLabel("Filter assets").fill("PMP-2");
  await page.getByRole("treeitem", { name: /PMP-206/ }).click();
  await expect(page).toHaveURL(/asset=PMP-206/);
  for (const p of ["Front", "Section", "Iso"]) await page.getByRole("radio", { name: p }).click();
  await page.getByRole("button", { name: "Explode", exact: true }).click();
  await expect(page.getByRole("button", { name: "Collapse", exact: true })).toBeVisible();
  await page.getByRole("tab", { name: /Component table/ }).click();
  await page
    .getByRole("table", { name: /components-PMP-206/ })
    .getByRole("row")
    .nth(1)
    .click();
  await expect(page.getByText("versions (valid_from → valid_to)")).toBeVisible();
  await page.getByRole("tab", { name: /Asset history/ }).click();
  await page.getByRole("button", { name: "Export CSV" }).click();
  await page.getByRole("tab", { name: "Configuration history" }).click();
  await page
    .getByRole("button", { name: /^Incident INC-/ })
    .first()
    .click();
  await expect(page.getByRole("complementary", { name: "Inspector" })).toBeVisible();
  await axe(page, "assets");
});

test("graph: filters, search fly-to, path finder, 2D and table views, time scrubber", async ({ page }) => {
  await loginAs(page, "admin");
  await page.goto("/graph");
  await expect(page.getByText(/of \d+ nodes/)).toBeVisible();
  await expect(page.getByText(/Computing layout/)).toBeHidden({ timeout: 60_000 });
  await page.getByText("Document", { exact: true }).click();
  await page.getByRole("radio", { name: "Synth." }).click();
  await page.getByRole("radio", { name: "All" }).click();
  await page.getByRole("textbox", { name: "Find node" }).fill("FM-ORD");
  await page.getByRole("button", { name: "Find node" }).click();
  await expect(page.getByText("FM-ORD", { exact: true }).first()).toBeVisible();
  await page.getByRole("radio", { name: "Table" }).click();
  await page.getByRole("table", { name: "graph-nodes" }).getByPlaceholder("Filter rows…");
  await page.getByPlaceholder("Filter rows…").fill("PMP-314");
  await page.getByRole("row", { name: /PMP-314 Asset/ }).click();
  await page.keyboard.press("Escape");
  await page.getByRole("radio", { name: "2D" }).click();
  await expect(page.getByLabel(/2D projection/)).toBeVisible();
  await page.getByRole("radio", { name: "3D" }).click();
  const r = await page.request.get("http://127.0.0.1:8000/api/v1/graph/path?a=PMP-314&b=FM-ORD", {
    headers: {
      Authorization: `Bearer ${JSON.parse((await page.evaluate(() => localStorage.getItem("failureintel-ui")))!).state.token}`,
    },
  });
  expect((await r.json()).path.length).toBeGreaterThan(1);
  const s = page.getByRole("slider", { name: "Graph as of" });
  await s.focus();
  await page.keyboard.press("Home");
  await page.keyboard.press("End");
  await axe(page, "graph");
});

test("sensors: asset list, band toggle, tabs, events, similar cases", async ({ page }) => {
  await loginAs(page, "engineer");
  await page.goto("/sensors");
  await page.getByRole("list", { name: "Monitored assets" }).getByRole("button").nth(2).click();
  await page.getByRole("radio", { name: "0–4 kHz" }).click();
  await page.getByRole("radio", { name: "0–1 kHz" }).click();
  for (const t of ["Envelope", "Model", "Spectrum"]) await page.getByRole("tab", { name: t }).click();
  await page.getByRole("tab", { name: /Events/ }).click();
  await page.getByRole("button", { name: "For this window" }).click();
  await expect(page.getByRole("list", { name: "Retrieved evidence" })).toBeVisible({ timeout: 60_000 });
  await page.getByRole("button", { name: "why retrieved" }).first().click();
  await expect(page.getByText(/cross-encoder|semantic/).first()).toBeVisible();
  await axe(page, "sensors");
});

test("memory: filters, timeline, ledger, search and ask modes", async ({ page }) => {
  await loginAs(page, "engineer");
  await page.goto("/memory");
  await page.getByRole("combobox", { name: "Outcome" }).click();
  await page.getByRole("option", { name: "Recurrence" }).click();
  await expect(page.getByText(/incidents · shape = outcome/)).toBeVisible();
  await page.getByRole("combobox", { name: "Outcome" }).click();
  await page.getByRole("option", { name: "All" }).click();
  await page.getByRole("radio", { name: "Ask" }).click();
  await page.getByRole("button", { name: /Can the cause of INC-0016/ }).click();
  await page.getByRole("button", { name: "Ask", exact: true }).click();
  await expect(page.getByText(/^(answer|abstained)$/)).toBeVisible({ timeout: 60_000 });
  await page.getByRole("radio", { name: "Search" }).click();
  await page.getByLabel("Question").fill("outer race defect on pump bearing");
  await page.getByRole("button", { name: "Search", exact: true }).click();
  await expect(page.getByRole("list", { name: "Retrieved evidence" })).toBeVisible({ timeout: 60_000 });
  await page.getByRole("table", { name: "incidents" }).getByRole("row").nth(1).click();
  await expect(page.getByRole("complementary", { name: "Inspector" })).toBeVisible();
  await axe(page, "memory");
});

test("evidence: documents, spans/entities, claims, contradictions, audit filters (manager)", async ({ page }) => {
  await loginAs(page, "manager");
  await page.goto("/evidence");
  await page.getByRole("table", { name: "documents" }).getByRole("row").nth(1).click();
  await page.getByRole("radio", { name: "Entities" }).click();
  await page.getByRole("radio", { name: "Citable spans" }).click();
  await page.getByRole("tab", { name: /Claim verification/ }).click();
  await page.getByRole("tab", { name: /Contradictions/ }).click();
  await expect(page.getByRole("table", { name: "contradictions" })).toBeVisible();
  await page.getByRole("tab", { name: "Audit log" }).click();
  await page.getByLabel("Action prefix").fill("auth");
  await expect(page.getByRole("table", { name: "audit-events" })).toContainText("auth.login");
  await axe(page, "evidence");
});

test("ingestion: upload document + duplicate, entity review queue (reliability)", async ({ page }) => {
  await loginAs(page, "reliability");
  await page.goto("/ingestion");
  const body = `Inspection note ${Date.now()}: PMP-206 DE bearing outer race spall confirmed; replaced bearing.`;
  const chooser = page.getByLabel("Choose file to upload");
  await chooser.setInputFiles({ name: "note.txt", mimeType: "text/plain", buffer: Buffer.from(body) });
  await expect(page.getByText("Upload accepted: note.txt")).toBeVisible();
  await expect(page.getByText(/note\.txt/).first()).toBeVisible();
  await expect(page.locator("text=succeeded").first()).toBeVisible({ timeout: 60_000 });
  await chooser.setInputFiles({ name: "again.txt", mimeType: "text/plain", buffer: Buffer.from(body) });
  await expect(page.locator("text=duplicate").first()).toBeVisible({ timeout: 60_000 });
  await page.getByRole("radio", { name: "Sensor CSV" }).click();
  await expect(page.getByRole("link", { name: /sample sensor CSV/ })).toBeVisible();
  await page.getByRole("radio", { name: "Document" }).click();
  const accept = page.getByRole("button", { name: /^Accept / }).first();
  if (await accept.isVisible()) await accept.click();
  await page.getByRole("radio", { name: "Accepted" }).click();
  await axe(page, "ingestion");
});

test("benchmark, settings, design pages render with controls", async ({ page }) => {
  await loginAs(page, "admin");
  await page.goto("/benchmark");
  await page.getByRole("radio", { name: /Held-out test/ }).click();
  await page.getByRole("radio", { name: /^Dev/ }).click();
  const tabs = page.getByRole("tab");
  if ((await tabs.count()) > 0) {
    await page.getByRole("tab", { name: /Questions/ }).click();
    await page.getByRole("tab", { name: "Model versions" }).click();
  }
  await axe(page, "benchmark");
  await page.goto("/settings");
  await page.getByRole("switch", { name: "Performance mode" }).click();
  await page.getByRole("switch", { name: "Performance mode" }).click();
  await page.getByRole("radio", { name: "Paper" }).click();
  await page.getByRole("radio", { name: "Dark" }).click();
  await page.getByRole("button", { name: "Keyboard shortcuts" }).click();
  await page.keyboard.press("Escape");
  await axe(page, "settings");
  await page.goto("/design");
  await page.getByRole("button", { name: "Primary", exact: true }).click();
  await expect(page.getByText("Primary action")).toBeVisible();
  await axe(page, "design");
});

test("rbac in the UI: engineer has no audit tab and no benchmark run button", async ({ page }) => {
  await loginAs(page, "engineer");
  await page.goto("/evidence");
  await expect(page.getByRole("tab", { name: "Audit log" })).toHaveCount(0);
  await page.goto("/benchmark");
  await expect(page.getByRole("button", { name: /^Run / })).toHaveCount(0);
});

/* ---------------------------------------------------------------- screenshots + fps */
const PAGES = [
  "/",
  "/assets?asset=PMP-314",
  "/graph",
  "/sensors",
  "/investigations",
  "/memory",
  "/evidence",
  "/benchmark",
  "/ingestion",
  "/settings",
  "/design",
];
const SCENES: Record<string, string> = {
  "/": "living-bearing",
  "/assets?asset=PMP-314": "asset-explorer",
  "/graph": "knowledge-graph",
  "/sensors": "sensor-waterfall",
  "/investigations": "evidence-constellation",
};

for (const mode of ["dark", "light", "perf"] as const) {
  test(`screenshots (${mode})`, async ({ page }) => {
    await loginAs(page, "admin", { theme: mode === "light" ? "light" : "dark", perfMode: mode === "perf" });
    const fps: Record<string, { median: number; min: number; samples: number[] }> = {};
    for (const p of PAGES) {
      await page.goto(p);
      await page.waitForLoadState("networkidle");
      await page.waitForTimeout(p === "/graph" ? 9000 : 5000);
      const name = (p === "/" ? "overview" : p.slice(1).split("?")[0]) + `-${mode}`;
      await page.screenshot({ path: path.join(SHOTS, `${name}.png`) });
      const scene = SCENES[p];
      if (scene && mode !== "light") {
        await page.evaluate((s) => window.__FI_FPS__ && (window.__FI_FPS__[s] = []), scene);
        await page.waitForTimeout(4200);
        const samples = await page.evaluate((s) => (window.__FI_FPS__?.[s] ?? []).slice(), scene);
        const sorted = [...samples].sort((a, b) => a - b);
        fps[scene] = { median: sorted[Math.floor(sorted.length / 2)] ?? 0, min: sorted[0] ?? 0, samples };
      }
    }
    if (mode !== "light") fs.writeFileSync(path.join(FPS_OUT, `fps-${mode}.json`), JSON.stringify(fps, null, 1));
  });
}

declare global {
  interface Window {
    __FI_FPS__?: Record<string, number[]>;
  }
}
