import { BarChart, HeatmapChart, LineChart, PieChart, ScatterChart } from "echarts/charts";
import {
  DataZoomComponent,
  GridComponent,
  LegendComponent,
  MarkAreaComponent,
  MarkLineComponent,
  MarkPointComponent,
  TooltipComponent,
  VisualMapComponent,
} from "echarts/components";
import * as echarts from "echarts/core";
import { CanvasRenderer } from "echarts/renderers";
import { ImageDown, ZoomOut } from "lucide-react";
import { useEffect, useMemo, useRef } from "react";
import { cssColor } from "@/lib/format";
import { useUi } from "@/store/ui";
import { IconButton } from "./primitives";

echarts.use([
  LineChart,
  BarChart,
  ScatterChart,
  HeatmapChart,
  PieChart,
  GridComponent,
  TooltipComponent,
  LegendComponent,
  DataZoomComponent,
  MarkLineComponent,
  MarkAreaComponent,
  MarkPointComponent,
  VisualMapComponent,
  CanvasRenderer,
]);

export type EOption = echarts.EChartsCoreOption;

/** Theme derived from CSS variables so charts follow dark/paper themes. */
export function chartTheme() {
  const c = (v: string, a = 1) => cssColor(v, a);
  return {
    bone: c("--bone"),
    steel: c("--steel"),
    dim: c("--dim"),
    hairline: c("--hairline"),
    amber: c("--amber"),
    cyan: c("--cyan"),
    vermilion: c("--vermilion"),
    ochre: c("--ochre"),
    moss: c("--moss"),
    slate: c("--slate"),
    panel: c("--panel"),
    raised: c("--raised"),
    grid: c("--grid-line", 0.06),
    a: c,
  };
}

/** `theme` keys the memo: CSS variables change with it. */
export function baseOption(_theme?: string): EOption {
  const t = chartTheme();
  const axis = {
    axisLine: { lineStyle: { color: t.hairline } },
    axisTick: { lineStyle: { color: t.hairline }, length: 3 },
    axisLabel: { color: t.dim, fontFamily: "IBM Plex Mono", fontSize: 10 },
    splitLine: { lineStyle: { color: t.grid } },
    nameTextStyle: { color: t.dim, fontFamily: "IBM Plex Mono", fontSize: 10 },
  };
  return {
    animationDuration: 450,
    animationEasing: "cubicOut",
    textStyle: { fontFamily: "IBM Plex Sans", color: t.steel },
    grid: { left: 44, right: 14, top: 18, bottom: 26 },
    tooltip: {
      trigger: "axis",
      backgroundColor: t.raised,
      borderColor: t.hairline,
      borderWidth: 1,
      padding: [6, 8],
      textStyle: { color: t.bone, fontFamily: "IBM Plex Mono", fontSize: 11 },
      axisPointer: { lineStyle: { color: t.amber, width: 1, type: "dashed" }, crossStyle: { color: t.amber } },
    },
    legend: {
      textStyle: { color: t.steel, fontFamily: "IBM Plex Mono", fontSize: 10 },
      itemWidth: 10,
      itemHeight: 6,
      icon: "rect",
    },
    xAxis: axis,
    yAxis: axis,
  };
}

function merge(base: Record<string, unknown>, over: Record<string, unknown>): Record<string, unknown> {
  const out: Record<string, unknown> = { ...base };
  for (const [k, v] of Object.entries(over)) {
    const b = base[k];
    if (Array.isArray(v) && b && !Array.isArray(b) && typeof b === "object") {
      out[k] = v.map((x) =>
        x && typeof x === "object" && !Array.isArray(x)
          ? merge(b as Record<string, unknown>, x as Record<string, unknown>)
          : x,
      );
    } else if (v && typeof v === "object" && !Array.isArray(v) && b && typeof b === "object" && !Array.isArray(b)) {
      out[k] = merge(b as Record<string, unknown>, v as Record<string, unknown>);
    } else out[k] = v;
  }
  return out;
}

export function Chart({
  option,
  height = 220,
  name = "chart",
  onEvents,
  zoomable = false,
  ariaLabel,
  className,
}: {
  option: EOption;
  height?: number | string;
  name?: string;
  onEvents?: Record<string, (p: unknown, chart: echarts.ECharts) => void>;
  zoomable?: boolean;
  ariaLabel: string;
  className?: string;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const chart = useRef<echarts.ECharts | null>(null);
  const theme = useUi((s) => s.theme);
  const merged = useMemo(
    () => merge(baseOption(theme) as Record<string, unknown>, option as Record<string, unknown>),
    [option, theme],
  );

  useEffect(() => {
    if (!ref.current) return;
    const c = echarts.init(ref.current, undefined, { renderer: "canvas" });
    chart.current = c;
    const ro = new ResizeObserver(() => c.resize());
    ro.observe(ref.current);
    return () => {
      ro.disconnect();
      c.dispose();
      chart.current = null;
    };
  }, []);

  useEffect(() => {
    const c = chart.current;
    if (c && !c.isDisposed()) c.setOption(merged, { notMerge: true, lazyUpdate: true });
  }, [merged]);

  useEffect(() => {
    const c = chart.current;
    if (!c || !onEvents) return;
    const entries = Object.entries(onEvents);
    entries.forEach(([ev, fn]) => c.on(ev, (p: unknown) => fn(p, c)));
    return () => {
      if (!c.isDisposed()) entries.forEach(([ev]) => c.off(ev));
    };
  }, [onEvents]);

  const exportPng = () => {
    const c = chart.current;
    if (!c) return;
    const url = c.getDataURL({ type: "png", pixelRatio: 2, backgroundColor: cssColor("--panel") });
    const a = document.createElement("a");
    a.href = url;
    a.download = `${name}.png`;
    a.click();
  };
  const resetZoom = () => chart.current?.dispatchAction({ type: "dataZoom", start: 0, end: 100 });

  return (
    <div className={className}>
      <div className="relative">
        <div className="absolute right-0 top-0 z-10 flex gap-0.5 opacity-70 transition-opacity hover:opacity-100">
          {zoomable && (
            <IconButton label="Reset zoom" onClick={resetZoom}>
              <ZoomOut />
            </IconButton>
          )}
          <IconButton label="Export PNG" onClick={exportPng}>
            <ImageDown />
          </IconButton>
        </div>
        <div ref={ref} role="img" aria-label={ariaLabel} style={{ height, width: "100%" }} />
      </div>
    </div>
  );
}
