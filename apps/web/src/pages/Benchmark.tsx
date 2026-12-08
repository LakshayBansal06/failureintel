import { useQuery } from "@tanstack/react-query";
import { Play, RefreshCw } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { api, getJson, postJson, unwrap } from "@/api/client";
import { qk, useInvalidate, useModels, useRuns } from "@/api/hooks";
import type { BenchmarkQuestion, BenchmarkRun } from "@/api/types";
import { Chart, chartTheme, type EOption } from "@/components/ui/Chart";
import { DataTable } from "@/components/ui/DataTable";
import { Dialog, toast } from "@/components/ui/overlays";
import {
  Badge,
  Button,
  EmptyState,
  Led,
  Panel,
  Segmented,
  Select,
  Skeleton,
  Tabs,
  TabPanel,
} from "@/components/ui/primitives";
import { cx, fmtDateTime, fmtNum, humanize } from "@/lib/format";
import { can, useUi } from "@/store/ui";

const BASELINES = ["B0", "B1", "B2", "B3", "B4", "B5"];
const ABLATIONS = ["B5-no-graph", "B5-no-temporal", "B5-no-outcome", "B5-no-rerank", "B5-no-verifier"];
const METRICS: { key: string; label: string }[] = [
  { key: "recall@10", label: "Recall@10" },
  { key: "mrr", label: "MRR" },
  { key: "ndcg@10", label: "nDCG@10" },
  { key: "precision@5", label: "Precision@5" },
  { key: "evidence_coverage@20", label: "Evidence coverage@20" },
  { key: "answer_correctness", label: "Answer correctness" },
  { key: "abstention_correct", label: "Abstention accuracy" },
  { key: "citation_precision_gt", label: "Citation precision" },
];

function latestBy(runs: BenchmarkRun[], split: string) {
  const m = new Map<string, BenchmarkRun>();
  for (const r of runs)
    if (r.split === split && r.status === "succeeded" && !m.has(r.config_name)) m.set(r.config_name, r);
  return m;
}

function RunDetail({ runId, onClose }: { runId: string | null; onClose: () => void }) {
  const q = useQuery({
    queryKey: ["run", runId],
    enabled: !!runId,
    queryFn: () =>
      getJson<{
        run: BenchmarkRun;
        results: {
          question_id: string;
          category: string;
          question: string;
          expected: string[];
          metrics: Record<string, number | boolean | null>;
          answer: { text: string; abstained: boolean };
          latency_ms: number;
        }[];
      }>(`/api/v1/benchmark/runs/${runId}`),
  });
  return (
    <Dialog
      open={!!runId}
      onOpenChange={(v) => !v && onClose()}
      title={`Run ${runId ?? ""}`}
      description={
        q.data
          ? `${q.data.run.config_name} · ${q.data.run.split} split · ${q.data.run.n_questions} questions`
          : undefined
      }
      width={1100}
    >
      {!q.data ? (
        <Skeleton className="h-80" />
      ) : (
        <DataTable
          name={`run-${runId}`}
          rows={q.data.results}
          rowId={(r) => r.question_id}
          height={520}
          columns={[
            {
              key: "question_id",
              header: "Q",
              width: 64,
              cell: (r) => <span className="font-mono text-xs">{r.question_id}</span>,
            },
            { key: "category", header: "Category", width: 120 },
            { key: "question", header: "Question" },
            {
              key: "recall",
              header: "R@10",
              width: 60,
              align: "right",
              value: (r) => r.metrics["recall@10"],
              cell: (r) => <span className="font-mono text-xs">{fmtNum(r.metrics["recall@10"] as number, 2)}</span>,
            },
            {
              key: "mrr",
              header: "MRR",
              width: 60,
              align: "right",
              value: (r) => r.metrics.mrr,
              cell: (r) => <span className="font-mono text-xs">{fmtNum(r.metrics.mrr as number, 2)}</span>,
            },
            {
              key: "ans",
              header: "Answer",
              width: 64,
              align: "right",
              value: (r) => r.metrics.answer_correctness,
              cell: (r) => (
                <span className="font-mono text-xs">{fmtNum(r.metrics.answer_correctness as number, 2)}</span>
              ),
            },
            {
              key: "abst",
              header: "Abstained",
              width: 80,
              value: (r) => r.answer.abstained,
              cell: (r) => (
                <span
                  className={cx("font-mono text-xs", r.metrics.abstention_correct ? "text-moss" : "text-vermilion")}
                >
                  {r.answer.abstained ? "yes" : "no"}
                </span>
              ),
            },
            {
              key: "latency_ms",
              header: "ms",
              width: 64,
              align: "right",
              cell: (r) => <span className="font-mono text-xs">{r.latency_ms.toFixed(0)}</span>,
            },
            { key: "answer_text", header: "Answer text", hidden: true, value: (r) => r.answer.text },
          ]}
        />
      )}
    </Dialog>
  );
}

