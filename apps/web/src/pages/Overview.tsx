import { motion, useReducedMotion } from "framer-motion";
import { ArrowUpRight } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  useAsset,
  useFleet,
  useIncidents,
  useInvestigations,
  useSensorFiles,
  useWaveform,
  useWindows,
} from "@/api/hooks";
import type { SensorWindow } from "@/api/types";
import { Chart, chartTheme, type EOption } from "@/components/ui/Chart";
import {
  Badge,
  Button,
  EmptyState,
  ErrorState,
  Gauge,
  Led,
  OutcomeBadge,
  Panel,
  ProvenanceBadge,
  Select,
  SeverityBadge,
  Skeleton,
  Stat,
  Tip,
} from "@/components/ui/primitives";
import { Scrubber } from "@/components/ui/Scrubber";
import { OUTCOME_LABEL, OUTCOME_STYLE, cx, fmtDate, fmtMonth, fmtNum, fmtPct } from "@/lib/format";
import { useUi } from "@/store/ui";
import { CanvasHost } from "@/three/CanvasHost";
import { LivingBearingScene, type BearingDrive, type BearingPart, type PartInfo } from "@/three/LivingBearing";

const PART_FM: Record<BearingPart, { title: string; fms: string[]; names: string[]; note?: string }> = {
  outer_race: { title: "Outer race", fms: ["FM-ORD"], names: ["Outer-race defect"] },
  inner_race: { title: "Inner race", fms: ["FM-IRD"], names: ["Inner-race defect"] },
  rolling_element: {
    title: "Rolling elements",
    fms: ["FM-RED", "FM-EDM"],
    names: ["Rolling-element defect", "Electrical fluting"],
  },
  cage: {
    title: "Cage & lubricant film",
    fms: ["FM-LUB", "FM-OVG", "FM-CONT"],
    names: ["Lubrication starvation", "Over-greasing", "Contamination ingress"],
    note: "Cage damage is usually secondary to lubrication or contamination.",
  },
  shaft: {
    title: "Shaft & alignment",
    fms: ["FM-MIS", "FM-UNB", "FM-LOOSE", "FM-SOFT"],
    names: ["Misalignment", "Unbalance", "Looseness", "Soft foot"],
  },
};

const CLASS_DEFECT: Record<string, BearingDrive["defect"]> = {
  outer_race: "outer",
  inner_race: "inner",
  rolling_element: "ball",
};
const DEFECT_ENV: Record<string, string> = { outer: "env_bpfo", inner: "env_bpfi", ball: "env_bsf" };

function useDrive(
  windows: SensorWindow[] | undefined,
  idx: number,
  waveform: number[],
  nBalls: number,
  ftf: number,
): BearingDrive | null {
  return useMemo(() => {
    if (!windows?.length) return null;
    const w = windows[Math.min(idx, windows.length - 1)];
    const base = windows.slice(0, Math.max(3, Math.floor(windows.length * 0.2)));
    const rms0 = base.reduce((s, x) => s + x.features.rms, 0) / base.length;
    const flagged = w.anomaly_flag || w.threshold_flag;
    const defect = flagged ? (CLASS_DEFECT[w.predicted_class ?? ""] ?? null) : null;
    const env = defect ? w.features[DEFECT_ENV[defect]] : 0;
    return {
      rpm: w.speed_rpm,
      vib: Math.max(0, Math.min(1, (w.features.rms / rms0 - 1) / 3)),
      heat: w.temperature_c == null ? 0 : Math.max(0, Math.min(1, (w.temperature_c - 40) / 45)),
      defect,
      defectSeverity: defect ? Math.max(0.1, Math.min(1, (Math.log10(Math.max(env, 1)) - 1.1) / 1.3)) : 0,
      nBalls,
      ftfRatio: ftf || 0.4,
      waveform,
    };
  }, [windows, idx, waveform, nBalls, ftf]);
}

