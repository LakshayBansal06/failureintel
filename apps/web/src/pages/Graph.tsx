import { useQuery } from "@tanstack/react-query";
import { Route, Search, X } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { getJson } from "@/api/client";
import type { GraphEdge, GraphNode, GraphOut } from "@/api/types";
import { DataTable } from "@/components/ui/DataTable";
import { toast } from "@/components/ui/overlays";
import {
  Badge,
  Button,
  EmptyState,
  ErrorState,
  IconButton,
  Panel,
  Scanline,
  Segmented,
  Skeleton,
} from "@/components/ui/primitives";
import { Scrubber } from "@/components/ui/Scrubber";
import { cssColor, cx, fmtDate, toTs } from "@/lib/format";
import { useUi } from "@/store/ui";
import { CanvasHost } from "@/three/CanvasHost";
import { KnowledgeGraphScene, NODE_STYLE } from "@/three/KnowledgeGraph3D";

const EPOCH = "1970-01-01T00:00:00";
const TIMELESS = new Set(["FailureMode", "Symptom", "TechnicianRole", "Location"]);
const T0 = toTs("2023-01-01T00:00:00");
const WIDTH = 420;
const SHAPE_GLYPH: Record<string, string> = {
  box: "■",
  hex: "⬢",
  octa: "◆",
  cone: "▲",
  sphere: "●",
  plate: "▬",
  ico: "⬟",
  tetra: "▴",
  dodeca: "⬣",
  torus: "◯",
};

function Graph2D({
  nodes,
  positions,
  visible,
  selected,
  onPick,
}: {
  nodes: GraphNode[];
  positions: Float32Array;
  visible: Uint8Array;
  selected: string[];
  onPick: (id: string, multi: boolean) => void;
}) {
  const ref = useRef<HTMLCanvasElement>(null);
  const box = useMemo(() => {
    let minX = Infinity,
      maxX = -Infinity,
      minY = Infinity,
      maxY = -Infinity;
    for (let i = 0; i < nodes.length; i++) {
      minX = Math.min(minX, positions[i * 3]);
      maxX = Math.max(maxX, positions[i * 3]);
      minY = Math.min(minY, positions[i * 3 + 1]);
      maxY = Math.max(maxY, positions[i * 3 + 1]);
    }
    return { minX, maxX, minY, maxY };
  }, [nodes, positions]);
  useEffect(() => {
    const c = ref.current;
    if (!c) return;
    const dpr = window.devicePixelRatio || 1;
    const w = c.clientWidth;
    const h = c.clientHeight;
    c.width = w * dpr;
    c.height = h * dpr;
    const g = c.getContext("2d")!;
    g.scale(dpr, dpr);
    g.fillStyle = cssColor("--panel");
    g.fillRect(0, 0, w, h);
    const sel = new Set(selected);
    nodes.forEach((n, i) => {
      if (!visible[i]) return;
      const x = ((positions[i * 3] - box.minX) / (box.maxX - box.minX || 1)) * (w - 30) + 15;
      const y = ((positions[i * 3 + 1] - box.minY) / (box.maxY - box.minY || 1)) * (h - 30) + 15;
      g.fillStyle = cssColor(sel.has(n.id) ? "--amber" : (NODE_STYLE[n.type]?.cssVar ?? "--dim"));
      const r = sel.has(n.id) ? 5 : 2.4;
      g.fillRect(x - r, y - r, r * 2, r * 2);
    });
  }, [nodes, positions, visible, selected, box]);
  return (
    <canvas
      ref={ref}
      className="h-full w-full cursor-crosshair"
      aria-label="2D projection of the knowledge graph (time on the horizontal axis)"
      onClick={(e) => {
        const c = ref.current!;
        const rect = c.getBoundingClientRect();
        const px = e.clientX - rect.left;
        const py = e.clientY - rect.top;
        let best = -1,
          bd = 64;
        nodes.forEach((_, i) => {
          if (!visible[i]) return;
          const x = ((positions[i * 3] - box.minX) / (box.maxX - box.minX || 1)) * (rect.width - 30) + 15;
          const y = ((positions[i * 3 + 1] - box.minY) / (box.maxY - box.minY || 1)) * (rect.height - 30) + 15;
          const d = (x - px) ** 2 + (y - py) ** 2;
          if (d < bd) {
            bd = d;
            best = i;
          }
        });
        if (best >= 0) onPick(nodes[best].id, e.shiftKey);
      }}
    />
  );
}

