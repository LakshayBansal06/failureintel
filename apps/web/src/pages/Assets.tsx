import { ChevronRight, Expand, Shrink } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { useAsset, useAssetHistory, useAssets, useIncidents } from "@/api/hooks";
import type { AssetListItem, Component } from "@/api/types";
import { DataTable } from "@/components/ui/DataTable";
import {
  Badge,
  Button,
  EmptyState,
  ErrorState,
  Led,
  OutcomeBadge,
  Panel,
  ProvenanceBadge,
  Segmented,
  SeverityBadge,
  Skeleton,
  Tabs,
  TabPanel,
} from "@/components/ui/primitives";
import { cx, fmtDate, humanize, toTs } from "@/lib/format";
import { useUi } from "@/store/ui";
import { CanvasHost } from "@/three/CanvasHost";
import { MachineAssemblyScene, type CameraPreset, type PartSpec } from "@/three/MachineAssembly";

const keyOf = (c: { component_type: string; position: string }) => `${c.component_type}:${c.position ?? ""}`;

function Tree({
  assets,
  selected,
  onSelect,
}: {
  assets: AssetListItem[];
  selected: string | null;
  onSelect: (id: string) => void;
}) {
  const [q, setQ] = useState("");
  const [closed, setClosed] = useState<Record<string, boolean>>({});
  const lines = useMemo(() => {
    const m = new Map<string, AssetListItem[]>();
    assets
      .filter((a) => !q || `${a.asset_id} ${a.name} ${a.model}`.toLowerCase().includes(q.toLowerCase()))
      .forEach((a) => m.set(a.line_id, [...(m.get(a.line_id) ?? []), a]));
    return [...m.entries()].sort();
  }, [assets, q]);
  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="p-2">
        <label className="sr-only" htmlFor="tree-filter">
          Filter assets
        </label>
        <input
          id="tree-filter"
          value={q}
          onChange={(e) => setQ(e.target.value)}
          placeholder="Filter assets…"
          className="field h-7 text-sm"
        />
      </div>
      <div role="tree" aria-label="Site hierarchy" className="min-h-0 flex-1 overflow-auto px-1 pb-2">
        <p className="micro px-2 pb-1">S-KW · Kestrel Works (synthetic)</p>
        {lines.map(([line, items]) => (
          <div key={line} role="treeitem" aria-expanded={!closed[line]} aria-selected={false}>
            <button
              className="flex h-7 w-full items-center gap-1 px-1.5 text-left text-sm text-steel hover:text-bone"
              onClick={() => setClosed((c) => ({ ...c, [line]: !c[line] }))}
            >
              <ChevronRight
                className={cx("h-3.5 w-3.5 transition-transform", !closed[line] && "rotate-90")}
                aria-hidden
              />
              <span className="font-mono text-xs">{line}</span>
              <span className="ml-auto font-mono text-2xs text-dim">{items.length}</span>
            </button>
            {!closed[line] && (
              <div role="group">
                {items.map((a) => (
                  <button
                    key={a.asset_id}
                    role="treeitem"
                    aria-selected={selected === a.asset_id}
                    onClick={() => onSelect(a.asset_id)}
                    className={cx(
                      "flex h-7 w-full items-center gap-2 rounded-xs pl-6 pr-2 text-left transition-colors",
                      selected === a.asset_id
                        ? "bg-amber/10 text-bone"
                        : "text-steel hover:bg-raised/60 hover:text-bone",
                    )}
                  >
                    <Led status={a.health === "alert" ? "alert" : a.health === "watch" ? "watch" : "ok"} />
                    <span className="font-mono text-xs">{a.asset_id}</span>
                    <span className={cx("truncate text-xs", selected === a.asset_id ? "text-steel" : "text-dim")}>
                      {a.asset_type}
                    </span>
                    {a.sensor_monitored && (
                      <span className="ml-auto font-mono text-2xs text-cyan" title="vibration data available">
                        ≈
                      </span>
                    )}
                  </button>
                ))}
              </div>
            )}
          </div>
        ))}
      </div>
    </div>
  );
}

