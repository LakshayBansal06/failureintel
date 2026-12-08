import { zodResolver } from "@hookform/resolvers/zod";
import { AnimatePresence, motion, useReducedMotion } from "framer-motion";
import { AlertTriangle, Download, FileJson, Play, Plus, Scale } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { Controller, useForm } from "react-hook-form";
import { useSearchParams } from "react-router-dom";
import { z } from "zod";
import { api, downloadFile, unwrap } from "@/api/client";
import {
  qk,
  useAsset,
  useAssets,
  useEvidence,
  useIncidents,
  useInvalidate,
  useInvestigation,
  useInvestigations,
  useScenario,
  useVocab,
} from "@/api/hooks";
import type { EvidenceItem, Hypothesis, InvEvent, ScenarioResult } from "@/api/types";
import { Dialog, toast } from "@/components/ui/overlays";
import {
  Badge,
  Button,
  EmptyState,
  ErrorState,
  FieldLabel,
  Led,
  OutcomeBadge,
  Panel,
  ProvenanceBadge,
  Select,
  SeverityBadge,
  Skeleton,
  Tabs,
  TabPanel,
} from "@/components/ui/primitives";
import { cx, fmtDate, fmtDateTime, fmtPct, humanize } from "@/lib/format";
import { can, useUi } from "@/store/ui";
import { CanvasHost } from "@/three/CanvasHost";
import { ConstellationScene } from "@/three/Constellation";

const STATES = [
  "START",
  "CONTEXT",
  "SENSOR_ANALYSIS",
  "RETRIEVAL",
  "HYPOTHESIS",
  "EVIDENCE_CHECK",
  "NEED_MORE_DATA",
  "REPORT",
  "HUMAN_REVIEW",
  "LEARNING",
];

/* ------------------------------------------------------------------ live state ribbon (SSE) */
function useStream(invId: string | null, active: boolean) {
  const token = useUi((s) => s.token);
  const [events, setEvents] = useState<InvEvent[]>([]);
  const invalidate = useInvalidate();
  useEffect(() => {
    setEvents([]);
    if (!invId || !token) return;
    const es = new EventSource(`/api/v1/investigations/${invId}/stream?token=${encodeURIComponent(token)}`);
    es.addEventListener("state", (e) => {
      const ev = JSON.parse((e as MessageEvent).data) as InvEvent;
      setEvents((prev) => (prev.some((p) => p.seq === ev.seq) ? prev : [...prev, ev]));
    });
    es.addEventListener("done", () => {
      es.close();
      invalidate(qk.investigation(invId), qk.evidence(invId), qk.investigations);
    });
    es.onerror = () => es.close();
    return () => es.close();
  }, [invId, token, active]); // eslint-disable-line react-hooks/exhaustive-deps
  return events;
}

function Ribbon({ events }: { events: InvEvent[] }) {
  const reduce = useReducedMotion();
  const status = (s: string) => {
    const evs = events.filter((e) => e.state === s);
    if (!evs.length) return "idle";
    if (evs.some((e) => e.status === "failed")) return "failed";
    const last = evs[evs.length - 1];
    return last.status === "entered" ? "active" : "done";
  };
  const visits = (s: string) => events.filter((e) => e.state === s && e.status === "entered").length;
  return (
    <ol className="flex items-stretch gap-0.5 overflow-x-auto" aria-label="Investigation workflow states">
      {STATES.map((s, i) => {
        const st = status(s);
        return (
          <li key={s} className="min-w-[78px] flex-1" aria-current={st === "active" ? "step" : undefined}>
            <div
              className={cx(
                "relative h-14 overflow-hidden border px-2 py-1.5 transition-colors duration-200",
                st === "done" && "border-cyan/40 bg-cyan/[0.06]",
                st === "active" && "border-amber bg-amber/10",
                st === "failed" && "border-vermilion bg-vermilion/10",
                st === "idle" && "border-hairline bg-graphite",
              )}
            >
              {st === "active" && !reduce && (
                <motion.div
                  className="absolute inset-x-0 bottom-0 h-[2px] bg-amber"
                  initial={{ x: "-100%" }}
                  animate={{ x: "100%" }}
                  transition={{ repeat: Infinity, duration: 1.1, ease: "easeInOut" }}
                />
              )}
              <p className="font-mono text-2xs text-dim">{String(i + 1).padStart(2, "0")}</p>
              <p
                className={cx(
                  "truncate font-display text-sm font-semibold uppercase tracking-wide",
                  st === "idle" ? "text-dim" : "text-bone",
                )}
              >
                {s.replace("_", " ")}
              </p>
              <p className="font-mono text-2xs text-dim">
                {st === "done" ? "✓" : st === "active" ? "running" : st === "failed" ? "✕ failed" : "·"}
                {visits(s) > 1 ? ` ×${visits(s)}` : ""}
              </p>
            </div>
          </li>
        );
      })}
    </ol>
  );
}