export default function Graph() {
  const q = useQuery({
    queryKey: ["graph-full"],
    queryFn: () => getJson<GraphOut>("/api/v1/graph/full"),
    staleTime: 60_000,
  });
  const inspect = useUi((s) => s.inspect);
  const [positions, setPositions] = useState<Float32Array | null>(null);
  const [progress, setProgress] = useState(0);
  const [types, setTypes] = useState<Set<string>>(
    new Set(Object.keys(NODE_STYLE).filter((t) => !["CauseHypothesis", "TechnicianRole", "Component"].includes(t))),
  );
  const [prov, setProv] = useState<"all" | "synthetic" | "user_uploaded">("all");
  const [view, setView] = useState<"3d" | "2d" | "table">("3d");
  const [selected, setSelected] = useState<string[]>([]);
  const [focusId, setFocusId] = useState<string | null>(null);
  const [path, setPath] = useState<{ id: string; type: string; label: string; rel_to_next: string | null }[]>([]);
  const [search, setSearch] = useState("");

  const nodes = useMemo(() => (q.data?.nodes ?? []) as unknown as GraphNode[], [q.data]);
  const edges = useMemo(() => (q.data?.edges ?? []) as unknown as GraphEdge[], [q.data]);
  const tMax = useMemo(
    () => Math.max(T0 + 1, ...nodes.filter((n) => n.type === "Incident").map((n) => toTs(n.available_at))),
    [nodes],
  );
  const steps = 120;
  const [cut, setCut] = useState(steps);
  const cutTs = T0 + ((tMax - T0) * cut) / steps;

  // layout in a Web Worker
  useEffect(() => {
    if (!nodes.length) return;
    const w = new Worker(new URL("../workers/graphLayout.worker.ts", import.meta.url), { type: "module" });
    w.onmessage = (e: MessageEvent<{ positions: Float32Array; done: boolean; progress: number }>) => {
      setPositions(e.data.positions);
      setProgress(e.data.progress);
      if (e.data.done) w.terminate();
    };
    w.postMessage({
      nodes: nodes.map((n) => ({
        id: n.id,
        type: n.type,
        t:
          TIMELESS.has(n.type) || n.available_at === EPOCH
            ? null
            : Math.max(0, Math.min(1, (toTs(n.available_at) - T0) / (tMax - T0))),
      })),
      links: edges.map((e) => ({ source: e.source, target: e.target })),
      width: WIDTH,
      ticks: 260,
    });
    return () => w.terminate();
  }, [nodes, edges, tMax]);

  const visible = useMemo(() => {
    const v = new Uint8Array(nodes.length);
    nodes.forEach((n, i) => {
      const timeOk = TIMELESS.has(n.type) || n.available_at === EPOCH || toTs(n.available_at) <= cutTs;
      const provOk = prov === "all" || !n.provenance || n.provenance === prov;
      v[i] = types.has(n.type) && timeOk && provOk ? 1 : 0;
    });
    return v;
  }, [nodes, types, prov, cutTs]);
  const counts = useMemo(() => {
    const c: Record<string, number> = {};
    nodes.forEach((n) => (c[n.type] = (c[n.type] ?? 0) + 1));
    return c;
  }, [nodes]);
  const timeAxis = useMemo(() => {
    const out: { x: number; label: string }[] = [];
    for (let y = 2023; y <= new Date(tMax).getUTCFullYear() + 1; y++) {
      const t = (toTs(`${y}-01-01T00:00:00`) - T0) / (tMax - T0);
      if (t <= 1.05) out.push({ x: (t - 0.5) * WIDTH, label: String(y) });
    }
    return out;
  }, [tMax]);

  const onPick = (id: string, multi: boolean) => {
    const n = nodes.find((x) => x.id === id);
    if (!n) return;
    setSelected((s) => (multi ? [...s.filter((x) => x !== id), id].slice(-2) : [id]));
    if (!multi) {
      setPath([]);
      inspect(
        n.type === "Incident"
          ? { kind: "incident", id }
          : n.type === "Asset"
            ? { kind: "asset", id }
            : n.type === "Document"
              ? { kind: "document", id }
              : { kind: "graph-node", id, data: n },
      );
    }
  };
  const computePath = async () => {
    if (selected.length !== 2) return;
    try {
      const r = await getJson<{ path: typeof path }>(
        `/api/v1/graph/path?a=${encodeURIComponent(selected[0])}&b=${encodeURIComponent(selected[1])}`,
      );
      setPath(r.path);
      if (!r.path.length) toast.info("No path", "These nodes are not connected under your access level.");
    } catch (e) {
      toast.error("Path query failed", (e as Error).message);
    }
  };
  const doSearch = () => {
    const s = search.trim().toLowerCase();
    if (!s) return;
    const hit =
      nodes.find((n) => n.id.toLowerCase() === s) ?? nodes.find((n) => `${n.id} ${n.label}`.toLowerCase().includes(s));
    if (!hit) return toast.info("No node matches", search);
    setTypes((t) => new Set([...t, hit.type]));
    setCut(steps);
    setSelected([hit.id]);
    setFocusId(hit.id);
    setTimeout(() => setFocusId(null), 50);
  };
  const pathIds = useMemo(() => new Set(path.map((p) => p.id)), [path]);
  const nVisible = visible.reduce((a, b) => a + b, 0);

  if (q.error) return <ErrorState error={q.error} onRetry={() => q.refetch()} />;
  return (
    <div className="grid h-full min-h-[760px] grid-cols-1 gap-3 p-3 xl:grid-cols-[260px_minmax(0,1fr)_300px]">
      <Panel label="filters" title="Graph" bodyClassName="space-y-4 overflow-auto p-3">
        <div>
          <p className="micro mb-1.5">node types</p>
          <div className="flex flex-col gap-0.5">
            {Object.entries(NODE_STYLE).map(([t, s]) => (
              <label
                key={t}
                className="flex h-7 cursor-pointer items-center gap-2 rounded-xs px-1.5 hover:bg-raised/60"
              >
                <input
                  type="checkbox"
                  className="peer sr-only"
                  checked={types.has(t)}
                  onChange={(e) =>
                    setTypes((prev) => {
                      const n = new Set(prev);
                      if (e.target.checked) n.add(t);
                      else n.delete(t);
                      return n;
                    })
                  }
                />
                <span
                  aria-hidden
                  className={cx(
                    "inline-flex h-3.5 w-3.5 items-center justify-center border text-[8px]",
                    types.has(t) ? "border-amber bg-amber/15 text-amber" : "border-slate text-transparent",
                  )}
                >
                  ✓
                </span>
                <span style={{ color: cssColor(s.cssVar) }} aria-hidden className="w-3 text-center text-xs">
                  {SHAPE_GLYPH[s.shape]}
                </span>
                <span className="text-sm text-steel peer-focus-visible:text-amber">{s.label}</span>
                <span className="ml-auto font-mono text-2xs text-dim tnum">{counts[t] ?? 0}</span>
              </label>
            ))}
          </div>
        </div>
        <div>
          <p className="micro mb-1.5">provenance</p>
          <Segmented
            label="Provenance filter"
            value={prov}
            onChange={setProv}
            options={[
              { value: "all", label: "All" },
              { value: "synthetic", label: "Synth." },
              { value: "user_uploaded", label: "Uploaded" },
            ]}
          />
        </div>
        <div>
          <p className="micro mb-1.5">find & fly to</p>
          <form
            className="flex gap-1"
            onSubmit={(e) => {
              e.preventDefault();
              doSearch();
            }}
          >
            <label htmlFor="graph-search" className="sr-only">
              Find node
            </label>
            <input
              id="graph-search"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="PMP-314, INC-0103, FM-ORD…"
              className="field h-7 text-sm"
            />
            <IconButton label="Find node" type="submit">
              <Search />
            </IconButton>
          </form>
        </div>
        <div>
          <p className="micro mb-1.5">path finder</p>
          <p className="mb-1.5 text-xs text-dim">Shift-click two nodes, then compute the shortest visible path.</p>
          <div className="mb-1.5 flex flex-wrap gap-1">
            {selected.map((s) => (
              <Badge key={s} tone="amber">
                {s}
                <button aria-label={`Remove ${s}`} onClick={() => setSelected((x) => x.filter((y) => y !== s))}>
                  <X className="h-3 w-3" />
                </button>
              </Badge>
            ))}
          </div>
          <Button
            size="sm"
            icon={<Route className="h-3.5 w-3.5" />}
            disabled={selected.length !== 2}
            onClick={computePath}
          >
            Compute path
          </Button>
          {path.length > 0 && (
            <ol className="mt-2 space-y-0.5">
              {path.map((p) => (
                <li key={p.id} className="font-mono text-2xs">
                  <span className="text-amber">{p.id}</span> <span className="text-dim">{p.type}</span>
                  {p.rel_to_next && <span className="block pl-3 text-cyan">↓ {p.rel_to_next}</span>}
                </li>
              ))}
            </ol>
          )}
        </div>
      </Panel>

      <Panel
        label="temporal knowledge graph"
        title={`${nVisible} of ${nodes.length} nodes`}
        bodyClassName="relative flex min-h-0 flex-col p-0"
        className="min-h-[560px]"
        actions={
          <Segmented
            label="View mode"
            value={view}
            onChange={setView}
            options={[
              { value: "3d", label: "3D" },
              { value: "2d", label: "2D" },
              { value: "table", label: "Table" },
            ]}
          />
        }
      >
        {!positions && (
          <div className="absolute inset-x-0 top-0 z-10">
            <Scanline />
          </div>
        )}
        <div className="relative min-h-0 flex-1">
          {!q.data ? (
            <Skeleton className="absolute inset-3" />
          ) : view === "table" ? (
            <DataTable
              name="graph-nodes"
              rows={nodes.filter((_, i) => visible[i])}
              rowId={(n) => n.id}
              height={520}
              selectedId={selected[0]}
              onRowClick={(n) => onPick(n.id, false)}
              columns={[
                {
                  key: "id",
                  header: "Node ID",
                  width: 220,
                  cell: (n) => <span className="font-mono text-xs">{n.id}</span>,
                },
                { key: "type", header: "Type", width: 130 },
                { key: "label", header: "Label" },
                {
                  key: "available_at",
                  header: "Known from",
                  width: 120,
                  cell: (n) => (
                    <span className="font-mono text-xs">
                      {n.available_at === EPOCH ? "—" : fmtDate(n.available_at)}
                    </span>
                  ),
                },
              ]}
            />
          ) : !positions ? (
            <EmptyState
              title={`Computing layout ${Math.round(progress * 100)}%`}
              body="Force layout runs in a Web Worker; time is pinned to the horizontal axis."
            />
          ) : view === "2d" ? (
            <Graph2D nodes={nodes} positions={positions} visible={visible} selected={selected} onPick={onPick} />
          ) : (
            <CanvasHost
              scene="knowledge-graph"
              label="3D temporal knowledge graph. Use the Table view for a keyboard-accessible list."
              className="absolute inset-0"
              camera={{ position: [-40, 110, 300], fov: 42 }}
              shadows={false}
              fallback={
                <Graph2D nodes={nodes} positions={positions} visible={visible} selected={selected} onPick={onPick} />
              }
            >
              {(p) => (
                <KnowledgeGraphScene
                  {...p}
                  nodes={nodes}
                  edges={edges}
                  positions={positions}
                  visible={visible}
                  selected={selected}
                  pathIds={pathIds}
                  focusId={focusId}
                  onPick={onPick}
                  timeAxis={timeAxis}
                />
              )}
            </CanvasHost>
          )}
        </div>
        <div className="border-t border-hairline px-3 py-2">
          <Scrubber
            label="Graph as of"
            value={cut}
            max={steps}
            onChange={setCut}
            format={() => fmtDate(new Date(cutTs).toISOString())}
            fps={10}
          />
        </div>
      </Panel>

      <Panel label="legend" title="Reading the graph" bodyClassName="space-y-3 overflow-auto p-3 text-sm text-steel">
        <p>
          <span className="text-bone">Horizontal axis is time.</span> Each node sits where it became known (report time,
          action time, end of the outcome observation window). Drag the scrubber to replay how the failure memory grew.
        </p>
        <p>
          Particles flow along edges from source to target. Outcome nodes are coloured by label and shaped as spheres:
        </p>
        <ul className="space-y-1 font-mono text-xs">
          {[
            ["--moss", "● verified successful"],
            ["--ochre", "● temporary improvement"],
            ["--slate", "● no improvement"],
            ["--vermilion", "● recurrence / worsened"],
            ["--dim", "● unknown / unverified"],
          ].map(([c, l]) => (
            <li key={l} style={{ color: cssColor(c) }}>
              {l}
            </li>
          ))}
        </ul>
        <p>
          Labels render only for hovered, selected and path nodes to keep the scene legible. Access filters are applied
          on the server before the graph is sent.
        </p>
        <p className="font-mono text-2xs text-dim">
          Graph:{" "}
          {q.data
            ? `${(q.data.stats as { nodes?: number }).nodes} nodes · ${(q.data.stats as { edges?: number }).edges} edges total`
            : "…"}
        </p>
        {selected.length > 0 && (
          <div>
            <p className="micro mb-1">neighbours of {selected[selected.length - 1]}</p>
            <ul className="max-h-48 overflow-auto font-mono text-2xs" tabIndex={0} aria-label="Neighbouring edges">
              {edges
                .filter((e) => e.source === selected[selected.length - 1] || e.target === selected[selected.length - 1])
                .slice(0, 40)
                .map((e, i) => (
                  <li key={i}>
                    <span className="text-cyan">{e.rel}</span>{" "}
                    {e.source === selected[selected.length - 1] ? `→ ${e.target}` : `← ${e.source}`}
                  </li>
                ))}
            </ul>
          </div>
        )}
        <p className="text-xs text-dim">Tip: press Shift while clicking to multi-select.</p>
      </Panel>
    </div>
  );
}