function ConfigTimeline({
  history,
  incidents,
  onIncident,
}: {
  history: Component[];
  incidents: { incident_id: string; observed_at: string; component_id: string | null; severity: string }[];
  onIncident: (id: string) => void;
}) {
  const rows = useMemo(() => {
    const m = new Map<string, Component[]>();
    history.forEach((c) => m.set(keyOf(c), [...(m.get(keyOf(c)) ?? []), c]));
    return [...m.entries()];
  }, [history]);
  const t0 = Math.min(...history.map((c) => toTs(c.valid_from)), toTs("2022-06-01"));
  const t1 = Date.now();
  const x = (iso: string) => ((toTs(iso) - t0) / (t1 - t0)) * 100;
  const years: number[] = [];
  for (let y = new Date(t0).getUTCFullYear() + 1; y <= new Date(t1).getUTCFullYear(); y++) years.push(y);
  return (
    <div className="text-sm" role="table" aria-label="Configuration history (valid_from / valid_to)">
      <div className="relative ml-[150px] h-5 border-b border-hairline" aria-hidden>
        {years.map((y) => (
          <span
            key={y}
            className="absolute top-0 font-mono text-2xs text-dim"
            style={{ left: `${x(`${y}-01-01T00:00:00`)}%` }}
          >
            {y}
          </span>
        ))}
      </div>
      {rows.map(([k, versions]) => (
        <div key={k} role="row" className="flex items-center border-b border-hairline/50">
          <div role="rowheader" className="w-[150px] shrink-0 truncate py-1.5 pr-2 font-mono text-xs text-steel">
            {humanize(k.replace(":", " "))}
          </div>
          <div role="cell" className="relative h-7 flex-1">
            {years.map((y) => (
              <span
                key={y}
                aria-hidden
                className="absolute inset-y-0 border-l border-hairline/40"
                style={{ left: `${x(`${y}-01-01T00:00:00`)}%` }}
              />
            ))}
            {versions.map((c, i) => {
              const l = Math.max(0, x(c.valid_from));
              const r = c.valid_to ? x(c.valid_to) : 100;
              return (
                <div
                  key={c.component_id}
                  title={`${c.component_id} · ${c.part_number || c.component_type} · ${fmtDate(c.valid_from)} → ${c.valid_to ? fmtDate(c.valid_to) : "current"}`}
                  className={cx(
                    "absolute top-1.5 h-4 overflow-hidden rounded-[1px] border px-1 font-mono text-2xs leading-[14px]",
                    c.valid_to ? "border-slate/60 bg-slate/15 text-steel" : "border-amber/60 bg-amber/10 text-amber",
                  )}
                  style={{ left: `${l}%`, width: `${Math.max(r - l, 0.4)}%` }}
                >
                  v{i + 1} {c.part_number}
                </div>
              );
            })}
            {incidents
              .filter((i) => i.component_id && versions.some((v) => v.component_id === i.component_id))
              .map((i) => (
                <button
                  key={i.incident_id}
                  onClick={() => onIncident(i.incident_id)}
                  title={`${i.incident_id} · ${fmtDate(i.observed_at)}`}
                  aria-label={`Incident ${i.incident_id} on ${fmtDate(i.observed_at)}`}
                  className={cx(
                    "absolute top-0 h-7 w-[3px] -translate-x-1/2 hover:w-[5px]",
                    i.severity === "critical" || i.severity === "high" ? "bg-vermilion" : "bg-ochre",
                  )}
                  style={{ left: `${x(i.observed_at)}%` }}
                />
              ))}
          </div>
        </div>
      ))}
      <p className="mt-2 font-mono text-2xs text-dim">
        Bars: configuration validity (amber = installed now). Ticks: incidents on that component version (vermilion =
        high/critical). Historical configuration is never overwritten.
      </p>
    </div>
  );
}

