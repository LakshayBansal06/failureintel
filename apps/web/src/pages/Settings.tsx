import { Keyboard } from "lucide-react";
import { useSystemInfo } from "@/api/hooks";
import { Badge, Button, ErrorState, Panel, Segmented, Skeleton, Switch } from "@/components/ui/primitives";
import { fmtDate } from "@/lib/format";
import { prefersReducedMotion, useUi } from "@/store/ui";
import { webglSupported } from "@/three/CanvasHost";

export default function Settings() {
  const info = useSystemInfo();
  const theme = useUi((s) => s.theme);
  const setTheme = useUi((s) => s.setTheme);
  const perf = useUi((s) => s.perfMode);
  const setPerf = useUi((s) => s.setPerfMode);
  const setHelp = useUi((s) => s.setHelp);
  const user = useUi((s) => s.user);
  const llm = info.data?.llm as { provider?: string; model?: string; label?: string; offline?: boolean } | undefined;
  return (
    <div className="grid grid-cols-1 gap-3 p-3 xl:grid-cols-2">
      <Panel label="display" title="Interface" bodyClassName="space-y-4 p-4">
        <div className="flex items-center justify-between gap-4">
          <div>
            <p className="text-md text-bone">Theme</p>
            <p className="text-sm text-dim">Dark control-room or paper drafting theme. Shortcut: t</p>
          </div>
          <Segmented
            label="Theme"
            value={theme}
            onChange={setTheme}
            options={[
              { value: "dark", label: "Dark" },
              { value: "light", label: "Paper" },
            ]}
          />
        </div>
        <div className="flex items-center justify-between gap-4">
          <div>
            <p className="text-md text-bone">Performance mode</p>
            <p className="text-sm text-dim">
              Drops post-processing (bloom, depth of field), shadows and flow particles; renders at 1× pixel ratio.
              Shortcut: p
            </p>
          </div>
          <Switch id="perf" label="Performance mode" checked={perf} onChange={setPerf} />
        </div>
        <dl className="grid grid-cols-2 gap-2 text-sm">
          <div>
            <dt className="micro">webgl 2</dt>
            <dd className="text-bone">{webglSupported() ? "available" : "unavailable — 2D alternatives shown"}</dd>
          </div>
          <div>
            <dt className="micro">reduced motion</dt>
            <dd className="text-bone">
              {prefersReducedMotion() ? "on (camera drift and transitions disabled)" : "off"}
            </dd>
          </div>
        </dl>
        <Button icon={<Keyboard className="h-3.5 w-3.5" />} onClick={() => setHelp(true)}>
          Keyboard shortcuts
        </Button>
      </Panel>
      <Panel label="language model" title="LLM mode" bodyClassName="space-y-3 p-4">
        {info.isLoading ? (
          <Skeleton className="h-40" />
        ) : info.error ? (
          <ErrorState error={info.error} />
        ) : (
          <>
            <div className="flex items-center gap-2">
              <Badge tone={llm?.offline ? "cyan" : "amber"}>{llm?.label}</Badge>
              <span className="font-mono text-xs text-dim">{llm?.model}</span>
            </div>
            <p className="text-sm text-steel">
              {llm?.offline
                ? "No language model is called. Answers and reports are built extractively from retrieved, verified evidence with fixed templates. This needs no API key and no local model."
                : "Narratives are rephrased by the configured hosted model from verified claims only; claims are re-verified and the offline path is used on any error."}
            </p>
            <div className="rounded-xs border border-hairline bg-obsidian/40 p-3">
              <p className="micro mb-1">optional: free hosted model (Groq or Google Gemini)</p>
              <pre className="whitespace-pre-wrap font-mono text-xs text-steel">{`FI_LLM_PROVIDER=groq        # or: gemini
FI_LLM_API_KEY=<your free key>
# then: python scripts/tasks.py llm-check`}</pre>
              <p className="mt-1 text-xs text-dim">
                Set in the repository .env and restart the API. The model only rewrites claims that already passed
                verification; a narrative that adds any ID, number or failure mode not in those claims is discarded.
                Local Ollama is intentionally not wired in.
              </p>
            </div>
          </>
        )}
      </Panel>
      <Panel label="system" title="Runtime" bodyClassName="p-4">
        {info.data ? (
          <dl className="grid grid-cols-2 gap-3 text-sm">
            {[
              ["Profile", info.data.profile],
              ["Embedder", String((info.data.models as { embedder?: string }).embedder)],
              ["Reranker", String((info.data.models as { reranker?: string }).reranker)],
              ["OCR", info.data.ocr_available ? "RapidOCR (ONNX)" : "unavailable"],
              ["Index items", String((info.data.index as { items?: number }).items)],
              [
                "Graph",
                `${(info.data.graph as { nodes?: number }).nodes} nodes · ${(info.data.graph as { edges?: number }).edges} edges`,
              ],
              ["Data horizon", fmtDate(info.data.data_horizon)],
              [
                "Provenance",
                Object.entries(info.data.provenance_counts)
                  .map(([k, v]) => `${k} ${v}`)
                  .join(" · "),
              ],
            ].map(([k, v]) => (
              <div key={k}>
                <dt className="micro">{k}</dt>
                <dd className="break-words text-bone">{v}</dd>
              </div>
            ))}
          </dl>
        ) : (
          <Skeleton className="h-40" />
        )}
      </Panel>
      <Panel label="session" title="Account" bodyClassName="p-4 text-sm">
        <p className="text-bone">{user?.name}</p>
        <p className="font-mono text-xs text-dim">{user?.email}</p>
        <p className="mt-2 text-steel">
          Role <span className="text-amber">{user?.role}</span> · clearance {user?.clearance.join(", ")}
        </p>
        <p className="mt-2 font-mono text-2xs text-dim">permissions: {user?.permissions.join(", ")}</p>
      </Panel>
    </div>
  );
}