function Hero() {
  const sensors = useSensorFiles();
  const focus = useUi((s) => s.focusAsset);
  const setFocus = useUi((s) => s.setFocusAsset);
  const inspect = useUi((s) => s.inspect);
  const options = (sensors.data ?? []).map((s) => ({
    value: s.asset_id,
    label: `${s.asset_id} · ${s.asset_name} · ${s.scenario_kind}`,
  }));
  const asset =
    focus && sensors.data?.some((s) => s.asset_id === focus)
      ? focus
      : (sensors.data?.find((s) => s.provenance === "real_public" && s.scenario_kind === "run_to_failure")?.asset_id ??
        sensors.data?.find((s) => s.scenario_kind === "failed")?.asset_id ??
        sensors.data?.[0]?.asset_id ??
        null);
  const win = useWindows(asset);
  const detail = useAsset(asset);
  const incidents = useIncidents(asset ? { asset_id: asset } : {});
  const n = win.data?.windows.length ?? 0;
  const [idx, setIdx] = useState(0);
  useEffect(() => setIdx(Math.max(0, n - 1)), [asset, n]);
  const wave = useWaveform(asset, idx);
  const brg = detail.data?.configuration.find((c) => c.component_type === "bearing" && c.position === "DE");
  const nBalls = Number((brg?.spec as { n_elements?: number } | undefined)?.n_elements ?? 8);
  const ftf = Number(
    (win.data?.sensor_file.scenario as { fault_orders?: { ftf?: number } } | undefined)?.fault_orders?.ftf ?? 0.4,
  );
  const drive = useDrive(win.data?.windows, idx, wave.data?.samples ?? [], nBalls, ftf);
  const [part, setPart] = useState<BearingPart | null>(null);
  const info = useMemo(() => {
    const items = incidents.data?.items ?? [];
    return Object.fromEntries(
      (Object.keys(PART_FM) as BearingPart[]).map((p) => [
        p,
        {
          title: PART_FM[p].title,
          failureModes: PART_FM[p].names,
          incidents: items
            .filter((i) => i.confirmed_failure_mode_id && PART_FM[p].fms.includes(i.confirmed_failure_mode_id))
            .map((i) => i.incident_id),
          note: PART_FM[p].note,
        } satisfies PartInfo,
      ]),
    ) as Record<BearingPart, PartInfo>;
  }, [incidents.data]);
  const w = win.data?.windows[idx];

  if (sensors.error) return <ErrorState error={sensors.error} onRetry={() => sensors.refetch()} />;
  return (
    <Panel
      label="hero · living bearing"
      title={w ? `${asset} · DE bearing` : "Living bearing"}
      className="h-full"
      bodyClassName="relative flex min-h-0 flex-col p-0"
      actions={
        <>
          <ProvenanceBadge value={win.data?.sensor_file.provenance} />
          <Select
            label="Monitored asset"
            value={asset ?? undefined}
            onChange={(v) => setFocus(v)}
            options={options}
            className="w-[300px]"
          />
        </>
      }
    >
      <div className="relative min-h-[380px] flex-1">
        {drive ? (
          <CanvasHost
            scene="living-bearing"
            label={`3D bearing for ${asset}: speed ${w?.speed_rpm.toFixed(0)} rpm, RMS ${w?.features.rms.toFixed(3)} g, temperature ${w?.temperature_c == null ? "not recorded" : `${w.temperature_c.toFixed(1)} °C`}`}
            className="absolute inset-0"
            camera={{ position: [0, 1.6, 8.6], fov: 36 }}
            fallback={<ReadoutTable w={w} />}
          >
            {(p) => <LivingBearingScene {...p} drive={drive} info={info} onSelect={setPart} />}
          </CanvasHost>
        ) : (
          <Skeleton className="absolute inset-3" />
        )}
        {w && (
          <div className="pointer-events-none absolute left-3 top-3 flex flex-col gap-1.5">
            {[
              ["shaft speed", `${fmtNum(w.speed_rpm, 0)} rpm`],
              ["rms accel.", `${fmtNum(w.features.rms, 3)} g`],
              ["velocity", `${fmtNum(w.features.velocity_rms_mm_s, 2)} mm/s`],
              ["kurtosis", fmtNum(w.features.kurtosis, 2)],
              ["bearing temp.", w.temperature_c == null ? "not recorded" : `${fmtNum(w.temperature_c, 1)} °C`],
            ].map(([k, v]) => (
              <div
                key={k}
                className="flex w-44 items-baseline justify-between rounded-xs border border-hairline/70 bg-obsidian/70 px-2 py-1 backdrop-blur"
              >
                <span className="micro">{k}</span>
                <span className="font-mono text-sm text-bone tnum">{v}</span>
              </div>
            ))}
            <div className="flex w-44 items-center justify-between rounded-xs border border-hairline/70 bg-obsidian/70 px-2 py-1 backdrop-blur">
              <span className="micro">model</span>
              <span
                className={cx("font-mono text-xs", w.anomaly_flag || w.threshold_flag ? "text-vermilion" : "text-moss")}
              >
                {w.anomaly_flag || w.threshold_flag ? `▲ ${String(w.predicted_class).replace("_", " ")}` : "● nominal"}
              </span>
            </div>
          </div>
        )}
        {w && (
          <div className="pointer-events-none absolute right-3 top-3 flex flex-col items-end gap-1">
            <Gauge
              value={w.features.velocity_rms_mm_s}
              max={12}
              label="Overall velocity vs ISO 10816-3 zones"
              unit=""
              zones={[2.8 / 12, 4.5 / 12]}
              size={120}
            />
            <span className="micro">velocity mm/s · ISO zones B/C/D</span>
          </div>
        )}
        {part && (
          <div className="absolute bottom-3 right-3 w-72">
            <div className="ticks surface bg-raised/95 p-3 shadow-raised">
              <div className="flex items-center">
                <p className="micro text-amber">{PART_FM[part].title}</p>
                <button className="ml-auto font-mono text-2xs text-dim hover:text-bone" onClick={() => setPart(null)}>
                  close
                </button>
              </div>
              <p className="mt-1 text-sm text-steel">{info[part].failureModes.join(" · ")}</p>
              <p className="micro mt-2">confirmed incidents on {asset}</p>
              <div className="mt-1 flex flex-wrap gap-1">
                {info[part].incidents.length === 0 && (
                  <span className="text-sm text-dim">none confirmed for this part</span>
                )}
                {info[part].incidents.map((i) => (
                  <button
                    key={i}
                    onClick={() => inspect({ kind: "incident", id: i })}
                    className="font-mono text-xs text-bone underline decoration-hairline underline-offset-2 hover:text-amber"
                  >
                    {i}
                  </button>
                ))}
              </div>
            </div>
          </div>
        )}
      </div>
      <div className="border-t border-hairline px-3 py-2">
        {n > 0 && (
          <Scrubber
            label="Time through sensor history"
            value={idx}
            max={n - 1}
            onChange={setIdx}
            format={(i) => fmtDate(win.data!.windows[i]?.t)}
            marks={win.data!.windows.flatMap((x, i) =>
              x.anomaly_flag || x.threshold_flag ? [{ at: i, tone: "vermilion" as const }] : [],
            )}
          />
        )}
      </div>
    </Panel>
  );
}

