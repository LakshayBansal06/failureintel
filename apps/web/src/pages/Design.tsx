import { useMemo, useState } from "react";
import { useFleet, useIncidents } from "@/api/hooks";
import { Chart, chartTheme, type EOption } from "@/components/ui/Chart";
import { DataTable } from "@/components/ui/DataTable";
import { toast } from "@/components/ui/overlays";
import {
  Badge,
  Button,
  EmptyState,
  FieldLabel,
  Gauge,
  Kbd,
  Led,
  OutcomeBadge,
  Panel,
  ProvenanceBadge,
  Ruler,
  Scanline,
  Segmented,
  Select,
  SeverityBadge,
  Skeleton,
  Stat,
  Switch,
  Tabs,
  TabPanel,
} from "@/components/ui/primitives";
import { OUTCOME_ORDER, fmtMonth } from "@/lib/format";
import { useUi } from "@/store/ui";

const TOKENS = [
  ["obsidian", "#0B0D10", "page background"],
  ["graphite", "#111418", "rails, bars"],
  ["panel", "#161A1F", "panels"],
  ["raised", "#1C2127", "popovers, hover"],
  ["hairline", "#262C33", "1 px borders"],
  ["bone", "#E8E4DC", "primary text"],
  ["steel", "#9AA3AD", "secondary text"],
  ["dim", "#838C95", "tertiary text (AA-adjusted)"],
  ["amber", "#F2A23A", "forge amber — action, focus, selection"],
  ["cyan", "#4FD1C5", "cold cyan — telemetry, live, supports"],
  ["vermilion", "#E5533D", "critical, contradicts"],
  ["ochre", "#D9B13B", "caution"],
  ["moss", "#6BBF7A", "verified"],
  ["slate", "#7C8794", "unknown, synthetic"],
];