export default function Assets() {
  const [params, setParams] = useSearchParams();
  const assets = useAssets();
  const focus = useUi((s) => s.focusAsset);
  const setFocus = useUi((s) => s.setFocusAsset);
  const inspect = useUi((s) => s.inspect);
  const selected = params.get("asset") ?? focus ?? assets.data?.[0]?.asset_id ?? null;
  const detail = useAsset(selected);
  const history = useAssetHistory(selected);
  const incidents = useIncidents(selected ? { asset_id: selected } : {});
  const [explode, setExplode] = useState(0.0);
  const [preset, setPreset] = useState<CameraPreset>("iso");
  const [part, setPart] = useState<string | null>(null);
  const [tab, setTab] = useState("timeline");
  useEffect(() => setPart(null), [selected]);
  const pick = (id: string) => {
    setParams({ asset: id });
    setFocus(id);
  };

  const parts = useMemo<Record<string, PartSpec>>(() => {
    if (!detail.data) return {};
    const out: Record<string, PartSpec> = {};
    const incs = incidents.data?.items ?? [];
    for (const c of detail.data.configuration_history) {
      const k = keyOf(c);
      const n = incs.filter((i) => i.component_id === c.component_id).length;
      const cur = detail.data.configuration.find((x) => keyOf(x) === k);
      out[k] = {
        key: k,
        componentId: cur?.component_id ?? null,
        label: `${humanize(c.component_type)} ${c.position}`.trim() + (cur?.part_number ? ` · ${cur.part_number}` : ""),
        incidents: (out[k]?.incidents ?? 0) + n,
        risk: 0,
      };
    }
    Object.values(out).forEach((p) => (p.risk = Math.min(1, p.incidents / 5)));
    return out;
  }, [detail.data, incidents.data]);

  const partVersions = part ? (detail.data?.configuration_history.filter((c) => keyOf(c) === part) ?? []) : [];
  const partIncidents = (incidents.data?.items ?? []).filter((i) =>
    partVersions.some((v) => v.component_id === i.component_id),
  );

  if (assets.error) return <ErrorState error={assets.error} onRetry={() => assets.refetch()} />;
  const a = detail.data?.asset;
  return (
    <div className="grid h-full min-h-[760px] grid-cols-[230px_minmax(0,1fr)] gap-3 p-3 xl:grid-cols-[230px_minmax(0,1fr)_340px]">
      <Panel label="hierarchy" title="Site" bodyClassName="p-0" className="min-h-0">
        {assets.data ? (
          <Tree assets={assets.data} selected={selected} onSelect={pick} />
        ) : (
          <Skeleton className="m-2 h-96" />
        )}
      </Panel>

      <div className="flex min-h-0 flex-col gap-3">
        <Panel
          label="exploded assembly"
          title={a ? `${a.asset_id} · ${a.name}` : "Asset"}
          className="min-h-[440px] flex-[1.3]"
          bodyClassName="relative p-0"
          actions={
            <>
              {a && <ProvenanceBadge value={a.provenance} />}
              <Segmented
                label="Camera preset"
                value={preset}
                onChange={setPreset}
                options={[
                  { value: "iso", label: "Iso" },
                  { value: "front", label: "Front" },
                  { value: "section", label: "Section" },
                ]}
              />
              <Button
                size="sm"
                icon={explode > 0.5 ? <Shrink className="h-3.5 w-3.5" /> : <Expand className="h-3.5 w-3.5" />}
                onClick={() => setExplode(explode > 0.5 ? 0 : 1)}
              >
                {explode > 0.5 ? "Collapse" : "Explode"}
              </Button>
            </>
          }
        >
          {a ? (
            <CanvasHost
              scene="asset-explorer"
              label={`Exploded 3D assembly of ${a.asset_id}. Components coloured by incident density.`}
              className="absolute inset-0"
              camera={{ position: [5.2, 3.4, 5.6], fov: 40 }}
              fallback={<EmptyState title="WebGL unavailable" body="Use the component table below." />}
            >
              {(p) => (
                <MachineAssemblyScene
                  {...p}
                  assetType={a.asset_type}
                  parts={parts}
                  explode={explode}
                  preset={preset}
                  selected={part}
                  onPick={setPart}
                />
              )}
            </CanvasHost>
          ) : (
            <Skeleton className="absolute inset-3" />
          )}
          <div className="pointer-events-none absolute bottom-3 left-3 rounded-xs border border-hairline bg-obsidian/75 p-2 backdrop-blur">
            <p className="micro mb-1">incidents per component (all versions)</p>
            <div
              className="h-2 w-40"
              style={{ background: "linear-gradient(90deg,#17525c,#4fd1c5,#f2a23a,#e5533d)" }}
              aria-hidden
            />
            <div className="flex w-40 justify-between font-mono text-2xs text-dim">
              <span>0</span>
              <span>5+</span>
            </div>
          </div>
          <div className="absolute bottom-3 right-3 w-56 rounded-xs border border-hairline bg-obsidian/75 px-2 py-1.5 backdrop-blur">
            <label htmlFor="explode" className="micro">
              explode {Math.round(explode * 100)}%
            </label>
            <input
              id="explode"
              type="range"
              min={0}
              max={100}
              value={Math.round(explode * 100)}
              onChange={(e) => setExplode(Number(e.target.value) / 100)}
              className="w-full"
            />
          </div>
        </Panel>

        <Panel bodyClassName="flex min-h-0 flex-col p-0" className="min-h-[300px] flex-1">
          <Tabs
            value={tab}
            onChange={setTab}
            tabs={[
              { value: "timeline", label: "Configuration history" },
              { value: "events", label: "Asset history", count: history.data?.events.length },
              { value: "parts", label: "Component table", count: Object.keys(parts).length },
            ]}
          >
            <TabPanel value="timeline" className="overflow-auto p-3">
              {detail.data ? (
                <ConfigTimeline
                  history={detail.data.configuration_history}
                  incidents={incidents.data?.items ?? []}
                  onIncident={(id) => inspect({ kind: "incident", id })}
                />
              ) : (
                <Skeleton className="h-40" />
              )}
            </TabPanel>
            <TabPanel value="events" className="p-0">
              <DataTable
                name={`history-${selected}`}
                rows={history.data?.events ?? []}
                rowId={(e) => `${e.type}-${e.id}`}
                height={260}
                onRowClick={(e) =>
                  e.type === "incident"
                    ? inspect({ kind: "incident", id: e.id })
                    : e.incident_id
                      ? inspect({ kind: "incident", id: String(e.incident_id) })
                      : undefined
                }
                columns={[
                  {
                    key: "at",
                    header: "Time",
                    width: 110,
                    cell: (e) => <span className="font-mono text-xs">{fmtDate(e.at)}</span>,
                  },
                  {
                    key: "type",
                    header: "Event",
                    width: 120,
                    cell: (e) => (
                      <Badge
                        tone={
                          e.type === "incident"
                            ? "amber"
                            : e.type === "intervention"
                              ? "cyan"
                              : e.type === "sensor_event"
                                ? "vermilion"
                                : "slate"
                        }
                      >
                        {humanize(e.type)}
                      </Badge>
                    ),
                  },
                  {
                    key: "id",
                    header: "ID",
                    width: 150,
                    cell: (e) => <span className="font-mono text-xs text-steel">{e.id}</span>,
                  },
                  {
                    key: "detail",
                    header: "Detail",
                    value: (e) => String(e.title ?? e.action ?? e.event_type ?? `${e.part_number} → ${e.replaced_by}`),
                    cell: (e) => (
                      <span className="truncate text-sm">
                        {String(e.title ?? e.action ?? e.event_type ?? `${e.part_number} replaced by ${e.replaced_by}`)}
                      </span>
                    ),
                  },
                  {
                    key: "outcome",
                    header: "Outcome",
                    width: 190,
                    value: (e) => (e.outcome as { label?: string } | undefined)?.label ?? "",
                    cell: (e) =>
                      e.type === "intervention" ? (
                        <OutcomeBadge value={(e.outcome as { label?: string } | null)?.label} />
                      ) : e.severity ? (
                        <SeverityBadge value={String(e.severity)} />
                      ) : null,
                  },
                ]}
              />
            </TabPanel>
            <TabPanel value="parts" className="p-0">
              <DataTable
                name={`components-${selected}`}
                rows={Object.values(parts)}
                rowId={(p) => p.key}
                selectedId={part}
                onRowClick={(p) => setPart(p.key)}
                height={260}
                columns={[
                  { key: "label", header: "Component" },
                  {
                    key: "componentId",
                    header: "Installed ID",
                    cell: (p) => <span className="font-mono text-xs">{p.componentId ?? "—"}</span>,
                  },
                  { key: "incidents", header: "Incidents", align: "right", width: 100 },
                ]}
              />
            </TabPanel>
          </Tabs>
        </Panel>
      </div>

      <div className="col-span-2 flex min-h-0 flex-col gap-3 xl:col-span-1">
        <Panel label="profile" title="Asset" bodyClassName="p-3">
          {a ? (
            <dl className="grid grid-cols-2 gap-x-3 gap-y-2 text-sm">
              {[
                ["Type", a.asset_type],
                ["Model", a.model],
                ["Maker", a.manufacturer],
                ["Line", a.line_id],
                ["Rated", `${a.rated_speed_rpm} rpm`],
                ["Power", `${a.rated_power_kw} kW`],
                ["Criticality", a.criticality],
                ["Commissioned", fmtDate(a.commissioned_at)],
                ["VFD", (a.attributes as { vfd?: boolean }).vfd ? "yes" : "no"],
                [
                  "Relube interval",
                  `${(a.attributes as { relube_interval_days?: number }).relube_interval_days ?? "—"} d`,
                ],
              ].map(([k, v]) => (
                <div key={k}>
                  <dt className="micro">{k}</dt>
                  <dd className="text-bone">{v}</dd>
                </div>
              ))}
              <div className="col-span-2">
                <dt className="micro">sensor availability</dt>
                <dd className="text-bone">
                  {detail.data!.sensor_files.length
                    ? detail
                        .data!.sensor_files.map(
                          (f) =>
                            `${fmtDate(String(f.time_start))} → ${fmtDate(String(f.time_end))} · ${f.n_windows} windows`,
                        )
                        .join("; ")
                    : "No vibration data recorded for this asset"}
                </dd>
              </div>
            </dl>
          ) : (
            <Skeleton className="h-40" />
          )}
        </Panel>
        <Panel
          label="component"
          title={part ? humanize(part.replace(":", " ")) : "Select a component"}
          className="min-h-0 flex-1"
          bodyClassName="overflow-auto p-3"
        >
          {!part ? (
            <EmptyState
              title="Nothing selected"
              body="Click a component in the 3D assembly or the component table to see its configuration history and incidents."
            />
          ) : (
            <div className="space-y-3">
              <div>
                <p className="micro mb-1">versions (valid_from → valid_to)</p>
                {partVersions.map((v) => (
                  <p key={v.component_id} className="font-mono text-xs">
                    <span className={v.valid_to ? "text-dim" : "text-amber"}>{v.component_id}</span>
                    <span className="text-steel"> {v.part_number}</span>
                    <span className="block text-2xs text-dim">
                      {fmtDate(v.valid_from)} → {v.valid_to ? fmtDate(v.valid_to) : "installed"}
                    </span>
                  </p>
                ))}
              </div>
              <div>
                <p className="micro mb-1">incidents ({partIncidents.length})</p>
                {partIncidents.length === 0 && <p className="text-sm text-dim">None recorded.</p>}
                {partIncidents.map((i) => (
                  <button
                    key={i.incident_id}
                    onClick={() => inspect({ kind: "incident", id: i.incident_id })}
                    className="flex w-full items-center gap-2 border-b border-hairline/50 py-1.5 text-left hover:text-amber"
                  >
                    <span className="font-mono text-xs text-amber">{i.incident_id}</span>
                    <span className="font-mono text-2xs text-dim">{fmtDate(i.observed_at)}</span>
                    <span className="ml-auto">
                      <OutcomeBadge value={i.outcome_label} />
                    </span>
                  </button>
                ))}
              </div>
            </div>
          )}
        </Panel>
      </div>
    </div>
  );
}