function ReadoutTable({ w }: { w?: SensorWindow }) {
  if (!w) return null;
  return (
    <table className="m-4 text-sm">
      <caption className="micro text-left">current sensor window</caption>
      <tbody>
        {Object.entries({ speed_rpm: w.speed_rpm, temperature_c: w.temperature_c, ...w.features }).map(([k, v]) => (
          <tr key={k}>
            <th className="pr-4 text-left font-mono text-xs text-dim">{k}</th>
            <td className="tnum">{fmtNum(v as number, 3)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

export default function Overview() {
  const fleet = useFleet();
  const invs = useInvestigations();
  const nav = useNavigate();
  const inspect = useUi((s) => s.inspect);
  const reduce = useReducedMotion();
  const theme = useUi((s) => s.theme);
  const f = fleet.data;
  const t = useMemo(() => chartTheme(), [theme]); // eslint-disable-line react-hooks/exhaustive-deps

  const monthOpt = useMemo<EOption>(() => {
    if (!f) return {};
    const sev = [
      ["low", t.slate],
      ["medium", t.ochre],
      ["high", t.amber],
      ["critical", t.vermilion],
    ] as const;
    return {
      grid: { left: 30, right: 8, top: 24, bottom: 46 },
      legend: { top: 0, right: 0 },
      xAxis: { type: "category", data: f.incidents_by_month.map((m) => fmtMonth(m.month)), axisLabel: { interval: 2 } },
      yAxis: { type: "value", minInterval: 1, name: "incidents" },
      dataZoom: [
        { type: "inside" },
        {
          type: "slider",
          height: 14,
          bottom: 6,
          borderColor: t.hairline,
          fillerColor: t.a("--amber", 0.12),
          handleStyle: { color: t.amber },
          textStyle: { color: t.dim },
        },
      ],
      series: sev.map(([k, c]) => ({
        name: k,
        type: "bar",
        stack: "s",
        barWidth: "62%",
        itemStyle: { color: c },
        data: f.incidents_by_month.map((m) => m[k]),
      })),
    };
  }, [f, t]);

  const outcomeOpt = useMemo<EOption>(() => {
    if (!f) return {};
    return {
      grid: { left: 172, right: 34, top: 6, bottom: 20 },
      tooltip: { trigger: "item" },
      xAxis: { type: "value", minInterval: 1 },
      yAxis: {
        type: "category",
        inverse: true,
        data: f.outcomes.map((o) => `${OUTCOME_STYLE[o.label].glyph}  ${OUTCOME_LABEL[o.label]}`),
        axisLabel: { color: t.steel, fontSize: 11 },
      },
      series: [
        {
          type: "bar",
          barWidth: 10,
          data: f.outcomes.map((o) => ({ value: o.count, itemStyle: { color: t.a(OUTCOME_STYLE[o.label].cssVar) } })),
          label: { show: true, position: "right", color: t.bone, fontFamily: "IBM Plex Mono", fontSize: 10 },
        },
      ],
    };
  }, [f, t]);

  if (fleet.error) return <ErrorState error={fleet.error} onRetry={() => fleet.refetch()} />;
  const open = (invs.data ?? []).filter((i) => i.status !== "reviewed").slice(0, 6);
  const cov = f?.coverage ?? {};
  const stagger = (i: number) =>
    reduce
      ? {}
      : {
          initial: { opacity: 0, y: 8 },
          animate: { opacity: 1, y: 0 },
          transition: { delay: 0.04 * i, duration: 0.25, ease: [0.22, 0.61, 0.36, 1] },
        };
  return (
    <div className="flex flex-col gap-3 p-3">
      <motion.section
        {...stagger(0)}
        className="ticks surface grid grid-cols-2 gap-x-6 gap-y-4 px-4 py-3 md:grid-cols-4 xl:grid-cols-8"
        aria-label="Fleet KPIs"
      >
        {f ? (
          <>
            <Stat label="assets" value={f.kpis.assets} hint="42 synthetic machines" />
            <Stat label="in alert" value={f.kpis.assets_alert} tone="vermilion" hint="risk index ≥ 45 or open high" />
            <Stat label="on watch" value={f.kpis.assets_watch} tone="amber" hint="risk index 18–45" />
            <Stat label="open incidents" value={f.kpis.open_incidents} hint="status open / investigating" />
            <Stat
              label="investigations"
              value={f.kpis.open_investigations}
              tone="cyan"
              hint="running or awaiting review"
            />
            <Stat label="incidents 12 mo" value={f.kpis.incidents_12m} hint={`to horizon ${fmtDate(f.data_horizon)}`} />
            <Stat
              label="downtime 12 mo"
              value={f.kpis.downtime_hours_12m}
              unit="h"
              digits={0}
              hint="sum of recorded downtime"
            />
            <Stat
              label="recurrence share"
              value={f.kpis.recurrence_share * 100}
              unit="%"
              digits={1}
              hint={`verified outcomes ${fmtPct(f.kpis.verified_outcome_share)}`}
            />
          </>
        ) : (
          Array.from({ length: 8 }, (_, i) => <Skeleton key={i} className="h-14" />)
        )}
      </motion.section>

      <div className="grid min-h-[560px] grid-cols-1 gap-3 xl:grid-cols-[minmax(0,1fr)_360px]">
        <motion.div {...stagger(1)} className="min-h-[520px]">
          <Hero />
        </motion.div>
        <div className="flex min-h-0 flex-col gap-3">
          <motion.div {...stagger(2)} className="min-h-0 flex-1">
            <Panel
              label="prevention"
              title="Attention ranking"
              className="h-full"
              bodyClassName="overflow-auto p-0"
              actions={
                <Tip content={f?.risk_method.note ?? ""}>
                  <span className="font-mono text-2xs text-dim">heuristic index</span>
                </Tip>
              }
            >
              {f ? (
                <ol>
                  {f.risk.slice(0, 9).map((r, i) => (
                    <li key={r.asset_id}>
                      <button
                        onClick={() => inspect({ kind: "asset", id: r.asset_id })}
                        className="group flex w-full items-center gap-2.5 border-b border-hairline/60 px-3 py-2 text-left hover:bg-raised/60"
                      >
                        <span className="w-4 font-mono text-2xs text-dim">{String(i + 1).padStart(2, "0")}</span>
                        <Led status={r.status === "alert" ? "alert" : r.status === "watch" ? "watch" : "ok"} />
                        <div className="min-w-0 flex-1">
                          <p className="truncate text-sm text-bone">
                            <span className="font-mono text-xs text-amber">{r.asset_id}</span> {r.name}
                          </p>
                          <p className="truncate font-mono text-2xs text-dim">
                            {r.factors[0]?.factor ?? "no recent events"}
                          </p>
                        </div>
                        <div className="w-16">
                          <div className="h-[3px] bg-hairline">
                            <div
                              className={cx(
                                "h-full",
                                r.status === "alert" ? "bg-vermilion" : r.status === "watch" ? "bg-ochre" : "bg-moss",
                              )}
                              style={{ width: `${r.risk_index}%` }}
                            />
                          </div>
                          <p className="mt-0.5 text-right font-mono text-2xs text-steel tnum">
                            {r.risk_index.toFixed(0)}
                          </p>
                        </div>
                      </button>
                    </li>
                  ))}
                </ol>
              ) : (
                <Skeleton className="m-3 h-64" />
              )}
            </Panel>
          </motion.div>
          <motion.div {...stagger(3)}>
            <Panel
              label="workflow"
              title="Open investigations"
              bodyClassName="p-0"
              actions={
                <Button size="sm" variant="ghost" onClick={() => nav("/investigations?new=1")}>
                  New
                </Button>
              }
            >
              {open.length === 0 ? (
                <EmptyState title="None open" body="Start an investigation from any incident." />
              ) : (
                open.map((i) => (
                  <button
                    key={i.investigation_id}
                    onClick={() => nav(`/investigations?inv=${i.investigation_id}`)}
                    className="flex w-full items-center gap-2 border-b border-hairline/60 px-3 py-2 text-left hover:bg-raised/60"
                  >
                    <Led
                      status={i.status === "running" ? "live" : i.status === "failed" ? "alert" : "watch"}
                      pulse={i.status === "running"}
                    />
                    <span className="font-mono text-xs text-amber">{i.investigation_id}</span>
                    <span className="font-mono text-xs text-steel">{i.incident_id}</span>
                    <span className="ml-auto font-mono text-2xs uppercase text-dim">{i.status.replace("_", " ")}</span>
                  </button>
                ))
              )}
            </Panel>
          </motion.div>
        </div>
      </div>

      <div className="grid grid-cols-1 gap-3 xl:grid-cols-[1.3fr_minmax(0,1fr)_0.9fr]">
        <motion.div {...stagger(4)}>
          <Panel label="trend" title="Incidents by month and severity">
            {f ? (
              <Chart
                option={monthOpt}
                height={230}
                name="incidents-by-month"
                zoomable
                ariaLabel="Stacked bar chart of incidents per month by severity"
              />
            ) : (
              <Skeleton className="h-[230px]" />
            )}
          </Panel>
        </motion.div>
        <motion.div {...stagger(5)}>
          <Panel label="outcomes" title="Intervention outcomes">
            {f ? (
              <Chart
                option={outcomeOpt}
                height={230}
                name="intervention-outcomes"
                ariaLabel="Bar chart of intervention outcome labels"
              />
            ) : (
              <Skeleton className="h-[230px]" />
            )}
          </Panel>
        </motion.div>
        <motion.div {...stagger(6)}>
          <Panel label="data quality" title="Coverage">
            {f ? (
              <ul className="space-y-3 pt-1">
                {[
                  ["Assets with vibration data", cov.assets_with_sensor_data, cov.assets_total],
                  ["Incidents with documents", cov.incidents_with_documents, cov.incidents_total],
                  ["Outcomes with verification source", cov.outcomes_with_verification_source, cov.outcomes_total],
                  ["Closed incidents with confirmed cause", cov.incidents_with_confirmed_cause, cov.closed_incidents],
                ].map(([k, a, b]) => (
                  <li key={k as string}>
                    <div className="flex items-baseline justify-between">
                      <span className="text-sm text-steel">{k}</span>
                      <span className="font-mono text-xs text-bone tnum">
                        {a}/{b} · {fmtPct((a as number) / Math.max(b as number, 1))}
                      </span>
                    </div>
                    <div className="mt-1 h-[3px] bg-hairline">
                      <div
                        className="h-full bg-cyan"
                        style={{ width: `${((a as number) / Math.max(b as number, 1)) * 100}%` }}
                      />
                    </div>
                  </li>
                ))}
                <li className="pt-1 text-xs text-dim">
                  Missing coverage is shown, not imputed. Absence of a later incident is never treated as a successful
                  repair.
                </li>
              </ul>
            ) : (
              <Skeleton className="h-[230px]" />
            )}
          </Panel>
        </motion.div>
      </div>

      <motion.div {...stagger(7)}>
        <Panel
          label="log"
          title="Most recent incidents"
          bodyClassName="p-0"
          actions={
            <Button
              size="sm"
              variant="ghost"
              icon={<ArrowUpRight className="h-3.5 w-3.5" />}
              onClick={() => nav("/memory")}
            >
              Failure memory
            </Button>
          }
        >
          <div className="grid grid-cols-1 divide-y divide-hairline/60 md:grid-cols-2 md:divide-y-0">
            {(f?.recent_incidents ?? []).map((i) => (
              <button
                key={i.incident_id}
                onClick={() => inspect({ kind: "incident", id: i.incident_id })}
                className="flex items-center gap-3 border-b border-hairline/60 px-3 py-2 text-left hover:bg-raised/60"
              >
                <span className="font-mono text-xs text-amber">{i.incident_id}</span>
                <span className="font-mono text-2xs text-dim">{fmtDate(i.observed_at)}</span>
                <span className="min-w-0 flex-1 truncate text-sm text-bone">{i.title}</span>
                <SeverityBadge value={i.severity} />
                <Badge tone={i.status === "closed" ? "neutral" : "amber"}>{i.status}</Badge>
              </button>
            ))}
          </div>
        </Panel>
      </motion.div>
      <p className="px-1 pb-2 font-mono text-2xs text-dim">
        Decision support only · all records synthetic · <OutcomeBadge value="unknown" /> outcomes are never counted as
        successes.
      </p>
    </div>
  );
}
