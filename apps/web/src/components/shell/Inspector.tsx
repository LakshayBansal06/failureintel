import { AnimatePresence, motion, useReducedMotion } from "framer-motion";
import { ArrowUpRight, X } from "lucide-react";
import { useNavigate } from "react-router-dom";
import { useAsset, useIncident } from "@/api/hooks";
import { cx, fmtDate, fmtDateTime, humanize } from "@/lib/format";
import { useUi, type Inspector } from "@/store/ui";
import { DocumentViewer } from "../DocumentViewer";
import {
  Badge,
  Button,
  ErrorState,
  IconButton,
  OutcomeBadge,
  ProvenanceBadge,
  SeverityBadge,
  Skeleton,
} from "../ui/primitives";

function Row({ k, v }: { k: string; v: React.ReactNode }) {
  return (
    <div className="grid grid-cols-[120px_1fr] gap-2 border-b border-hairline/50 py-1.5 last:border-0">
      <dt className="micro pt-0.5">{k}</dt>
      <dd className="min-w-0 text-sm text-bone">{v}</dd>
    </div>
  );
}

function AssetPane({ id }: { id: string }) {
  const q = useAsset(id);
  const nav = useNavigate();
  if (q.isLoading) return <Skeleton className="h-60" />;
  if (q.error) return <ErrorState error={q.error} />;
  const { asset, configuration, risk, sensor_files } = q.data!;
  return (
    <div className="space-y-3">
      <div>
        <p className="font-mono text-xs text-amber">{asset.asset_id}</p>
        <p className="font-display text-2xl font-semibold uppercase">{asset.name}</p>
        <div className="mt-1 flex gap-1.5">
          <Badge>{asset.asset_type}</Badge>
          <Badge>crit {asset.criticality}</Badge>
          <ProvenanceBadge value={asset.provenance} />
        </div>
      </div>
      <dl>
        <Row k="Model" v={`${asset.manufacturer} ${asset.model}`} />
        <Row k="Line" v={asset.line_id} />
        <Row
          k="Rated"
          v={
            <span className="tnum">
              {asset.rated_speed_rpm} rpm · {asset.rated_power_kw} kW
            </span>
          }
        />
        <Row k="Commissioned" v={fmtDate(asset.commissioned_at)} />
        <Row
          k="Risk index"
          v={
            risk ? (
              <span className="tnum">
                {String(risk.risk_index)} · {String(risk.status)}
              </span>
            ) : (
              "—"
            )
          }
        />
        <Row k="Sensor data" v={sensor_files.length ? `${sensor_files.length} run(s)` : "none"} />
      </dl>
      <div>
        <p className="micro mb-1">installed configuration (now)</p>
        {configuration.map((c) => (
          <p key={c.component_id} className="font-mono text-xs text-steel">
            {c.component_id} <span className="text-dim">{c.part_number}</span>
          </p>
        ))}
      </div>
      <Button
        size="sm"
        icon={<ArrowUpRight className="h-3.5 w-3.5" />}
        onClick={() => nav(`/assets?asset=${asset.asset_id}`)}
      >
        Open in Asset Explorer
      </Button>
    </div>
  );
}