/* ------------------------------------------------------------------ new incident form */
const incidentSchema = z.object({
  asset_id: z.string().min(1, "Choose an asset"),
  component_id: z.string().optional(),
  title: z.string().min(4, "At least 4 characters").max(200),
  description: z.string().min(10, "Describe what was observed (≥ 10 characters)").max(4000),
  observed_at: z.string().min(1, "Required"),
  symptoms: z.array(z.string()).min(1, "Pick at least one symptom"),
  severity: z.enum(["low", "medium", "high", "critical"]),
  load_pct: z.coerce.number().min(0).max(150).optional(),
});
type IncidentForm = z.infer<typeof incidentSchema>;

function NewIncident({
  open,
  onOpenChange,
  onCreated,
}: {
  open: boolean;
  onOpenChange: (v: boolean) => void;
  onCreated: (inv: string) => void;
}) {
  const assets = useAssets();
  const vocab = useVocab();
  const invalidate = useInvalidate();
  const { register, handleSubmit, control, watch, formState, reset } = useForm<IncidentForm>({
    resolver: zodResolver(incidentSchema),
    defaultValues: {
      asset_id: "",
      title: "",
      description: "",
      observed_at: new Date().toISOString().slice(0, 16),
      symptoms: [],
      severity: "medium",
    },
  });
  const assetId = watch("asset_id");
  const asset = useAsset(assetId || null);
  const submit = async (f: IncidentForm) => {
    try {
      const inc = await unwrap(
        api.POST("/api/v1/incidents", {
          body: {
            ...f,
            component_id: f.component_id || null,
            observed_at: new Date(f.observed_at).toISOString().slice(0, 19),
            load_pct: f.load_pct ?? null,
          },
        }),
      );
      const inv = await unwrap(api.POST("/api/v1/investigations", { body: { incident_id: inc.incident_id } }));
      toast.ok(
        `Incident ${inc.incident_id} created`,
        `Investigation ${inv.investigation_id} started. The incident stays out of retrieval until reviewed.`,
      );
      invalidate(qk.investigations, ["incidents"], qk.fleet);
      reset();
      onOpenChange(false);
      onCreated(inv.investigation_id);
    } catch (e) {
      toast.error("Could not create incident", (e as Error).message);
    }
  };
  const err = formState.errors;
  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      title="New incident"
      description="Recorded as user-uploaded data. It is investigated immediately but only becomes retrievable after human review."
      width={640}
    >
      <form onSubmit={handleSubmit(submit)} className="grid grid-cols-2 gap-3" noValidate>
        <div>
          <FieldLabel htmlFor="ni-asset">Asset</FieldLabel>
          <Controller
            control={control}
            name="asset_id"
            render={({ field }) => (
              <Select
                id="ni-asset"
                label="Asset"
                value={field.value}
                onChange={field.onChange}
                options={(assets.data ?? []).map((a) => ({ value: a.asset_id, label: `${a.asset_id} · ${a.name}` }))}
              />
            )}
          />
          {err.asset_id && <p className="mt-1 text-xs text-vermilion">{err.asset_id.message}</p>}
        </div>
        <div>
          <FieldLabel htmlFor="ni-comp" hint="optional">
            Component
          </FieldLabel>
          <Controller
            control={control}
            name="component_id"
            render={({ field }) => (
              <Select
                id="ni-comp"
                label="Component"
                value={field.value}
                onChange={field.onChange}
                options={(asset.data?.configuration ?? []).map((c) => ({
                  value: c.component_id,
                  label: `${humanize(c.component_type)} ${c.position} · ${c.part_number || c.component_id}`,
                }))}
              />
            )}
          />
        </div>
        <div className="col-span-2">
          <FieldLabel htmlFor="ni-title">Title</FieldLabel>
          <input
            id="ni-title"
            className="field"
            {...register("title")}
            placeholder="e.g. DE bearing grinding and rising temperature"
          />
          {err.title && <p className="mt-1 text-xs text-vermilion">{err.title.message}</p>}
        </div>
        <div className="col-span-2">
          <FieldLabel htmlFor="ni-desc">Observation</FieldLabel>
          <textarea
            id="ni-desc"
            rows={3}
            className="field h-auto py-1.5"
            {...register("description")}
            placeholder="What was seen, heard or measured; operating condition at the time."
          />
          {err.description && <p className="mt-1 text-xs text-vermilion">{err.description.message}</p>}
        </div>
        <div>
          <FieldLabel htmlFor="ni-time">Observed at (UTC)</FieldLabel>
          <input id="ni-time" type="datetime-local" className="field" {...register("observed_at")} />
        </div>
        <div className="grid grid-cols-2 gap-2">
          <div>
            <FieldLabel htmlFor="ni-sev">Severity</FieldLabel>
            <Controller
              control={control}
              name="severity"
              render={({ field }) => (
                <Select
                  id="ni-sev"
                  label="Severity"
                  value={field.value}
                  onChange={field.onChange}
                  options={["low", "medium", "high", "critical"].map((s) => ({ value: s, label: s }))}
                />
              )}
            />
          </div>
          <div>
            <FieldLabel htmlFor="ni-load">Load %</FieldLabel>
            <input id="ni-load" type="number" className="field" {...register("load_pct")} />
          </div>
        </div>
        <fieldset className="col-span-2">
          <legend className="label mb-1">Symptoms</legend>
          <Controller
            control={control}
            name="symptoms"
            render={({ field }) => (
              <div className="flex flex-wrap gap-1">
                {(vocab.data?.symptoms ?? []).map((s) => {
                  const on = field.value.includes(s.code);
                  return (
                    <button
                      key={s.code}
                      type="button"
                      aria-pressed={on}
                      onClick={() =>
                        field.onChange(on ? field.value.filter((x) => x !== s.code) : [...field.value, s.code])
                      }
                      className={cx(
                        "h-6 rounded-xs border px-2 text-xs transition-colors",
                        on ? "border-amber bg-amber/10 text-amber" : "border-hairline text-steel hover:border-slate",
                      )}
                    >
                      {s.label}
                    </button>
                  );
                })}
              </div>
            )}
          />
          {err.symptoms && <p className="mt-1 text-xs text-vermilion">{err.symptoms.message}</p>}
        </fieldset>
        <div className="col-span-2 flex justify-end gap-2 pt-1">
          <Button type="button" variant="ghost" onClick={() => onOpenChange(false)}>
            Cancel
          </Button>
          <Button
            type="submit"
            variant="primary"
            loading={formState.isSubmitting}
            icon={<Play className="h-3.5 w-3.5" />}
          >
            Create & investigate
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

/* ------------------------------------------------------------------ review form */
const reviewSchema = z.object({
  decision: z.enum(["accept", "edit", "reject"]),
  actual_failure_mode_id: z.string().optional(),
  actual_cause_text: z.string().max(2000).optional(),
  intervention_action: z.string().optional(),
  outcome_label: z.string().optional(),
  observation_window_days: z.coerce.number().int().min(1).max(730).optional(),
  verification_source: z.string().max(60).optional(),
  notes: z.string().max(4000).optional(),
});
type ReviewForm = z.infer<typeof reviewSchema>;

function ReviewPanel({ invId, top, done }: { invId: string; top?: Hypothesis; done: boolean }) {
  const vocab = useVocab();
  const invalidate = useInvalidate();
  const user = useUi((s) => s.user);
  const { register, handleSubmit, control, watch, formState } = useForm<ReviewForm>({
    resolver: zodResolver(reviewSchema),
    defaultValues: {
      decision: "accept",
      actual_failure_mode_id: top?.failure_mode_id,
      observation_window_days: 30,
      verification_source: "vibration survey",
    },
  });
  const [result, setResult] = useState<{ retrievable: boolean; incident_id: string } | null>(null);
  const decision = watch("decision");
  const submit = async (f: ReviewForm) => {
    try {
      const r = await unwrap(
        api.POST("/api/v1/investigations/{inv_id}/review", {
          params: { path: { inv_id: invId } },
          body: {
            decision: f.decision,
            actual_failure_mode_id: f.decision === "reject" ? null : f.actual_failure_mode_id || null,
            actual_cause_text: f.actual_cause_text ?? "",
            intervention_action: f.decision === "reject" ? null : f.intervention_action || null,
            outcome_label: (f.decision === "reject" ? null : f.outcome_label || null) as never,
            observation_window_days: f.observation_window_days ?? null,
            verification_source: f.verification_source ?? "",
            notes: f.notes ?? "",
          },
        }),
      );
      const res = r as unknown as { retrievable: boolean; incident_id: string };
      setResult(res);
      toast.ok(
        "Review recorded",
        res.retrievable
          ? `${res.incident_id} is now part of the failure memory.`
          : "Findings rejected; nothing written to memory.",
      );
      invalidate(qk.investigation(invId), qk.investigations, ["incidents"], qk.fleet);
    } catch (e) {
      toast.error("Review rejected by server", (e as Error).message);
    }
  };
  if (!can(user, "investigation:review"))
    return <EmptyState title="Read-only role" body="Your role cannot submit reviews." />;
  if (done && !result) return <p className="text-sm text-steel">This investigation has been reviewed.</p>;
  if (result)
    return (
      <div className="space-y-1 text-sm">
        <p className="text-bone">Review stored.</p>
        <p className="text-steel">
          {result.retrievable
            ? `Incident ${result.incident_id} and its verified outcome are now retrievable in search and investigations.`
            : "No memory update (rejected)."}
        </p>
      </div>
    );
  return (
    <form onSubmit={handleSubmit(submit)} className="space-y-2.5" noValidate>
      <div className="flex gap-1" role="radiogroup" aria-label="Decision">
        {(["accept", "edit", "reject"] as const).map((d) => (
          <label
            key={d}
            className={cx(
              "flex h-7 flex-1 cursor-pointer items-center justify-center rounded-xs border font-mono text-xs uppercase tracking-label",
              decision === d
                ? d === "reject"
                  ? "border-vermilion text-vermilion"
                  : "border-amber bg-amber/10 text-amber"
                : "border-hairline text-dim",
            )}
          >
            <input type="radio" value={d} {...register("decision")} className="sr-only" />
            {d}
          </label>
        ))}
      </div>
      {decision !== "reject" && (
        <>
          <div>
            <FieldLabel htmlFor="rv-fm">Actual cause (confirmed by engineer)</FieldLabel>
            <Controller
              control={control}
              name="actual_failure_mode_id"
              render={({ field }) => (
                <Select
                  id="rv-fm"
                  label="Actual cause"
                  value={field.value}
                  onChange={field.onChange}
                  options={(vocab.data?.failure_modes ?? []).map((f) => ({ value: f.failure_mode_id, label: f.name }))}
                />
              )}
            />
          </div>
          <div>
            <FieldLabel htmlFor="rv-cause">Cause notes</FieldLabel>
            <input
              id="rv-cause"
              className="field"
              {...register("actual_cause_text")}
              placeholder="e.g. spall at 6 o'clock in load zone, confirmed at teardown"
            />
          </div>
          <div className="grid grid-cols-2 gap-2">
            <div>
              <FieldLabel htmlFor="rv-act">Intervention</FieldLabel>
              <Controller
                control={control}
                name="intervention_action"
                render={({ field }) => (
                  <Select
                    id="rv-act"
                    label="Intervention"
                    value={field.value}
                    onChange={field.onChange}
                    options={(vocab.data?.actions ?? []).map((a) => ({ value: a.action_type, label: a.label }))}
                  />
                )}
              />
            </div>
            <div>
              <FieldLabel htmlFor="rv-out">Outcome</FieldLabel>
              <Controller
                control={control}
                name="outcome_label"
                render={({ field }) => (
                  <Select
                    id="rv-out"
                    label="Outcome"
                    value={field.value}
                    onChange={field.onChange}
                    options={(vocab.data?.outcomes ?? []).map((o) => ({ value: o.label, label: o.display }))}
                  />
                )}
              />
            </div>
            <div>
              <FieldLabel htmlFor="rv-win">Observation window (d)</FieldLabel>
              <input id="rv-win" type="number" className="field" {...register("observation_window_days")} />
            </div>
            <div>
              <FieldLabel htmlFor="rv-src">Verified by</FieldLabel>
              <input id="rv-src" className="field" {...register("verification_source")} />
            </div>
          </div>
        </>
      )}
      <div>
        <FieldLabel htmlFor="rv-notes">Reviewer notes</FieldLabel>
        <textarea id="rv-notes" rows={2} className="field h-auto py-1.5" {...register("notes")} />
      </div>
      <Button
        type="submit"
        variant={decision === "reject" ? "danger" : "primary"}
        className="w-full"
        loading={formState.isSubmitting}
      >
        Submit review
      </Button>
      <p className="text-2xs text-dim">
        A known outcome requires a verification source and observation window. Success is never inferred from the
        absence of later incidents.
      </p>
    </form>
  );
}

/* ------------------------------------------------------------------ scenario (counterfactual) */
function ScenarioPanel({ fm }: { fm?: string }) {
  const vocab = useVocab();
  const sc = useScenario();
  const [a, setA] = useState<string>();
  const [b, setB] = useState<string>();
  const [res, setRes] = useState<ScenarioResult | null>(null);
  const run = async () => {
    if (!fm || !a || !b) return;
    try {
      setRes(await sc.mutateAsync({ failure_mode_id: fm, action_a: a, action_b: b }));
    } catch (e) {
      toast.error("Scenario failed", (e as Error).message);
    }
  };
  const acts = (vocab.data?.actions ?? []).map((x) => ({ value: x.action_type, label: x.label }));
  return (
    <div className="space-y-2">
      <p className="text-xs text-dim">
        Matched historical comparison for the leading failure mode ({fm ?? "—"}). Output is a scenario estimate, not a
        causal effect.
      </p>
      <div className="grid grid-cols-2 gap-2">
        <Select label="Intervention A" value={a} onChange={setA} options={acts} />
        <Select label="Intervention B" value={b} onChange={setB} options={acts} />
      </div>
      <Button
        size="sm"
        icon={<Scale className="h-3.5 w-3.5" />}
        disabled={!fm || !a || !b || a === b}
        loading={sc.isPending}
        onClick={run}
      >
        Compare
      </Button>
      {res && (
        <div
          className={cx(
            "rounded-xs border p-2 text-sm",
            res.status === "refused" ? "border-ochre/60" : "border-hairline",
          )}
        >
          <p className="micro mb-1">
            {res.status === "refused" ? "refused — insufficient basis" : "scenario estimate"}
          </p>
          {res.reasons.map((r) => (
            <p key={r} className="text-ochre">
              {r}
            </p>
          ))}
          {res.arms && (
            <table className="mt-1 w-full text-xs">
              <thead>
                <tr className="text-left text-dim">
                  <th className="font-normal">arm</th>
                  <th className="font-normal">n (known)</th>
                  <th className="font-normal">success</th>
                  <th className="font-normal">bounds</th>
                </tr>
              </thead>
              <tbody className="font-mono">
                {(["A", "B"] as const).map((k) => (
                  <tr key={k}>
                    <td className="text-steel">{res.arms![k].label}</td>
                    <td>
                      {res.arms![k].n} ({res.arms![k].n_known})
                    </td>
                    <td>{fmtPct(res.arms![k].success_rate)}</td>
                    <td className="text-dim">{res.arms![k].success_bounds.map((x) => fmtPct(x)).join("–")}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          {res.stratified_success_difference_A_minus_B != null && (
            <p className="mt-1 font-mono text-xs">
              stratified difference A−B: {fmtPct(res.stratified_success_difference_A_minus_B)} · overlap{" "}
              {fmtPct(res.matching?.overlap)}
            </p>
          )}
          <p className="mt-1 text-2xs text-dim">{res.label}</p>
        </div>
      )}
    </div>
  );
}

/* ------------------------------------------------------------------ page */
export default function Investigations() {
  const [params, setParams] = useSearchParams();
  const invs = useInvestigations();
  const openIncidents = useIncidents({ status: "open" });
  const investigating = useIncidents({ status: "investigating" });
  const invalidate = useInvalidate();
  const inspect = useUi((s) => s.inspect);
  const user = useUi((s) => s.user);
  const invId = params.get("inv") ?? invs.data?.[0]?.investigation_id ?? null;
  const [newOpen, setNewOpen] = useState(params.get("new") === "1");
  const detail = useInvestigation(invId, true);
  const running = detail.data?.status === "running" || detail.data?.status === "queued";
  const events = useStream(invId, running);
  const evidence = useEvidence(invId, !!detail.data && !running, detail.data?.status);
  const [tab, setTab] = useState("report");
  const [selEv, setSelEv] = useState<string | null>(null);
  const started = useRef<string | null>(null);

  // deep-link: ?incident=INC-x starts (or opens) an investigation
  useEffect(() => {
    const inc = params.get("incident");
    if (!inc || started.current === inc || !invs.data) return;
    started.current = inc;
    const existing = invs.data.find((i) => i.incident_id === inc);
    if (existing) {
      setParams({ inv: existing.investigation_id });
      return;
    }
    if (!can(user, "investigation:run")) {
      toast.error("Not permitted", "Your role cannot start investigations.");
      return;
    }
    unwrap(api.POST("/api/v1/investigations", { body: { incident_id: inc } }))
      .then((r) => {
        invalidate(qk.investigations);
        setParams({ inv: r.investigation_id });
      })
      .catch((e) => toast.error("Could not start investigation", e.message));
  }, [params, invs.data]); // eslint-disable-line react-hooks/exhaustive-deps

  const start = async (incidentId: string) => {
    try {
      const r = await unwrap(api.POST("/api/v1/investigations", { body: { incident_id: incidentId } }));
      invalidate(qk.investigations);
      setParams({ inv: r.investigation_id });
    } catch (e) {
      toast.error("Could not start investigation", (e as Error).message);
    }
  };

  const report = (detail.data?.report ?? {}) as {
    abstained?: boolean;
    narrative?: string;
    hypotheses?: Hypothesis[];
    missing_information?: string[];
    historical_interventions?: {
      incident_id: string;
      action: string;
      outcome: string;
      window_days: number;
      verification_source: string;
    }[];
    contradictions?: {
      contradiction_id: string;
      incident_id: string;
      source_a: string;
      value_a: string;
      source_b: string;
      value_b: string;
    }[];
    suggested_inspections?: string[];
    decision_support_notice?: string;
    sensor_observations?: {
      available?: boolean;
      dominant_class?: string;
      flagged_recent?: number;
      recent_windows?: number;
      limitations?: string[];
    };
    data_coverage?: Record<string, number | string>;
    verification?: { claims_checked: number; claims_supported: number };
    limitations?: string[];
    llm_mode?: { label?: string };
    incident_summary?: {
      incident_id: string;
      title: string;
      severity: string;
      symptoms: string[];
      asset: { asset_id: string; name: string };
    };
  };
  const hyps = report.hypotheses ?? [];
  const evMap = useMemo(
    () =>
      Object.fromEntries((evidence.data?.evidence ?? []).map((e) => [e.evidence_id, e])) as Record<
        string,
        EvidenceItem
      >,
    [evidence.data],
  );
  const pickEvidence = (e: EvidenceItem) => {
    setSelEv(e.evidence_id);
    if (e.source_type === "document" && e.document_id)
      inspect({ kind: "document", id: e.document_id, chunkId: e.chunk_id ?? e.source_id });
    else if (e.incident_refs?.[0]) inspect({ kind: "incident", id: e.incident_refs[0] });
  };
  const queue = [...(openIncidents.data?.items ?? []), ...(investigating.data?.items ?? [])];

  return (
    <div className="grid h-full min-h-[860px] grid-cols-1 gap-3 p-3 xl:grid-cols-[280px_minmax(0,1fr)_420px]">
      <div className="flex min-h-0 min-w-0 flex-col gap-3">
        <Panel
          label="queue"
          title="Open incidents"
          bodyClassName="max-h-[280px] overflow-auto p-0"
          actions={
            can(user, "incident:create") && (
              <Button
                size="sm"
                variant="primary"
                icon={<Plus className="h-3.5 w-3.5" />}
                onClick={() => setNewOpen(true)}
              >
                New
              </Button>
            )
          }
        >
          {queue.length === 0 ? (
            <EmptyState title="Queue empty" />
          ) : (
            queue.map((i) => (
              <div key={i.incident_id} className="flex items-center gap-2 border-b border-hairline/60 px-3 py-2">
                <button
                  onClick={() => inspect({ kind: "incident", id: i.incident_id })}
                  className="min-w-0 flex-1 text-left"
                >
                  <p className="font-mono text-xs text-amber">
                    {i.incident_id} <span className="text-dim">{i.asset_id}</span>
                  </p>
                  <p className="truncate text-xs text-steel">{i.title}</p>
                </button>
                <SeverityBadge value={i.severity} />
                {can(user, "investigation:run") && (
                  <Button
                    size="sm"
                    variant="ghost"
                    onClick={() => start(i.incident_id)}
                    aria-label={`Investigate ${i.incident_id}`}
                  >
                    Run
                  </Button>
                )}
              </div>
            ))
          )}
        </Panel>
        <Panel label="history" title="Investigations" className="min-h-0 flex-1" bodyClassName="overflow-auto p-0">
          {invs.isLoading ? (
            <Skeleton className="m-3 h-64" />
          ) : !invs.data?.length ? (
            <EmptyState title="No investigations yet" body="Run one from the queue or from any incident." />
          ) : (
            invs.data.map((i) => (
              <button
                key={i.investigation_id}
                onClick={() => setParams({ inv: i.investigation_id })}
                aria-current={invId === i.investigation_id}
                className={cx(
                  "flex w-full items-center gap-2 border-b border-hairline/60 px-3 py-2 text-left",
                  invId === i.investigation_id
                    ? "bg-amber/[0.07] shadow-[inset_2px_0_0_rgb(var(--amber))]"
                    : "hover:bg-raised/60",
                )}
              >
                <Led
                  status={
                    i.status === "running" || i.status === "queued"
                      ? "live"
                      : i.status === "failed"
                        ? "alert"
                        : i.status === "reviewed"
                          ? "ok"
                          : "watch"
                  }
                  pulse={i.status === "running"}
                />
                <div className="min-w-0 flex-1">
                  <p className="font-mono text-xs text-bone">{i.investigation_id}</p>
                  <p className="font-mono text-2xs text-dim">
                    {i.incident_id} · {fmtDate(i.created_at)}
                  </p>
                </div>
                <span className="font-mono text-2xs uppercase text-dim">{i.status.replace("_", " ")}</span>
              </button>
            ))
          )}
        </Panel>
      </div>

      <div className="flex min-h-0 min-w-0 flex-col gap-3">
        <Panel
          label="agent workflow · live"
          title={
            detail.data ? `${detail.data.investigation_id} · ${detail.data.incident_id}` : "No investigation selected"
          }
          bodyClassName="p-3"
        >
          {detail.error ? <ErrorState error={detail.error} /> : <Ribbon events={events} />}
          <div
            className="mt-2 max-h-[120px] overflow-auto font-mono text-2xs"
            aria-live="polite"
            aria-label="Workflow event log"
          >
            <AnimatePresence initial={false}>
              {[...events]
                .reverse()
                .slice(0, 30)
                .map((e) => (
                  <motion.p
                    key={e.seq}
                    initial={{ opacity: 0, x: -6 }}
                    animate={{ opacity: 1, x: 0 }}
                    className="flex gap-2 leading-5"
                  >
                    <span className="text-dim">{fmtDateTime(e.created_at).slice(11)}</span>
                    <span
                      className={cx(
                        "w-28 shrink-0",
                        e.status === "failed"
                          ? "text-vermilion"
                          : e.status === "completed"
                            ? "text-cyan"
                            : "text-amber",
                      )}
                    >
                      {e.state}
                    </span>
                    <span className="text-steel">{e.message}</span>
                  </motion.p>
                ))}
            </AnimatePresence>
          </div>
        </Panel>
        <Panel
          label="evidence constellation"
          title={hyps.length ? `${hyps.length} competing hypotheses` : "Hypotheses"}
          className="min-h-[420px] flex-1"
          bodyClassName="relative p-0"
        >
          {running ? (
            <EmptyState title="Investigation running" body="Hypotheses appear when EVIDENCE_CHECK completes." />
          ) : hyps.length && evidence.data ? (
            <CanvasHost
              scene="evidence-constellation"
              label="3D constellation of hypotheses and their supporting and contradicting evidence"
              className="absolute inset-0"
              camera={{ position: [0, 0, 15], fov: 45 }}
              shadows={false}
              fallback={<HypothesisList hyps={hyps} evMap={evMap} onPick={pickEvidence} />}
            >
              {(p) => (
                <ConstellationScene
                  {...p}
                  hypotheses={hyps}
                  evidence={evMap}
                  selected={selEv}
                  onPickEvidence={pickEvidence}
                  onPickHypothesis={() => setTab("report")}
                />
              )}
            </CanvasHost>
          ) : detail.data ? (
            <EmptyState title="No hypotheses" body="The workflow produced no candidate above threshold." />
          ) : (
            <Skeleton className="absolute inset-3" />
          )}
          <div className="pointer-events-none absolute bottom-3 left-3 flex gap-3 rounded-xs border border-hairline bg-obsidian/75 px-2 py-1 font-mono text-2xs backdrop-blur">
            <span className="text-amber">● hypothesis</span>
            <span className="text-cyan">— supports</span>
            <span className="text-vermilion">— contradicts</span>
            <span className="text-steel">◌ missing info</span>
          </div>
        </Panel>
      </div>

      <Panel bodyClassName="flex min-h-0 flex-col p-0" className="min-h-0">
        <Tabs
          value={tab}
          onChange={setTab}
          tabs={[
            { value: "report", label: "Report" },
            { value: "evidence", label: "Evidence", count: evidence.data?.claims.length },
            { value: "review", label: "Review" },
            { value: "scenario", label: "Scenario" },
          ]}
        >
          <TabPanel value="report" className="space-y-3 overflow-auto p-3">
            {!detail.data ? (
              <Skeleton className="h-96" />
            ) : running ? (
              <EmptyState
                title="Report pending"
                body="Watch the workflow ribbon; the report is written in the REPORT state."
              />
            ) : (
              <>
                <div className="rounded-xs border border-ochre/50 bg-ochre/5 p-2 text-xs text-steel">
                  {report.decision_support_notice}
                </div>
                {report.abstained && (
                  <div
                    role="alert"
                    className="flex gap-2 rounded-xs border border-vermilion/60 bg-vermilion/5 p-2 text-sm"
                  >
                    <AlertTriangle className="h-4 w-4 shrink-0 text-vermilion" aria-hidden />
                    <span className="text-steel">
                      Abstained: verified evidence is insufficient to rank a leading cause. Collect the missing
                      information below.
                    </span>
                  </div>
                )}
                <div>
                  <p className="micro mb-1">summary · {report.llm_mode?.label}</p>
                  <p className="text-sm text-bone">{report.narrative || "—"}</p>
                </div>
                <div>
                  <p className="micro mb-1.5">ranked hypotheses (scores are uncalibrated)</p>
                  <HypothesisList hyps={hyps} evMap={evMap} onPick={pickEvidence} />
                </div>
                <div>
                  <p className="micro mb-1">missing information</p>
                  <ul className="space-y-0.5 text-sm text-steel">
                    {(report.missing_information ?? []).map((m) => (
                      <li key={m}>◌ {m}</li>
                    ))}
                  </ul>
                </div>
                <div>
                  <p className="micro mb-1">historical interventions & outcomes</p>
                  {(report.historical_interventions ?? []).map((h) => (
                    <button
                      key={h.incident_id + h.action}
                      onClick={() => inspect({ kind: "incident", id: h.incident_id })}
                      className="flex w-full items-center gap-2 border-b border-hairline/50 py-1 text-left text-sm hover:text-amber"
                    >
                      <span className="font-mono text-xs text-amber">{h.incident_id}</span>
                      <span className="truncate text-steel">{h.action}</span>
                      <span className="ml-auto">
                        <OutcomeBadge value={h.outcome} />
                      </span>
                    </button>
                  ))}
                </div>
                {(report.contradictions ?? []).length > 0 && (
                  <div>
                    <p className="micro mb-1 text-vermilion">contradictions surfaced</p>
                    {report.contradictions!.map((c) => (
                      <p key={c.contradiction_id} className="text-sm text-steel">
                        <span className="font-mono text-xs text-amber">{c.incident_id}</span>: {c.source_a} says{" "}
                        <span className="text-bone">{c.value_a}</span>, {c.source_b} says{" "}
                        <span className="text-bone">{c.value_b}</span>
                      </p>
                    ))}
                  </div>
                )}
                <div>
                  <p className="micro mb-1">suggested inspections (for qualified review)</p>
                  <ul className="space-y-0.5 text-sm text-steel">
                    {(report.suggested_inspections ?? []).map((s) => (
                      <li key={s}>→ {s}</li>
                    ))}
                  </ul>
                </div>
                <div className="flex gap-2 pt-1">
                  <Button
                    size="sm"
                    icon={<Download className="h-3.5 w-3.5" />}
                    onClick={() => downloadFile(`/api/v1/investigations/${invId}/report.pdf`, `${invId}.pdf`)}
                  >
                    Export PDF
                  </Button>
                  <Button
                    size="sm"
                    icon={<FileJson className="h-3.5 w-3.5" />}
                    onClick={() => downloadFile(`/api/v1/investigations/${invId}/report.json`, `${invId}.json`)}
                  >
                    Export JSON
                  </Button>
                </div>
              </>
            )}
          </TabPanel>
          <TabPanel value="evidence" className="overflow-auto p-0">
            {!evidence.data ? (
              <Skeleton className="m-3 h-64" />
            ) : evidence.data.claims.length === 0 ? (
              <EmptyState title="No claims checked" />
            ) : (
              <table className="w-full text-sm">
                <thead className="sticky top-0 bg-graphite">
                  <tr className="text-left">
                    <th className="micro px-3 py-1.5 font-normal">claim</th>
                    <th className="micro px-2 py-1.5 font-normal">verdict</th>
                  </tr>
                </thead>
                <tbody>
                  {evidence.data.claims.map((c) => (
                    <tr key={c.claim_id} className="border-b border-hairline/50 align-top">
                      <td className="px-3 py-1.5">
                        <p className="text-bone">{c.text}</p>
                        <div className="mt-0.5 flex flex-wrap gap-1">
                          {c.evidence_ids.map((e) => (
                            <button
                              key={e}
                              onClick={() => evMap[e] && pickEvidence(evMap[e])}
                              className="font-mono text-2xs text-amber hover:underline"
                            >
                              {e}
                            </button>
                          ))}
                        </div>
                      </td>
                      <td className="px-2 py-1.5">
                        <Badge
                          tone={
                            c.verdict === "supported" ? "moss" : c.verdict === "conflicting" ? "vermilion" : "ochre"
                          }
                        >
                          {c.verdict}
                        </Badge>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </TabPanel>
          <TabPanel value="review" className="overflow-auto p-3">
            {invId && detail.data && !running ? (
              <ReviewPanel key={invId} invId={invId} top={hyps[0]} done={detail.data.status === "reviewed"} />
            ) : (
              <EmptyState title="Nothing to review yet" />
            )}
          </TabPanel>
          <TabPanel value="scenario" className="overflow-auto p-3">
            <ScenarioPanel fm={hyps[0]?.failure_mode_id} />
          </TabPanel>
        </Tabs>
      </Panel>
      <NewIncident open={newOpen} onOpenChange={setNewOpen} onCreated={(inv) => setParams({ inv })} />
    </div>
  );
}

function HypothesisList({
  hyps,
  evMap,
  onPick,
}: {
  hyps: Hypothesis[];
  evMap: Record<string, EvidenceItem>;
  onPick: (e: EvidenceItem) => void;
}) {
  if (!hyps.length) return <p className="text-sm text-dim">No hypotheses.</p>;
  return (
    <ol className="space-y-2">
      {hyps.map((h, i) => (
        <li key={h.hypothesis_id} className="rounded-xs border border-hairline p-2">
          <div className="flex items-center gap-2">
            <span className="font-mono text-2xs text-dim">H{i + 1}</span>
            <span className="text-sm font-medium text-bone">{h.label}</span>
            <Badge tone="slate">{h.status}</Badge>
            <span className="ml-auto font-mono text-xs text-amber tnum">{h.confidence.value.toFixed(2)}</span>
          </div>
          <div className="mt-1 h-[3px] bg-hairline">
            <div className="h-full bg-amber" style={{ width: `${h.confidence.value * 100}%` }} />
          </div>
          <p className="mt-1 font-mono text-2xs text-dim">
            {Object.entries(h.score_breakdown)
              .map(([k, v]) => `${k} ${v.toFixed(2)}`)
              .join(" · ")}
          </p>
          <p className="mt-1 text-xs text-steel">
            verified support {h.verified_support ?? 0} · contradicting {h.contradicting_evidence_ids.length}
          </p>
          <div className="mt-1 flex flex-wrap gap-1">
            {h.supporting_evidence_ids.map((e) => (
              <button
                key={e}
                onClick={() => evMap[e] && onPick(evMap[e])}
                className="rounded-xs border border-cyan/40 px-1 font-mono text-2xs text-cyan hover:bg-cyan/10"
              >
                + {e.replace("EV-", "")}
              </button>
            ))}
            {h.contradicting_evidence_ids.map((e) => (
              <button
                key={e}
                onClick={() => evMap[e] && onPick(evMap[e])}
                className="rounded-xs border border-vermilion/40 px-1 font-mono text-2xs text-vermilion hover:bg-vermilion/10"
              >
                − {e.replace("EV-", "")}
              </button>
            ))}
          </div>
          {evMap[h.supporting_evidence_ids[0]] && (
            <div className="mt-1">
              <ProvenanceBadge value={evMap[h.supporting_evidence_ids[0]].provenance} />
            </div>
          )}
        </li>
      ))}
    </ol>
  );
}
