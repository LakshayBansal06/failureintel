import { History as HistoryIcon } from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import { useSearch, useSensorFiles, useSpectrum, useWaterfall, useWindows, useModels } from "@/api/hooks";
import type { SearchResult } from "@/api/types";
import { Chart, chartTheme, type EOption } from "@/components/ui/Chart";
import { DataTable } from "@/components/ui/DataTable";
import { toast } from "@/components/ui/overlays";
import {
  Badge,
  Button,
  EmptyState,
  ErrorState,
  Led,
  Panel,
  ProvenanceBadge,
  Segmented,
  Skeleton,
  Tabs,
  TabPanel,
} from "@/components/ui/primitives";
import { ResultList } from "@/components/SearchResults";
import { cx, fmtDate, fmtNum, humanize } from "@/lib/format";
import { useUi } from "@/store/ui";
import { CanvasHost } from "@/three/CanvasHost";
import { MARKERS, WaterfallScene } from "@/three/Waterfall";

const CLASS_TERMS: Record<string, string> = {
  outer_race: "outer race defect BPFO impacting",
  inner_race: "inner race defect BPFI",
  rolling_element: "rolling element defect BSF",
  unbalance: "unbalance 1x vibration",
  misalignment: "misalignment 2x axial vibration",
  healthy: "high vibration",
};

