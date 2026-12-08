import { AlertTriangle, ChevronDown } from "lucide-react";
import { useState } from "react";
import type { SearchResult } from "@/api/types";
import { cx, fmtDate, humanize } from "@/lib/format";
import { useUi } from "@/store/ui";
import { Badge, EmptyState, OutcomeBadge, ProvenanceBadge, Tip } from "./ui/primitives";

const FEATURE_LABEL: Record<string, string> = {
  sem: "semantic",
  lex: "lexical (BM25)",
  rerank: "cross-encoder",
  asset: "equipment",
  comp: "component",
  time: "temporal / config",
  context: "symptoms & context",
  graph: "graph relation",
  outcome: "outcome relevance",
  evidence: "evidence quality",
};
const KIND_TONE = { chunk: "neutral", case: "amber", intervention: "cyan", outcome: "moss" } as const;

function Contributions({ c }: { c: Record<string, number> }) {
  const entries = Object.entries(c).sort((a, b) => b[1] - a[1]);
  const max = Math.max(...entries.map((e) => e[1]), 0.0001);
  return (
    <div className="grid grid-cols-[120px_1fr_44px] items-center gap-x-2 gap-y-0.5">
      {entries.map(([k, v]) => (
        <div key={k} className="contents">
          <span className="font-mono text-2xs text-dim">{FEATURE_LABEL[k] ?? k}</span>
          <span className="h-[5px] bg-hairline">
            <span className="block h-full bg-amber/80" style={{ width: `${(v / max) * 100}%` }} />
          </span>
          <span className="text-right font-mono text-2xs text-steel tnum">{v.toFixed(3)}</span>
        </div>
      ))}
    </div>
  );
}

export function ResultCard({ r }: { r: SearchResult }) {
  const inspect = useUi((s) => s.inspect);
  const [open, setOpen] = useState(false);
  const e = r.explanation;
  const openSource = () => {
    if (r.kind === "chunk" && r.document_id) inspect({ kind: "document", id: r.document_id, chunkId: r.item_id });
    else if (r.incident_refs[0]) inspect({ kind: "incident", id: r.incident_refs[0] });
  };
  return (
    <article className="border-b border-hairline/70 px-3 py-2.5" aria-label={`Result ${r.rank}: ${r.item_id}`}>
      <div className="flex flex-wrap items-center gap-1.5">
        <span className="w-5 font-mono text-2xs text-dim">{String(r.rank).padStart(2, "0")}</span>
        <Badge tone={KIND_TONE[r.kind]}>{r.kind === "chunk" ? humanize(r.doc_type ?? "document") : r.kind}</Badge>
        <button onClick={openSource} className="font-mono text-xs text-amber hover:underline">
          {r.kind === "chunk" ? `${r.document_id} · p${r.locator?.page_no}` : r.item_id}
        </button>
        {r.incident_refs.map((i) => (
          <button
            key={i}
            onClick={() => inspect({ kind: "incident", id: i })}
            className="font-mono text-2xs text-steel hover:text-amber"
          >
            {i}
          </button>
        ))}
        <ProvenanceBadge value={r.provenance} />
        {r.injection_suspect && (
          <Tip content="Text in this span resembles instructions to an AI. It is treated as data only.">
            <span>
              <Badge tone="vermilion">
                <AlertTriangle className="h-3 w-3" aria-hidden /> untrusted text
              </Badge>
            </span>
          </Tip>
        )}
        <span className="ml-auto font-mono text-2xs text-dim">known {fmtDate(r.available_at)}</span>
        <span className="font-mono text-xs text-bone tnum">{r.score.toFixed(3)}</span>
      </div>
      <p className="mt-1 line-clamp-3 text-sm text-steel">{r.text}</p>
      <div className="mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs">
        {e.outcome && <OutcomeBadge value={e.outcome.label} />}
        {e.outcome && (
          <span className="font-mono text-2xs text-dim">
            {e.outcome.window_days} d window · {e.outcome.verification_source}
          </span>
        )}
        {e.confirmed_cause && (
          <span className="text-steel">
            confirmed cause <span className="text-bone">{e.confirmed_cause}</span>
          </span>
        )}
        {e.matched_symptoms.length > 0 && <span className="text-steel">symptoms: {e.matched_symptoms.join(", ")}</span>}
      </div>
      <button
        onClick={() => setOpen(!open)}
        aria-expanded={open}
        className="mt-1.5 inline-flex items-center gap-1 font-mono text-2xs text-dim hover:text-bone"
      >
        <ChevronDown className={cx("h-3 w-3 transition-transform", open && "rotate-180")} aria-hidden /> why retrieved
      </button>
      {open && (
        <div className="mt-1.5 grid gap-3 rounded-xs border border-hairline bg-obsidian/40 p-2 md:grid-cols-2">
          <ul className="space-y-0.5 text-xs text-steel">
            {e.why.map((w) => (
              <li key={w}>· {w}</li>
            ))}
            {e.matched_asset_type.length > 0 && <li>· matched asset type: {e.matched_asset_type.join(", ")}</li>}
            {e.matched_component && <li>· matched component: {humanize(e.matched_component)}</li>}
          </ul>
          <Contributions c={e.contributions} />
        </div>
      )}
    </article>
  );
}

export function ResultList({ results, empty = "No evidence retrieved" }: { results: SearchResult[]; empty?: string }) {
  if (!results.length)
    return <EmptyState title={empty} body="Nothing visible to your access level matched before the query time." />;
  return (
    <div role="list" aria-label="Retrieved evidence">
      {results.map((r) => (
        <div role="listitem" key={r.item_id}>
          <ResultCard r={r} />
        </div>
      ))}
    </div>
  );
}
