import { useMutation } from "@tanstack/react-query";
import { MessageSquareText, Search } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { postJson } from "@/api/client";
import { useIncident, useIncidents, useSearch, useVocab } from "@/api/hooks";
import type { AskOut, IncidentListItem, SearchResult } from "@/api/types";
import { Chart, chartTheme, type EOption } from "@/components/ui/Chart";
import { DataTable } from "@/components/ui/DataTable";
import { toast } from "@/components/ui/overlays";
import {
  Badge,
  Button,
  EmptyState,
  ErrorState,
  FieldLabel,
  OutcomeBadge,
  Panel,
  Segmented,
  Select,
  SeverityBadge,
  Skeleton,
} from "@/components/ui/primitives";
import { ResultList } from "@/components/SearchResults";
import { OUTCOME_LABEL, OUTCOME_STYLE, cx, fmtDate, humanize, toTs } from "@/lib/format";
import { useUi } from "@/store/ui";

const SYMBOL: Record<string, string> = {
  verified_successful: "circle",
  temporary_improvement: "triangle",
  no_improvement: "rect",
  recurrence: "diamond",
  worsened: "pin",
  unknown: "emptyCircle",
  none: "emptyRect",
};

export default function Memory() {
  const [params, setParams] = useSearchParams();
  const inspect = useUi((s) => s.inspect);
  const theme = useUi((s) => s.theme);
  const vocab = useVocab();
  const [filters, setFilters] = useState<{
    asset_type?: string;
    outcome?: string;
    severity?: string;
    failure_mode_id?: string;
  }>({});
  const incidents = useIncidents(filters);
  const [mode, setMode] = useState<"search" | "ask">("search");
  const [q, setQ] = useState(params.get("q") ?? "");
  const [config, setConfig] = useState("B5");
  const [asOf, setAsOf] = useState("");
  const search = useSearch();
  const ask = useMutation({
    mutationFn: (b: { question: string; config: string; as_of?: string }) => postJson<AskOut>("/api/v1/ask", b),
  });
  const [results, setResults] = useState<SearchResult[] | null>(null);
  const [answer, setAnswer] = useState<AskOut | null>(null);
  const similarId = params.get("similar");
  const similarInc = useIncident(similarId);
  const t = useMemo(() => chartTheme(), [theme]); // eslint-disable-line react-hooks/exhaustive-deps

  const run = async (text = q, when = asOf) => {
    if (text.trim().length < 3) return;
    setAnswer(null);
    try {
      if (mode === "ask") {
        const r = await ask.mutateAsync({ question: text, config, ...(when ? { as_of: when } : {}) });
        setAnswer(r);
        setResults(r.search.results as unknown as SearchResult[]);
      } else {
        const r = await search.mutateAsync({ query: text, config, k: 20, ...(when ? { as_of: when } : {}) });
        setResults(r.results as unknown as SearchResult[]);
      }
    } catch (e) {
      toast.error("Retrieval failed", (e as Error).message);
    }
  };
  useEffect(() => {
    const p = params.get("q");
    if (p) run(p);
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (similarInc.data) {
      const i = similarInc.data.incident;
      const text = `${i.title}. ${i.description}`;
      setQ(text);
      setMode("search");
      setAsOf(i.reported_at.slice(0, 16));
      search
        .mutateAsync({ query: text, config, k: 20, as_of: i.reported_at })
        .then((r) =>
          setResults((r.results as unknown as SearchResult[]).filter((x) => !x.incident_refs.includes(i.incident_id))),
        );
    }
  }, [similarInc.data]); // eslint-disable-line react-hooks/exhaustive-deps

  const rows = useMemo(() => incidents.data?.items ?? [], [incidents.data]);
  const assetsInView = useMemo(() => [...new Set(rows.map((r) => r.asset_id))].sort(), [rows]);
  const timelineOpt = useMemo<EOption>(() => {
    if (!rows.length) return {};
    const groups = Object.keys(SYMBOL);
    return {
      grid: { left: 64, right: 16, top: 26, bottom: 46 },
      legend: { top: 0, data: groups.map((g) => (g === "none" ? "no outcome yet" : OUTCOME_LABEL[g])) },
      tooltip: {
        trigger: "item",
        formatter: (p: { data: [number, string, string, string, string] }) =>
          `${p.data[2]} · ${p.data[1]}<br/>${fmtDate(new Date(p.data[0]).toISOString())}<br/>${p.data[3]}`,
      },
      xAxis: { type: "time" },
      yAxis: { type: "category", data: assetsInView, axisLabel: { fontSize: 9 } },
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
      series: groups.map((g) => ({
        name: g === "none" ? "no outcome yet" : OUTCOME_LABEL[g],
        type: "scatter",
        symbol: SYMBOL[g],
        symbolSize: 8,
        itemStyle: { color: g === "none" ? t.amber : t.a(OUTCOME_STYLE[g].cssVar) },
        data: rows
          .filter((r) => (r.outcome_label ?? "none") === g)
          .map((r) => [toTs(r.observed_at), r.asset_id, r.incident_id, r.title, r.severity]),
      })),
    };
  }, [rows, assetsInView, t]);
  const onTimeline = useMemo(
    () => ({ click: (p: unknown) => inspect({ kind: "incident", id: (p as { data: string[] }).data[2] }) }),
    [inspect],
  ) as never;

  const opt = (xs: { value: string; label: string }[]) => [{ value: "all", label: "All" }, ...xs];
  const setF = (k: keyof typeof filters) => (v: string) =>
    setFilters((f) => ({ ...f, [k]: v === "all" ? undefined : v }));

  return (
    <div className="grid h-full min-h-[880px] grid-cols-1 gap-3 p-3 xl:grid-cols-[minmax(0,1fr)_480px]">
      <div className="flex min-h-0 flex-col gap-3">
        <Panel
          label="filters"
          title="Historical failure memory"
          bodyClassName="grid grid-cols-2 gap-3 p-3 md:grid-cols-4"
        >
          <div>
            <FieldLabel>Asset type</FieldLabel>
            <Select
              label="Asset type"
              value={filters.asset_type ?? "all"}
              onChange={setF("asset_type")}
              options={opt(["motor", "pump", "gearbox", "fan"].map((x) => ({ value: x, label: x })))}
            />
          </div>
          <div>
            <FieldLabel>Outcome</FieldLabel>
            <Select
              label="Outcome"
              value={filters.outcome ?? "all"}
              onChange={setF("outcome")}
              options={opt(Object.entries(OUTCOME_LABEL).map(([k, v]) => ({ value: k, label: v })))}
            />
          </div>
          <div>
            <FieldLabel>Severity</FieldLabel>
            <Select
              label="Severity"
              value={filters.severity ?? "all"}
              onChange={setF("severity")}
              options={opt(["low", "medium", "high", "critical"].map((x) => ({ value: x, label: x })))}
            />
          </div>
          <div>
            <FieldLabel>Confirmed cause</FieldLabel>
            <Select
              label="Confirmed cause"
              value={filters.failure_mode_id ?? "all"}
              onChange={setF("failure_mode_id")}
              options={opt((vocab.data?.failure_modes ?? []).map((f) => ({ value: f.failure_mode_id, label: f.name })))}
            />
          </div>
        </Panel>
        <Panel label="timeline" title={`${rows.length} incidents · shape = outcome`}>
          {incidents.error ? (
            <ErrorState error={incidents.error} />
          ) : rows.length ? (
            <Chart
              option={timelineOpt}
              height={330}
              name="failure-memory-timeline"
              zoomable
              onEvents={onTimeline}
              ariaLabel="Incident timeline by asset; marker shape encodes intervention outcome"
            />
          ) : incidents.isLoading ? (
            <Skeleton className="h-[330px]" />
          ) : (
            <EmptyState title="No incidents match" />
          )}
        </Panel>
        <Panel label="ledger" title="Incidents" bodyClassName="p-0" className="min-h-0 flex-1">
          <DataTable<IncidentListItem>
            name="incidents"
            rows={rows}
            rowId={(r) => r.incident_id}
            height={360}
            onRowClick={(r) => inspect({ kind: "incident", id: r.incident_id })}
            columns={[
              {
                key: "incident_id",
                header: "Incident",
                width: 96,
                cell: (r) => <span className="font-mono text-xs text-amber">{r.incident_id}</span>,
              },
              {
                key: "observed_at",
                header: "Observed",
                width: 96,
                cell: (r) => <span className="font-mono text-xs">{fmtDate(r.observed_at)}</span>,
              },
              {
                key: "asset_id",
                header: "Asset",
                width: 84,
                cell: (r) => <span className="font-mono text-xs">{r.asset_id}</span>,
              },
              { key: "title", header: "Title" },
              { key: "severity", header: "Severity", width: 96, cell: (r) => <SeverityBadge value={r.severity} /> },
              {
                key: "confirmed_failure_mode_id",
                header: "Confirmed cause",
                width: 120,
                cell: (r) => <span className="font-mono text-xs">{r.confirmed_failure_mode_id ?? "—"}</span>,
              },
              {
                key: "action_type",
                header: "Action",
                width: 150,
                cell: (r) => <span className="text-xs">{humanize(r.action_type)}</span>,
              },
              {
                key: "outcome_label",
                header: "Outcome",
                width: 180,
                cell: (r) => <OutcomeBadge value={r.outcome_label} />,
              },
              { key: "recurrence_of", header: "Recurrence of", width: 110, hidden: true },
              { key: "provenance", header: "Provenance", width: 110, hidden: true },
            ]}
          />
        </Panel>
      </div>

      <Panel
        label="retrieval"
        title={similarId ? `Cases similar to ${similarId}` : "Ask the failure memory"}
        bodyClassName="flex min-h-0 flex-col p-0"
        className="min-h-0"
        actions={
          <Segmented
            label="Mode"
            value={mode}
            onChange={setMode}
            options={[
              { value: "search", label: "Search" },
              { value: "ask", label: "Ask" },
            ]}
          />
        }
      >
        <form
          className="space-y-2 border-b border-hairline p-3"
          onSubmit={(e) => {
            e.preventDefault();
            if (similarId) setParams({});
            run();
          }}
        >
          <label htmlFor="mem-q" className="sr-only">
            Question
          </label>
          <textarea
            id="mem-q"
            rows={3}
            value={q}
            onChange={(e) => setQ(e.target.value)}
            className="field h-auto py-1.5"
            placeholder="e.g. Which interventions for shaft misalignment on pumps were unsuccessful?"
          />
          <div className="flex items-end gap-2">
            <div className="w-24">
              <FieldLabel htmlFor="mem-cfg">Config</FieldLabel>
              <Select
                id="mem-cfg"
                label="Retrieval configuration"
                value={config}
                onChange={setConfig}
                options={["B0", "B1", "B2", "B3", "B4", "B5"].map((c) => ({ value: c, label: c }))}
              />
            </div>
            <div className="flex-1">
              <FieldLabel htmlFor="mem-asof" hint="leakage control">
                As of
              </FieldLabel>
              <input
                id="mem-asof"
                type="datetime-local"
                value={asOf}
                onChange={(e) => setAsOf(e.target.value)}
                className="field"
              />
            </div>
            <Button
              type="submit"
              variant="primary"
              loading={search.isPending || ask.isPending}
              icon={mode === "ask" ? <MessageSquareText className="h-3.5 w-3.5" /> : <Search className="h-3.5 w-3.5" />}
            >
              {mode === "ask" ? "Ask" : "Search"}
            </Button>
          </div>
          <div className="flex flex-wrap gap-1">
            {[
              "Which interventions for shaft misalignment on pumps were unsuccessful or only temporary?",
              "Can the cause of INC-0016 be confirmed from the available records?",
              "Which records disagree about the cause of INC-0009?",
            ].map((s) => (
              <button
                key={s}
                type="button"
                onClick={() => setQ(s)}
                className="rounded-xs border border-hairline px-1.5 py-0.5 text-left text-2xs text-dim hover:border-slate hover:text-bone"
              >
                {s}
              </button>
            ))}
          </div>
        </form>
        {answer && (
          <div className={cx("border-b border-hairline p-3", answer.abstained && "bg-ochre/[0.04]")}>
            <div className="mb-1 flex items-center gap-2">
              <span className="micro">{answer.abstained ? "abstained" : "answer"}</span>
              <Badge tone="cyan">{String((answer.llm_mode as { label?: string }).label ?? "")}</Badge>
              <span className="ml-auto font-mono text-2xs text-dim">intent {answer.intent}</span>
            </div>
            <p className="text-sm text-bone">{answer.answer}</p>
            {answer.claims.length > 0 && (
              <ul className="mt-2 space-y-1">
                {answer.claims.map((c, i) => (
                  <li key={i} className="text-xs">
                    <Badge tone={String(c.verdict) === "supported" ? "moss" : "vermilion"}>{String(c.verdict)}</Badge>{" "}
                    <span className="text-steel">{String(c.text)}</span>{" "}
                    {(c.evidence_ids as string[]).map((e) => (
                      <span key={e} className="font-mono text-2xs text-amber">
                        [{e}]
                      </span>
                    ))}
                  </li>
                ))}
              </ul>
            )}
            {answer.dropped_claims.length > 0 && (
              <p className="mt-1.5 font-mono text-2xs text-dim">
                {answer.dropped_claims.length} drafted claim(s) removed by the verifier (unsupported by cited evidence)
              </p>
            )}
          </div>
        )}
        <div className="min-h-0 flex-1 overflow-auto">
          {results ? (
            <ResultList results={results} />
          ) : (
            <EmptyState
              title="Ready"
              body="Every result shows why it was retrieved: matched equipment, symptoms, component, outcome and per-feature score contributions."
            />
          )}
        </div>
      </Panel>
    </div>
  );
}