export default function Sensors() {
  const files = useSensorFiles();
  const focus = useUi((s) => s.focusAsset);
  const setFocus = useUi((s) => s.setFocusAsset);
  const theme = useUi((s) => s.theme);
  const asset =
    focus && files.data?.some((f) => f.asset_id === focus)
      ? focus
      : (files.data?.find((f) => f.scenario_kind === "degrading")?.asset_id ?? files.data?.[0]?.asset_id ?? null);
  const [band, setBand] = useState<"1000" | "4096">("1000");
  const win = useWindows(asset);
  const wf = useWaterfall(asset, Number(band));
  const models = useModels();
  const n = win.data?.windows.length ?? 0;
  const [range, setRange] = useState<[number, number]>([0, 0]);
  const [sel, setSel] = useState(0);
  useEffect(() => {
    if (n) {
      setRange([0, n - 1]);
      setSel(n - 1);
    }
  }, [asset, n]);
  const spec = useSpectrum(asset, sel);
  const search = useSearch();
  const [similar, setSimilar] = useState<SearchResult[] | null>(null);
  const t = useMemo(() => chartTheme(), [theme]); // eslint-disable-line react-hooks/exhaustive-deps
  const ws = useMemo(() => win.data?.windows ?? [], [win.data]);
  const w = ws[sel];

  const trendOpt = useMemo<EOption>(() => {
    if (!ws.length) return {};
    const x = ws.map((d) => fmtDate(d.t));
    const flagged = ws.map((d, i) => (d.anomaly_flag || d.threshold_flag ? i : -1)).filter((i) => i >= 0);
    return {
      grid: [
        { left: 48, right: 46, top: 26, height: "38%" },
        { left: 48, right: 46, top: "58%", height: "26%" },
      ],
      legend: { top: 0, left: 0 },
      tooltip: { trigger: "axis" },
      axisPointer: { link: [{ xAxisIndex: "all" }] },
      xAxis: [
        { type: "category", data: x, gridIndex: 0, axisLabel: { show: false } },
        { type: "category", data: x, gridIndex: 1, axisLabel: { interval: Math.ceil(ws.length / 6) } },
      ],
      yAxis: [
        { type: "value", gridIndex: 0, name: "g", scale: true },
        { type: "value", gridIndex: 0, name: "kurt.", position: "right", scale: true, splitLine: { show: false } },
        { type: "value", gridIndex: 1, name: "°C", scale: true },
        { type: "value", gridIndex: 1, name: "crest", position: "right", scale: true, splitLine: { show: false } },
      ],
      dataZoom: [
        { type: "inside", xAxisIndex: [0, 1], startValue: range[0], endValue: range[1] },
        {
          type: "slider",
          xAxisIndex: [0, 1],
          bottom: 4,
          height: 16,
          startValue: range[0],
          endValue: range[1],
          borderColor: t.hairline,
          fillerColor: t.a("--amber", 0.14),
          handleStyle: { color: t.amber },
          textStyle: { color: t.dim },
        },
      ],
      series: [
        {
          name: "RMS",
          type: "line",
          showSymbol: false,
          data: ws.map((d) => d.features.rms),
          lineStyle: { color: t.cyan, width: 1.4 },
          itemStyle: { color: t.cyan },
          markArea: {
            silent: true,
            itemStyle: { color: t.a("--vermilion", 0.1) },
            data: flagged.map((i) => [{ xAxis: x[i] }, { xAxis: x[Math.min(i + 1, x.length - 1)] }]),
          },
          markLine: {
            symbol: "none",
            silent: true,
            lineStyle: { color: t.amber, type: "solid" },
            label: { show: false },
            data: [{ xAxis: x[sel] }],
          },
        },
        {
          name: "RMS 7-window mean",
          type: "line",
          showSymbol: false,
          data: ws.map((d) => d.rms_rolling7),
          lineStyle: { color: t.bone, width: 1, type: "dashed" },
          itemStyle: { color: t.bone },
        },
        {
          name: "Kurtosis",
          type: "line",
          yAxisIndex: 1,
          showSymbol: false,
          data: ws.map((d) => d.features.kurtosis),
          lineStyle: { color: t.amber, width: 1.2 },
          itemStyle: { color: t.amber },
        },
        {
          name: "Temperature",
          type: "line",
          xAxisIndex: 1,
          yAxisIndex: 2,
          showSymbol: false,
          data: ws.map((d) => d.temperature_c),
          lineStyle: { color: t.vermilion, width: 1.2 },
          itemStyle: { color: t.vermilion },
        },
        {
          name: "Crest factor",
          type: "line",
          xAxisIndex: 1,
          yAxisIndex: 3,
          showSymbol: false,
          data: ws.map((d) => d.features.crest),
          lineStyle: { color: t.ochre, width: 1 },
          itemStyle: { color: t.ochre },
        },
      ],
    };
  }, [ws, range, sel, t]);

  const onTrend = useMemo(
    () => ({
      datazoom: (_: unknown, c: { getOption: () => { dataZoom: { startValue?: number; endValue?: number }[] } }) => {
        const dz = c.getOption().dataZoom[0];
        if (dz.startValue != null && dz.endValue != null) setRange([dz.startValue, dz.endValue]);
      },
      click: (p: unknown) => {
        const i = (p as { dataIndex?: number }).dataIndex;
        if (i != null) setSel(i);
      },
    }),
    [],
  ) as never;

  const specOpt = useCallback(
    (kind: "spectrum" | "envelope"): EOption => {
      if (!spec.data) return {};
      const d = spec.data[kind];
      const ff = spec.data.fault_frequencies;
      const lines = MARKERS.flatMap((m) =>
        (ff[m.key] ? m.mult : []).map((k) => ({
          xAxis: m.key === "bsf" ? ff[m.key] * k : ff[m.key] * k,
          name: `${m.label}${k > 1 ? ` ×${k}` : ""}`,
          lineStyle: { color: t.a(m.cssVar), type: "dashed", width: 1 },
        })),
      ).filter((l) => l.xAxis <= d.f[d.f.length - 1]);
      return {
        grid: { left: 46, right: 10, top: 14, bottom: 34 },
        tooltip: { trigger: "axis", valueFormatter: (v: number) => v.toFixed(4) },
        xAxis: {
          type: "value",
          name: "Hz",
          nameLocation: "end",
          min: 0,
          max: kind === "envelope" ? 600 : Number(band),
        },
        yAxis: { type: "value", name: kind === "envelope" ? "env. g" : "g" },
        dataZoom: [{ type: "inside" }],
        series: [
          {
            type: "line",
            showSymbol: false,
            data: d.f.map((f, i) => [f, d.a[i]]),
            lineStyle: { color: kind === "envelope" ? t.amber : t.cyan, width: 1 },
            areaStyle: { color: t.a(kind === "envelope" ? "--amber" : "--cyan", 0.08) },
            markLine: {
              symbol: "none",
              label: { show: true, formatter: "{b}", color: t.dim, fontSize: 9, fontFamily: "IBM Plex Mono" },
              data: lines,
            },
          },
        ],
      };
    },
    [spec.data, t, band],
  );

  const findSimilar = async () => {
    if (!w || !asset) return;
    const cls = w.predicted_class ?? "healthy";
    const query = `${asset} ${CLASS_TERMS[cls] ?? ""} bearing vibration kurtosis ${w.features.kurtosis.toFixed(1)} temperature rise`;
    try {
      const r = await search.mutateAsync({ query, as_of: w.t, k: 12, config: "B5", asset_id: asset });
      setSimilar(r.results as unknown as SearchResult[]);
    } catch (e) {
      toast.error("Retrieval failed", (e as Error).message);
    }
  };

  const [tab, setTab] = useState("spectrum");
  if (files.error) return <ErrorState error={files.error} onRetry={() => files.refetch()} />;
  const ifModel = models.data?.find((m) => m.kind === "anomaly");
  const flags = ws.map((d) => d.anomaly_flag || d.threshold_flag);

  return (
    <div className="grid h-full min-h-[820px] grid-cols-1 gap-3 p-3 xl:grid-cols-[250px_minmax(0,1fr)_380px]">
      <Panel label="monitored assets" title="Vibration" bodyClassName="overflow-auto p-0">
        {!files.data ? (
          <Skeleton className="m-3 h-96" />
        ) : (
          <ul aria-label="Monitored assets">
            {files.data.map((f) => (
              <li key={f.sensor_file_id}>
                <button
                  onClick={() => setFocus(f.asset_id)}
                  aria-current={asset === f.asset_id}
                  className={cx(
                    "w-full border-b border-hairline/60 px-3 py-2 text-left transition-colors",
                    asset === f.asset_id
                      ? "bg-amber/[0.07] shadow-[inset_2px_0_0_rgb(var(--amber))]"
                      : "hover:bg-raised/60",
                  )}
                >
                  <div className="flex items-center gap-2">
                    <Led status={f.latest?.anomaly ? "alert" : "ok"} />
                    <span className="font-mono text-xs text-bone">{f.asset_id}</span>
                    <Badge
                      tone={
                        f.scenario_kind === "failed" || f.scenario_kind === "run_to_failure"
                          ? "vermilion"
                          : f.scenario_kind === "degrading"
                            ? "ochre"
                            : f.scenario_kind === "control"
                              ? "cyan"
                              : "moss"
                      }
                    >
                      {f.scenario_kind.replace(/_/g, " ")}
                    </Badge>
                    <span className="ml-auto font-mono text-2xs text-dim">{f.events} ev</span>
                  </div>
                  <p className="mt-0.5 flex items-center gap-1.5 truncate text-xs text-steel">
                    {f.provenance === "real_public" && <ProvenanceBadge value={f.provenance} />}
                    <span className="truncate">{f.asset_name}</span>
                  </p>
                  <p className="font-mono text-2xs text-dim">
                    {f.bearing} · κ {fmtNum(f.latest?.kurtosis, 1)} · {fmtNum(f.latest?.velocity_rms_mm_s, 1)} mm/s
                  </p>
                </button>
              </li>
            ))}
          </ul>
        )}
      </Panel>

      <div className="flex min-h-0 flex-col gap-3">
        <Panel
          label="spectral waterfall"
          title={asset ? `${asset} · DE accelerometer` : "Waterfall"}
          className="min-h-[400px] flex-[1.15]"
          bodyClassName="relative p-0"
          actions={
            <>
              <ProvenanceBadge value={win.data?.sensor_file.provenance} />
              <Segmented
                label="Frequency band"
                value={band}
                onChange={setBand}
                options={[
                  { value: "1000", label: "0–1 kHz" },
                  { value: "4096", label: "0–4 kHz" },
                ]}
              />
            </>
          }
        >
          {wf.data && ws.length ? (
            <CanvasHost
              scene="sensor-waterfall"
              label={`3D FFT waterfall for ${asset}: frequency by time by amplitude, with bearing fault frequency markers`}
              className="absolute inset-0"
              camera={{ position: [11, 9, 15], fov: 40 }}
              shadows={false}
              fallback={<EmptyState title="WebGL unavailable" body="Use the trend and spectrum charts." />}
            >
              {(p) => (
                <WaterfallScene {...p} data={wf.data!} range={range} selected={sel} flags={flags} onSelect={setSel} />
              )}
            </CanvasHost>
          ) : (
            <Skeleton className="absolute inset-3" />
          )}
          <div className="pointer-events-none absolute left-3 top-3 rounded-xs border border-hairline bg-obsidian/75 p-2 backdrop-blur">
            <p className="micro">log₁₀ amplitude</p>
            <div
              className="mt-1 h-2 w-36"
              style={{ background: "linear-gradient(90deg,#17525c,#4fd1c5,#f2a23a,#e5533d)" }}
              aria-hidden
            />
            <p className="mt-1 font-mono text-2xs text-dim">click surface to select a capture · ■ = anomaly flag</p>
          </div>
        </Panel>
        <Panel
          label="linked trends"
          title="Condition indicators"
          actions={<span className="font-mono text-2xs text-dim">drag the slider to brush a time range</span>}
        >
          {ws.length ? (
            <Chart
              option={trendOpt}
              height={250}
              name={`trend-${asset}`}
              zoomable
              onEvents={onTrend}
              ariaLabel="Trend of RMS, kurtosis, temperature and crest factor with anomaly bands"
            />
          ) : (
            <Skeleton className="h-[250px]" />
          )}
          <p className="mt-1 font-mono text-2xs text-dim tnum">
            range {fmtDate(ws[range[0]]?.t)} → {fmtDate(ws[range[1]]?.t)} · {range[1] - range[0] + 1} captures ·{" "}
            {flags.slice(range[0], range[1] + 1).filter(Boolean).length} flagged
          </p>
        </Panel>
      </div>

      <div className="flex min-h-0 flex-col gap-3">
        <Panel
          label="capture"
          title={w ? fmtDate(w.t) : "—"}
          bodyClassName="flex min-h-0 flex-col p-0"
          className="min-h-[430px]"
        >
          <Tabs
            value={tab}
            onChange={setTab}
            tabs={[
              { value: "spectrum", label: "Spectrum" },
              { value: "envelope", label: "Envelope" },
              { value: "model", label: "Model" },
              { value: "events", label: "Events", count: win.data?.events.length },
            ]}
          >
            <TabPanel value="spectrum" className="p-2">
              {spec.data ? (
                <Chart
                  option={specOpt("spectrum")}
                  height={240}
                  name={`spectrum-${asset}-${sel}`}
                  ariaLabel="Amplitude spectrum with fault frequency markers"
                />
              ) : (
                <Skeleton className="h-[240px]" />
              )}
              <p className="px-1 text-xs text-dim">
                Dashed lines: shaft orders and bearing defect frequencies for the installed{" "}
                {String(win.data?.sensor_file.scenario.bearing ?? "")}.
              </p>
            </TabPanel>
            <TabPanel value="envelope" className="p-2">
              {spec.data ? (
                <Chart
                  option={specOpt("envelope")}
                  height={240}
                  name={`envelope-${asset}-${sel}`}
                  ariaLabel="Envelope spectrum (2–3.8 kHz demodulation) with fault markers"
                />
              ) : (
                <Skeleton className="h-[240px]" />
              )}
              <p className="px-1 text-xs text-dim">
                Envelope demodulated from the resonance band (2.0–3.8 kHz on simulated runs, 3–8 kHz on the NASA rig);
                localized defects appear as peaks at their defect frequency.
              </p>
            </TabPanel>
            <TabPanel value="model" className="space-y-3 p-3">
              {w && (
                <>
                  <div className="grid grid-cols-2 gap-2 text-sm">
                    <div>
                      <p className="micro">isolation forest</p>
                      <p className={cx("font-mono", w.anomaly_flag ? "text-vermilion" : "text-moss")}>
                        {w.anomaly_flag ? "▲ anomalous" : "● nominal"} · {fmtNum(w.anomaly_score, 3)}
                      </p>
                      <p className="font-mono text-2xs text-dim">
                        q0.99 of healthy training scores · features vs own early life
                      </p>
                    </div>
                    <div>
                      <p className="micro">learned-limit detector</p>
                      <p className={cx("font-mono", w.threshold_flag ? "text-vermilion" : "text-moss")}>
                        {w.threshold_flag ? "▲ exceeded" : "● within"}
                      </p>
                      <p className="font-mono text-2xs text-dim">any feature above its learned limit vs own baseline</p>
                    </div>
                  </div>
                  <div>
                    <p className="micro mb-1">random forest class scores (uncalibrated)</p>
                    {Object.entries(w.class_proba)
                      .sort((a, b) => b[1] - a[1])
                      .map(([k, v]) => (
                        <div key={k} className="grid grid-cols-[110px_minmax(0,1fr)_40px] items-center gap-2">
                          <span className="font-mono text-2xs text-steel">{humanize(k)}</span>
                          <span className="h-[5px] bg-hairline">
                            <span
                              className={cx("block h-full", k === w.predicted_class ? "bg-amber" : "bg-slate")}
                              style={{ width: `${v * 100}%` }}
                            />
                          </span>
                          <span className="text-right font-mono text-2xs tnum">{v.toFixed(2)}</span>
                        </div>
                      ))}
                  </div>
                  {ifModel && (
                    <p className="text-xs text-dim">
                      Model {ifModel.model_id} · trained on a randomized SYNTHETIC corpus · tested on held-out runs{" "}
                      {(ifModel.data_split as { test_assets?: string[] }).test_assets?.join(", ")} · test F1{" "}
                      {fmtNum((ifModel.metrics as { test_f1?: number }).test_f1, 2)}. Scores are uncalibrated.
                    </p>
                  )}
                  <p className="font-mono text-2xs text-dim">
                    {w.label_synthetic
                      ? `synthetic ground-truth label for this capture: ${w.label_synthetic}`
                      : "no per-capture label (real data documents only the end-of-test failure)"}
                  </p>
                </>
              )}
            </TabPanel>
            <TabPanel value="events" className="p-0">
              <DataTable
                name={`sensor-events-${asset}`}
                rows={win.data?.events ?? []}
                rowId={(e) => e.event_id}
                height={300}
                onRowClick={(e) => {
                  const i = ws.findIndex((x) => x.t >= e.t_start);
                  if (i >= 0) {
                    setSel(i);
                    setRange([Math.max(0, i - 5), Math.min(n - 1, ws.findIndex((x) => x.t >= e.t_end) + 3 || n - 1)]);
                  }
                }}
                columns={[
                  {
                    key: "t_start",
                    header: "Start",
                    width: 92,
                    cell: (e) => <span className="font-mono text-xs">{fmtDate(e.t_start)}</span>,
                  },
                  { key: "event_type", header: "Event" },
                  { key: "severity", header: "Sev.", width: 70 },
                  {
                    key: "score",
                    header: "Score",
                    width: 64,
                    align: "right",
                    cell: (e) => <span className="font-mono text-xs">{e.score.toFixed(2)}</span>,
                  },
                ]}
              />
            </TabPanel>
          </Tabs>
        </Panel>
        <Panel
          label="retrieval"
          title="Similar historical cases"
          className="min-h-0 flex-1"
          bodyClassName="overflow-auto p-0"
          actions={
            <Button
              size="sm"
              variant="primary"
              icon={<HistoryIcon className="h-3.5 w-3.5" />}
              loading={search.isPending}
              disabled={!w}
              onClick={findSimilar}
            >
              For this window
            </Button>
          }
        >
          {similar ? (
            <ResultList results={similar} />
          ) : (
            <EmptyState
              title="No query yet"
              body="Retrieve prior incidents and documents similar to the selected capture, using only records known at that time."
            />
          )}
        </Panel>
      </div>
    </div>
  );
}
