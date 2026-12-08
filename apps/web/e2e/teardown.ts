import { execFileSync } from "node:child_process";
import * as path from "node:path";

/** After the E2E suite: hide the test incidents it filed so they never appear as plant history (scripts/clean_e2e.py). */
export default function teardown() {
  const root = path.resolve(process.cwd(), "../..");
  const py = path.join(root, ".venv", process.platform === "win32" ? "Scripts/python.exe" : "bin/python");
  execFileSync(py, ["-m", "scripts.clean_e2e"], { cwd: root, stdio: "inherit" });
}