/** Living component library. Example data comes from the live API, not hardcoded numbers. */
export default function Design() {
  const fleet = useFleet();
  const incidents = useIncidents({});
  const theme = useUi((s) => s.theme);
  const [seg, setSeg] = useState("a");
  const [sw, setSw] = useState(true);
  const [sel, setSel] = useState<string>("motor");
  const [tab, setTab] = useState("one");
  const t = useMemo(() => chartTheme(), [theme]); // eslint-disable-line react-hooks/exhaustive-deps
  const opt = useMemo<EOption>(
    () =>
      fleet.data
        ? {
            xAxis: { type: "category", data: fleet.data.incidents_by_month.map((m) => fmtMonth(m.month)) },
            yAxis: { type: "value" },
            series: [
              {
                type: "line",
                data: fleet.data.incidents_by_month.map((m) => m.total),
                lineStyle: { color: t.cyan },
                itemStyle: { color: t.cyan },
                showSymbol: false,
                areaStyle: { color: t.a("--cyan", 0.08) },
              },
            ],
          }
        : {},
    [fleet.data, t],
  );
  return (
    <div className="space-y-3 p-3">
      <Panel label="tokens" title="Colour" bodyClassName="grid grid-cols-2 gap-2 p-3 md:grid-cols-4 xl:grid-cols-7">
        {TOKENS.map(([n, hex, use]) => (
          <div key={n} className="rounded-xs border border-hairline p-2">
            <div className="h-10 rounded-[1px] border border-hairline" style={{ background: `rgb(var(--${n}))` }} />
            <p className="mt-1 font-mono text-xs text-bone">--{n}</p>
            <p className="font-mono text-2xs text-dim">{hex}</p>
            <p className="text-2xs text-steel">{use}</p>
          </div>
        ))}
      </Panel>
      <div className="grid grid-cols-1 gap-3 xl:grid-cols-2">
        <Panel label="type" title="Typography" bodyClassName="space-y-2 p-3">
          <p className="font-display text-5xl font-semibold uppercase tracking-wide">Display 60</p>
          <p className="font-display text-3xl font-semibold uppercase">Barlow Condensed 34</p>
          <p className="text-lg">IBM Plex Sans 16 — interface copy</p>
          <p className="text-base text-steel">IBM Plex Sans 13 — body and tables</p>
          <p className="font-mono text-sm">IBM Plex Mono 12 — INC-0103 · 1 480 rpm · 4.52 mm/s · 2025-06-01</p>
          <p className="micro">micro label · 10 mono uppercase</p>
          <Ruler ticks={48} />
        </Panel>
        <Panel label="controls" title="Inputs & actions" bodyClassName="space-y-3 p-3">
          <div className="flex flex-wrap gap-2">
            <Button variant="primary" onClick={() => toast.ok("Primary action", "Toast system demo")}>
              Primary
            </Button>
            <Button onClick={() => toast.info("Secondary action")}>Secondary</Button>
            <Button variant="ghost" onClick={() => toast.info("Ghost action")}>
              Ghost
            </Button>
            <Button variant="danger" onClick={() => toast.error("Danger action", "Errors stay on screen longer")}>
              Danger
            </Button>
            <Button loading>Loading</Button>
          </div>
          <div className="grid grid-cols-3 gap-2">
            <div>
              <FieldLabel htmlFor="d-in">Text field</FieldLabel>
              <input id="d-in" className="field" placeholder="PMP-314" />
            </div>
            <div>
              <FieldLabel htmlFor="d-sel">Select</FieldLabel>
              <Select
                id="d-sel"
                label="Asset type"
                value={sel}
                onChange={setSel}
                options={["motor", "pump", "gearbox", "fan"].map((x) => ({ value: x, label: x }))}
              />
            </div>
            <div>
              <FieldLabel htmlFor="d-date">Date</FieldLabel>
              <input id="d-date" type="date" className="field" />
            </div>
          </div>
          <div className="flex items-center gap-4">
            <Segmented
              label="Segmented demo"
              value={seg}
              onChange={setSeg}
              options={[
                { value: "a", label: "Alpha" },
                { value: "b", label: "Bravo" },
                { value: "c", label: "Charlie" },
              ]}
            />
            <Switch label="Switch demo" checked={sw} onChange={setSw} />
            <span className="flex gap-1">
              <Kbd>Ctrl</Kbd>
              <Kbd>K</Kbd>
            </span>
          </div>
        </Panel>
        <Panel label="status" title="Badges, LEDs, outcomes" bodyClassName="space-y-3 p-3">
          <div className="flex flex-wrap gap-2">
            <ProvenanceBadge value="synthetic" />
            <ProvenanceBadge value="real_public" />
            <ProvenanceBadge value="user_uploaded" />
            <Badge tone="amber">amber</Badge>
            <Badge tone="cyan">cyan</Badge>
            <Badge tone="vermilion">vermilion</Badge>
          </div>
          <div className="flex flex-wrap gap-4">
            <Led status="ok" label="normal" />
            <Led status="watch" label="watch" />
            <Led status="alert" label="alert" />
            <Led status="live" label="live" pulse />
            <Led status="off" label="off" />
          </div>
          <div className="grid grid-cols-2 gap-1">
            {OUTCOME_ORDER.map((o) => (
              <OutcomeBadge key={o} value={o} />
            ))}
          </div>
          <div className="flex gap-4">
            {["low", "medium", "high", "critical"].map((s) => (
              <SeverityBadge key={s} value={s} />
            ))}
          </div>
        </Panel>
        <Panel
          label="instruments"
          title="Gauges & numerals (live data)"
          bodyClassName="flex flex-wrap items-center gap-6 p-3"
        >
          {fleet.data ? (
            <>
              <Gauge value={fleet.data.risk[0]?.risk_index ?? 0} max={100} label="Highest risk index" />
              <Stat label="open incidents" value={fleet.data.kpis.open_incidents} />
              <Stat
                label="recurrence share"
                value={fleet.data.kpis.recurrence_share * 100}
                unit="%"
                digits={1}
                tone="amber"
              />
            </>
          ) : (
            <Skeleton className="h-24 w-full" />
          )}
        </Panel>
      </div>
      <Panel bodyClassName="flex min-h-[320px] flex-col p-0">
        <Tabs
          value={tab}
          onChange={setTab}
          tabs={[
            { value: "one", label: "Chart" },
            { value: "two", label: "Table" },
            { value: "three", label: "States" },
          ]}
        >
          <TabPanel value="one" className="p-3">
            {fleet.data ? (
              <Chart
                option={opt}
                height={240}
                name="design-chart"
                ariaLabel="Example line chart of incidents per month"
              />
            ) : (
              <Skeleton className="h-60" />
            )}
          </TabPanel>
          <TabPanel value="two" className="p-0">
            <DataTable
              name="design-table"
              rows={(incidents.data?.items ?? []).slice(0, 60)}
              rowId={(r) => r.incident_id}
              height={240}
              columns={[
                { key: "incident_id", header: "Incident", width: 100 },
                { key: "title", header: "Title" },
                { key: "severity", header: "Severity", width: 100 },
              ]}
            />
          </TabPanel>
          <TabPanel value="three" className="grid grid-cols-3 gap-3 p-3">
            <div className="surface">
              <Scanline />
              <Skeleton className="m-3 h-24" />
            </div>
            <div className="surface">
              <EmptyState title="Empty state" body="Explains why there is nothing and what to do." />
            </div>
            <div className="surface p-3">
              <p className="micro text-vermilion">fault</p>
              <p className="text-sm text-steel">Error states name the failure and offer a retry.</p>
            </div>
          </TabPanel>
        </Tabs>
      </Panel>
    </div>
  );
}