function IncidentPane({ id }: { id: string }) {
  const q = useIncident(id);
  const nav = useNavigate();
  const inspect = useUi((s) => s.inspect);
  if (q.isLoading) return <Skeleton className="h-60" />;
  if (q.error) return <ErrorState error={q.error} />;
  const { incident: i, asset, hypotheses, interventions, documents, contradictions } = q.data!;
  return (
    <div className="space-y-3">
      <div>
        <p className="font-mono text-xs text-amber">{i.incident_id}</p>
        <p className="text-md font-medium text-bone">{i.title}</p>
        <div className="mt-1 flex flex-wrap items-center gap-1.5">
          <SeverityBadge value={i.severity} />
          <Badge>{i.status}</Badge>
          <ProvenanceBadge value={i.provenance} />
          {!i.retrievable && <Badge tone="ochre">pending review · not retrievable</Badge>}
        </div>
      </div>
      <p className="text-sm text-steel">{i.description}</p>
      <dl>
        <Row
          k="Asset"
          v={
            <button
              className="text-amber hover:underline"
              onClick={() => inspect({ kind: "asset", id: asset.asset_id })}
            >
              {asset.asset_id} {asset.name}
            </button>
          }
        />
        <Row k="Observed" v={fmtDateTime(i.observed_at)} />
        <Row k="Component" v={<span className="font-mono text-xs">{i.component_id ?? "—"}</span>} />
        <Row k="Symptoms" v={i.symptoms.map(humanize).join(", ")} />
        {i.recurrence_of && (
          <Row
            k="Recurrence of"
            v={
              <button
                className="font-mono text-amber hover:underline"
                onClick={() => inspect({ kind: "incident", id: i.recurrence_of! })}
              >
                {i.recurrence_of}
              </button>
            }
          />
        )}
      </dl>
      <div>
        <p className="micro mb-1">cause assessment</p>
        {hypotheses.length === 0 && <p className="text-sm text-dim">No cause recorded.</p>}
        {hypotheses.map((h) => (
          <p key={String(h.hypothesis_id)} className="text-sm">
            <span
              className={cx(
                "font-mono text-2xs uppercase",
                h.status === "confirmed"
                  ? "text-moss"
                  : h.status === "ruled_out"
                    ? "text-dim line-through"
                    : "text-ochre",
              )}
            >
              {String(h.status)}
            </span>{" "}
            <span className="text-bone">{String(h.cause_text)}</span>
          </p>
        ))}
      </div>
      <div>
        <p className="micro mb-1">interventions & verified outcomes</p>
        {interventions.length === 0 && <p className="text-sm text-dim">No intervention recorded.</p>}
        {interventions.map((iv) => {
          const o = iv.outcome as { label: string; window_days: number; verification_source: string } | null;
          return (
            <div key={String(iv.intervention_id)} className="mb-1.5 border-l border-hairline pl-2">
              <p className="text-sm text-bone">{String(iv.action)}</p>
              <p className="font-mono text-2xs text-dim">
                {String(iv.intervention_id)} · {fmtDate(String(iv.performed_at))} ·{" "}
                {String(iv.work_order_ref || "no WO")}
              </p>
              {o ? (
                <p className="mt-0.5 flex items-center gap-2">
                  <OutcomeBadge value={o.label} />
                  <span className="font-mono text-2xs text-dim">
                    {o.window_days} d window · {o.verification_source}
                  </span>
                </p>
              ) : (
                <p className="font-mono text-2xs text-dim">outcome not yet recorded</p>
              )}
            </div>
          );
        })}
      </div>
      {contradictions.length > 0 && (
        <div className="rounded-xs border border-vermilion/50 p-2">
          <p className="micro text-vermilion">conflicting records</p>
          {contradictions.map((c) => (
            <p key={String(c.contradiction_id)} className="text-sm text-steel">
              {String(c.source_a)}: <span className="text-bone">{String(c.value_a)}</span> vs {String(c.source_b)}:{" "}
              <span className="text-bone">{String(c.value_b)}</span>
            </p>
          ))}
        </div>
      )}
      <div>
        <p className="micro mb-1">documents ({documents.length})</p>
        {documents.map((d) => (
          <button
            key={String(d.document_id)}
            onClick={() => inspect({ kind: "document", id: String(d.document_id) })}
            className="block w-full truncate text-left text-sm text-steel hover:text-amber"
          >
            <span className="font-mono text-xs text-dim">{String(d.document_id)}</span> {String(d.title)}
          </button>
        ))}
      </div>
      <div className="flex gap-2">
        <Button size="sm" variant="primary" onClick={() => nav(`/investigations?incident=${i.incident_id}`)}>
          Investigate
        </Button>
        <Button size="sm" onClick={() => nav(`/memory?similar=${i.incident_id}`)}>
          Similar cases
        </Button>
      </div>
    </div>
  );
}

function body(i: NonNullable<Inspector>) {
  switch (i.kind) {
    case "asset":
      return <AssetPane id={i.id} />;
    case "incident":
      return <IncidentPane id={i.id} />;
    case "document":
      return <DocumentViewer documentId={i.id} chunkId={i.chunkId} compact />;
    case "component":
      return <AssetPane id={i.assetId} />;
    case "graph-node":
      return (
        <dl>
          {Object.entries(i.data)
            .filter(([k]) => !["x", "y", "z", "vx", "vy", "vz", "index"].includes(k))
            .map(([k, v]) => (
              <Row
                key={k}
                k={humanize(k)}
                v={
                  <span className="break-words font-mono text-xs">
                    {typeof v === "object" ? JSON.stringify(v) : String(v ?? "—")}
                  </span>
                }
              />
            ))}
        </dl>
      );
  }
}

export function InspectorDrawer() {
  const ins = useUi((s) => s.inspector);
  const inspect = useUi((s) => s.inspect);
  const reduce = useReducedMotion();
  return (
    <AnimatePresence>
      {ins && (
        <motion.aside
          key="inspector"
          aria-label="Inspector"
          initial={reduce ? false : { x: 40, opacity: 0 }}
          animate={{ x: 0, opacity: 1 }}
          exit={reduce ? undefined : { x: 40, opacity: 0 }}
          transition={{ duration: 0.2, ease: [0.22, 0.61, 0.36, 1] }}
          className="flex w-[400px] shrink-0 flex-col border-l border-hairline bg-graphite"
        >
          <header className="flex h-10 items-center gap-2 border-b border-hairline px-3">
            <span className="micro">inspector · {ins.kind.replace("-", " ")}</span>
            <IconButton label="Close inspector (Esc)" className="ml-auto" onClick={() => inspect(null)}>
              <X />
            </IconButton>
          </header>
          <div className="min-h-0 flex-1 overflow-auto p-3">{body(ins)}</div>
        </motion.aside>
      )}
    </AnimatePresence>
  );
}