export default function Benchmark() {
  const [params, setParams] = useSearchParams();
  const user = useUi((s) => s.user);
  const theme = useUi((s) => s.theme);
  const [split, setSplit] = useState<"dev" | "test">("dev");
  const [picked, setPicked] = useState<string[]>(BASELINES);
  const [metric, setMetric] = useState("recall@10");
  const [detail, setDetail] = useState<string | null>(null);
  const [tab, setTab] = useState("compare");
  const runsQ = useRuns(true);
  const runs = useMemo(() => runsQ.data ?? [], [runsQ.data]);
  const active = runs.filter((r) => r.status === "queued" || r.status === "running");
  const models = useModels();
  const invalidate = useInvalidate();
  const questions = useQuery({
    queryKey: qk.questions,
    queryFn: () =>
      getJson<{ summary: Record<string, number>; items: BenchmarkQuestion[] }>("/api/v1/benchmark/questions"),
  });
  const t = useMemo(() => chartTheme(), [theme]); // eslint-disable-line react-hooks/exhaustive-deps
  const latest = useMemo(() => latestBy(runs, split), [runs, split]);
  const cfgs = [...BASELINES, ...ABLATIONS].filter((c) => latest.has(c));
  const canRun = can(user, "benchmark:run");
  const autostart = useRef(false);

  const start = async (configs: string[]) => {
    try {
      await unwrap(api.POST("/api/v1/benchmark/runs", { body: { configs, split } }));
      toast.info(
        "Benchmark queued",
        `${configs.join(", ")} on the ${split} split. Results stream in as each config finishes.`,
      );
      invalidate(qk.runs);
    } catch (e) {
      toast.error("Could not start benchmark", (e as Error).message);
    }
  };
  useEffect(() => {
    if (params.get("run") === "baselines" && canRun && !autostart.current && runsQ.data && !active.length) {
      autostart.current = true;
      setParams({});
      start(BASELINES);
    }
  }, [params, runsQ.data]); // eslint-disable-line react-hooks/exhaustive-deps

  const compareOpt = useMemo<EOption>(() => {
    if (!cfgs.length) return {};
    const pal = [
      t.slate,
      t.steel,
      t.cyan,
      t.moss,
      t.ochre,
      t.amber,
      t.vermilion,
      t.bone,
      t.dim,
      t.a("--cyan", 0.5),
      t.a("--amber", 0.5),
    ];
    return {
      grid: { left: 40, right: 10, top: 34, bottom: 56 },
      legend: { top: 0 },
      tooltip: { trigger: "axis", valueFormatter: (v: number) => (v == null ? "—" : v.toFixed(3)) },
      xAxis: { type: "category", data: METRICS.map((m) => m.label), axisLabel: { interval: 0, rotate: 18 } },
      yAxis: { type: "value", min: 0, max: 1 },
      series: cfgs.map((c, i) => ({
        name: c,
        type: "bar",
        barGap: "8%",
        itemStyle: { color: pal[i % pal.length] },
        data: METRICS.map((m) => (latest.get(c)!.metrics as Record<string, number>)[m.key] ?? null),
      })),
    };
  }, [cfgs, latest, t]);

  const heatOpt = useMemo<EOption>(() => {
    if (!cfgs.length) return {};
    const cats = [...new Set(cfgs.flatMap((c) => Object.keys(latest.get(c)!.per_category ?? {})))].sort();
    const data: [number, number, number | null][] = [];
    cfgs.forEach((c, y) =>
      cats.forEach((cat, x) => {
        const v = ((latest.get(c)!.per_category as Record<string, Record<string, number>>)[cat] ?? {})[metric];
        data.push([x, y, v == null ? null : Number(v.toFixed(3))]);
      }),
    );
    return {
      grid: { left: 110, right: 70, top: 10, bottom: 60 },
      tooltip: {
        trigger: "item",
        formatter: (p: { data: [number, number, number] }) => `${cfgs[p.data[1]]} · ${cats[p.data[0]]}: ${p.data[2]}`,
      },
      xAxis: {
        type: "category",
        data: cats.map(humanize),
        axisLabel: { interval: 0, rotate: 20 },
        splitArea: { show: false },
      },
      yAxis: { type: "category", data: cfgs },
      visualMap: {
        min: 0,
        max: 1,
        calculable: false,
        orient: "vertical",
        right: 0,
        top: "middle",
        itemHeight: 120,
        textStyle: { color: t.dim, fontFamily: "IBM Plex Mono", fontSize: 10 },
        inRange: { color: ["#17525c", "#4fd1c5", "#f2a23a", "#e5533d"].reverse() },
      },
      series: [
        {
          type: "heatmap",
          data,
          label: {
            show: true,
            color: "#0b0d10",
            fontFamily: "IBM Plex Mono",
            fontSize: 10,
            formatter: (p: { data: number[] }) => (p.data[2] == null ? "" : p.data[2].toFixed(2)),
          },
          itemStyle: { borderColor: t.panel, borderWidth: 2 },
        },
      ],
    };
  }, [cfgs, latest, metric, t]);

  const latOpt = useMemo<EOption>(() => {
    if (!cfgs.length) return {};
    return {
      grid: { left: 40, right: 10, top: 26, bottom: 30 },
      legend: { top: 0 },
      xAxis: { type: "category", data: cfgs },
      yAxis: { type: "value", name: "ms" },
      series: [
        {
          name: "p50",
          type: "bar",
          itemStyle: { color: t.cyan },
          data: cfgs.map((c) => (latest.get(c)!.latency as { p50_ms: number }).p50_ms),
        },
        {
          name: "p95",
          type: "bar",
          itemStyle: { color: t.amber },
          data: cfgs.map((c) => (latest.get(c)!.latency as { p95_ms: number }).p95_ms),
        },
      ],
    };
  }, [cfgs, latest, t]);

  const b4 = latest.get("B4")?.metrics as Record<string, number> | undefined;
  const b5 = latest.get("B5")?.metrics as Record<string, number> | undefined;

  return (
    <div className="flex flex-col gap-3 p-3">
      <Panel
        label="evaluation"
        title="Retrieval & answer benchmark"
        bodyClassName="flex flex-wrap items-center gap-3 p-3"
        actions={
          <Segmented
            label="Split"
            value={split}
            onChange={setSplit}
            options={[
              { value: "dev", label: `Dev ${questions.data?.summary.dev ?? ""}` },
              { value: "test", label: `Held-out test ${questions.data?.summary.test ?? ""}` },
            ]}
          />
        }
      >
        <div className="flex flex-wrap gap-1" role="group" aria-label="Configurations to run">
          {[...BASELINES, ...ABLATIONS].map((c) => {
            const on = picked.includes(c);
            return (
              <button
                key={c}
                aria-pressed={on}
                onClick={() => setPicked(on ? picked.filter((x) => x !== c) : [...picked, c])}
                className={cx(
                  "h-7 rounded-xs border px-2 font-mono text-xs",
                  on ? "border-amber bg-amber/10 text-amber" : "border-hairline text-dim hover:text-bone",
                )}
              >
                {c}
              </button>
            );
          })}
        </div>
        {canRun ? (
          <Button
            variant="primary"
            icon={<Play className="h-3.5 w-3.5" />}
            disabled={!picked.length || active.length > 0}
            onClick={() => start(picked)}
          >
            Run {picked.length} config{picked.length === 1 ? "" : "s"} on {split}
          </Button>
        ) : (
          <span className="text-xs text-dim">
            Your role can view results; running benchmarks requires reliability or admin.
          </span>
        )}
        {active.length > 0 && (
          <span className="flex items-center gap-2 font-mono text-xs text-amber">
            <Led status="live" pulse /> {active.map((r) => `${r.config_name}:${r.status}`).join("  ")}
          </span>
        )}
        <p className="basis-full text-xs text-dim">
          Metrics are computed from real runs over the stored benchmark (template-structured from synthetic ground
          truth, not human-adjudicated). Weights are tuned on dev only. Targets from the blueprint are not shown as
          results.
        </p>
      </Panel>

      {runsQ.isLoading ? (
        <Skeleton className="h-96" />
      ) : cfgs.length === 0 ? (
        <Panel>
          <EmptyState
            title={`No completed runs on the ${split} split`}
            body="Run the baselines to populate comparisons. Each configuration answers every question in the split with access filters and as-of visibility applied."
            action={
              canRun && (
                <Button
                  variant="primary"
                  icon={<Play className="h-3.5 w-3.5" />}
                  disabled={active.length > 0}
                  onClick={() => start(BASELINES)}
                >
                  Run benchmark (B0–B5)
                </Button>
              )
            }
          />
        </Panel>
      ) : (
        <Panel bodyClassName="flex min-h-[520px] flex-col p-0">
          <Tabs
            value={tab}
            onChange={setTab}
            tabs={[
              { value: "compare", label: "Compare" },
              { value: "category", label: "Per category" },
              { value: "latency", label: "Latency" },
              { value: "runs", label: "All runs", count: runs.length },
              { value: "questions", label: "Questions", count: questions.data?.items.length },
              { value: "models", label: "Model versions" },
            ]}
          >
            <TabPanel value="compare" className="space-y-3 p-3">
              <Chart
                option={compareOpt}
                height={340}
                name={`benchmark-${split}`}
                ariaLabel="Grouped bar chart comparing configurations across metrics"
              />
              {b4 && b5 && (
                <div className="rounded-xs border border-hairline p-3 text-sm">
                  <p className="micro mb-1">does outcome-aware ranking help? (B5 vs B4, {split})</p>
                  <p className="text-steel">
                    {METRICS.slice(0, 5).map((m) => {
                      const d = (b5[m.key] ?? 0) - (b4[m.key] ?? 0);
                      return (
                        <span key={m.key} className="mr-4 inline-block font-mono text-xs">
                          {m.label}{" "}
                          <span className={d > 0.005 ? "text-moss" : d < -0.005 ? "text-vermilion" : "text-dim"}>
                            {d >= 0 ? "+" : ""}
                            {d.toFixed(3)}
                          </span>
                        </span>
                      );
                    })}
                  </p>
                  <p className="mt-1 text-xs text-dim">
                    Reported as measured, including when the difference is zero or negative.
                  </p>
                </div>
              )}
            </TabPanel>
            <TabPanel value="category" className="space-y-2 p-3">
              <div className="w-64">
                <Select
                  label="Metric"
                  value={metric}
                  onChange={setMetric}
                  options={METRICS.map((m) => ({ value: m.key, label: m.label }))}
                />
              </div>
              <Chart
                option={heatOpt}
                height={Math.max(220, cfgs.length * 34 + 80)}
                name={`per-category-${metric}`}
                ariaLabel="Heatmap of metric by configuration and question category"
              />
            </TabPanel>
            <TabPanel value="latency" className="p-3">
              <Chart
                option={latOpt}
                height={300}
                name="latency"
                ariaLabel="Retrieval latency p50 and p95 per configuration"
              />
              <p className="text-xs text-dim">
                Latency is retrieval time per question on this machine (CPU, ONNX models); answer drafting and
                verification add a few milliseconds.
              </p>
            </TabPanel>
            <TabPanel value="runs" className="p-0">
              <DataTable<BenchmarkRun>
                name="benchmark-runs"
                rows={runs}
                rowId={(r) => r.run_id}
                height={440}
                onRowClick={(r) => r.status === "succeeded" && setDetail(r.run_id)}
                columns={[
                  {
                    key: "run_id",
                    header: "Run",
                    width: 140,
                    cell: (r) => <span className="font-mono text-xs">{r.run_id}</span>,
                  },
                  {
                    key: "config_name",
                    header: "Config",
                    width: 120,
                    cell: (r) => <span className="font-mono text-xs text-amber">{r.config_name}</span>,
                  },
                  { key: "split", header: "Split", width: 60 },
                  {
                    key: "status",
                    header: "Status",
                    width: 96,
                    cell: (r) => (
                      <Badge tone={r.status === "succeeded" ? "moss" : r.status === "failed" ? "vermilion" : "amber"}>
                        {r.status}
                      </Badge>
                    ),
                  },
                  ...METRICS.slice(0, 4).map((m) => ({
                    key: m.key,
                    header: m.label,
                    width: 92,
                    align: "right" as const,
                    value: (r: BenchmarkRun) => (r.metrics as Record<string, number>)[m.key],
                    cell: (r: BenchmarkRun) => (
                      <span className="font-mono text-xs">
                        {fmtNum((r.metrics as Record<string, number>)[m.key], 3)}
                      </span>
                    ),
                  })),
                  { key: "n_questions", header: "n", width: 50, align: "right" },
                  {
                    key: "started_at",
                    header: "Started",
                    width: 150,
                    cell: (r) => <span className="font-mono text-2xs">{fmtDateTime(r.started_at)}</span>,
                  },
                  {
                    key: "mlflow_run_id",
                    header: "MLflow run",
                    width: 120,
                    cell: (r) => <span className="truncate font-mono text-2xs text-dim">{r.mlflow_run_id ?? "—"}</span>,
                  },
                  {
                    key: "embedder",
                    header: "Embedder",
                    hidden: true,
                    value: (r) => String((r.params as { embedder?: string }).embedder ?? ""),
                  },
                ]}
              />
            </TabPanel>
            <TabPanel value="questions" className="p-0">
              <DataTable<BenchmarkQuestion>
                name="benchmark-questions"
                rows={questions.data?.items ?? []}
                rowId={(q) => q.question_id}
                height={440}
                columns={[
                  {
                    key: "question_id",
                    header: "Q",
                    width: 64,
                    cell: (q) => <span className="font-mono text-xs">{q.question_id}</span>,
                  },
                  { key: "split", header: "Split", width: 56 },
                  { key: "category", header: "Category", width: 130 },
                  { key: "question", header: "Question" },
                  {
                    key: "expected_evidence",
                    header: "Expected evidence",
                    width: 220,
                    value: (q) => q.expected_evidence.join(" "),
                    cell: (q) => (
                      <span className="truncate font-mono text-2xs text-dim">{q.expected_evidence.join(" ")}</span>
                    ),
                  },
                  {
                    key: "should_abstain",
                    header: "Abstain?",
                    width: 74,
                    value: (q) => (q.should_abstain ? "yes" : "no"),
                  },
                  { key: "as_of", header: "As of", width: 100, hidden: true },
                ]}
              />
            </TabPanel>
            <TabPanel value="models" className="space-y-2 p-3">
              <div className="flex items-center gap-2">
                <p className="text-sm text-steel">
                  Sensor models (trained on SYNTHETIC vibration data; asset-aware and time-aware splits).
                </p>
                {can(user, "model:train") && (
                  <Button
                    size="sm"
                    className="ml-auto"
                    icon={<RefreshCw className="h-3.5 w-3.5" />}
                    onClick={async () => {
                      try {
                        await postJson("/api/v1/models/train", {});
                        toast.info("Retraining started", "Model versions refresh when training finishes.");
                        setTimeout(() => invalidate(qk.models), 15000);
                      } catch (e) {
                        toast.error("Could not start training", (e as Error).message);
                      }
                    }}
                  >
                    Retrain
                  </Button>
                )}
              </div>
              {(models.data ?? []).map((m) => {
                const mt = m.metrics as Record<string, number | object>;
                return (
                  <div key={m.model_id} className="rounded-xs border border-hairline p-2">
                    <div className="flex items-center gap-2">
                      <span className="font-mono text-xs text-amber">{m.model_id}</span>
                      <span className="text-sm text-bone">{m.name}</span>
                      <Badge>{m.kind}</Badge>
                      <span className="ml-auto font-mono text-2xs text-dim">MLflow {m.mlflow_run_id ?? "—"}</span>
                    </div>
                    <p className="mt-1 font-mono text-2xs text-steel">
                      {Object.entries(mt)
                        .filter(([, v]) => typeof v === "number")
                        .map(([k, v]) => `${k} ${(v as number).toFixed(3)}`)
                        .join(" · ")}
                    </p>
                    <p className="font-mono text-2xs text-dim">
                      test assets: {(m.data_split as { test_assets?: string[] }).test_assets?.join(", ")}
                    </p>
                  </div>
                );
              })}
              <p className="text-xs text-dim">
                MLflow tracking store: <span className="font-mono">data/runtime/mlflow.db</span>. Browse runs locally
                with <span className="font-mono">python scripts/tasks.py mlflow</span>.
              </p>
            </TabPanel>
          </Tabs>
        </Panel>
      )}
      <RunDetail runId={detail} onClose={() => setDetail(null)} />
    </div>
  );
}
