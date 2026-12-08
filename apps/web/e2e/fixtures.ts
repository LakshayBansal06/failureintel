import { test as base, expect, type Page } from "@playwright/test";

/**
 * Every test fails on any console error, console warning, failed network request or unhandled rejection.
 * Aborted requests caused by navigation (net::ERR_ABORTED) are not failures.
 */
export const test = base.extend<{ guard: { problems: string[] } }>({
  guard: [
    async ({ page }, use) => {
      const problems: string[] = [];
      page.on("console", (m) => {
        if (m.type() === "error" || m.type() === "warning") problems.push(`console.${m.type()}: ${m.text()}`);
      });
      page.on("pageerror", (e) => problems.push(`pageerror: ${e.message}`));
      page.on("requestfailed", (r) => {
        const f = r.failure()?.errorText ?? "";
        if (!/ERR_ABORTED|NS_BINDING_ABORTED/.test(f)) problems.push(`requestfailed: ${r.method()} ${r.url()} ${f}`);
      });
      page.on("response", (r) => {
        if (r.status() >= 500) problems.push(`http ${r.status()}: ${r.url()}`);
      });
      await page.addInitScript(() => {
        window.addEventListener("unhandledrejection", (e: PromiseRejectionEvent) =>
          console.error(`unhandledrejection: ${String(e.reason)}`),
        );
      });
      await use({ problems });
      expect(problems, problems.join("\n")).toEqual([]);
    },
    { auto: true },
  ],
});
export { expect };

const tokens: Record<string, { token: string; user: unknown }> = {};

/** Fast login: fetch a token via the API and seed the persisted UI store before the app boots. */
export async function loginAs(
  page: Page,
  role: "engineer" | "reliability" | "manager" | "admin",
  extra: Record<string, unknown> = {},
) {
  if (!tokens[role]) {
    const r = await page.request.post("http://127.0.0.1:8000/api/v1/auth/login", {
      data: { email: `${role}@failureintel.local`, password: "failureintel-demo" },
    });
    expect(r.ok()).toBeTruthy();
    const j = await r.json();
    tokens[role] = { token: j.access_token, user: j.user };
  }
  const state = {
    state: { theme: "dark", perfMode: false, railOpen: true, focusAsset: null, ...tokens[role], ...extra },
    version: 0,
  };
  await page.addInitScript((s) => localStorage.setItem("failureintel-ui", s), JSON.stringify(state));
}

export async function api<T>(page: Page, role: string, path: string, body?: unknown): Promise<T> {
  const t =
    tokens[role]?.token ??
    (await page.evaluate(() => JSON.parse(localStorage.getItem("failureintel-ui") ?? "{}").state?.token as string));
  const r = body
    ? await page.request.post(`http://127.0.0.1:8000${path}`, { data: body, headers: { Authorization: `Bearer ${t}` } })
    : await page.request.get(`http://127.0.0.1:8000${path}`, { headers: { Authorization: `Bearer ${t}` } });
  expect(r.ok(), `${path} → ${r.status()}`).toBeTruthy();
  return r.json() as Promise<T>;
}
