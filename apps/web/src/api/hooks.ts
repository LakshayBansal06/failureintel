import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, getJson, postJson, unwrap } from "./client";
import type {
  EvidenceBundle,
  FleetSummary,
  HistoryEvent,
  ScenarioResult,
  SearchOut,
  SensorFileRow,
  SensorWindows,
  Spectrum,
  Vocabulary,
  Waterfall,
  Waveform,
} from "./types";

export const qk = {
  info: ["system-info"],
  fleet: ["fleet"],
  vocab: ["vocab"],
  assets: (p?: object) => ["assets", p ?? {}],
  asset: (id: string) => ["asset", id],
  history: (id: string) => ["asset-history", id],
  incidents: (p: object) => ["incidents", p],
  incident: (id: string) => ["incident", id],
  investigations: ["investigations"],
  investigation: (id: string) => ["investigation", id],
  evidence: (id: string) => ["evidence", id],
  sensors: ["sensors"],
  windows: (a: string) => ["windows", a],
  spectrum: (a: string, i: number) => ["spectrum", a, i],
  waterfall: (a: string) => ["waterfall", a],
  waveform: (a: string, i: number) => ["waveform", a, i],
  docs: (p: object) => ["documents", p],
  doc: (id: string) => ["document", id],
  spans: (id: string) => ["spans", id],
  entities: (s: string) => ["entities", s],
  jobs: ["jobs"],
  runs: ["benchmark-runs"],
  questions: ["benchmark-questions"],
  models: ["models"],
  audit: (p: object) => ["audit", p],
  contradictions: ["contradictions"],
  claims: ["claims"],
  graphFull: (asOf?: string) => ["graph-full", asOf ?? "now"],
};

export const useSystemInfo = () =>
  useQuery({ queryKey: qk.info, queryFn: () => unwrap(api.GET("/api/v1/system/info")), staleTime: 30_000 });
export const useFleet = () =>
  useQuery({ queryKey: qk.fleet, queryFn: () => getJson<FleetSummary>("/api/v1/fleet/summary") });
export const useVocab = () =>
  useQuery({
    queryKey: qk.vocab,
    queryFn: () => getJson<Vocabulary>("/api/v1/catalog/vocabulary"),
    staleTime: Infinity,
  });
export const useAssets = () => useQuery({ queryKey: qk.assets(), queryFn: () => unwrap(api.GET("/api/v1/assets")) });
export const useAsset = (id: string | null | undefined) =>
  useQuery({
    queryKey: qk.asset(id ?? ""),
    enabled: !!id,
    queryFn: () => unwrap(api.GET("/api/v1/assets/{asset_id}", { params: { path: { asset_id: id! } } })),
  });
export const useAssetHistory = (id: string | null | undefined) =>
  useQuery({
    queryKey: qk.history(id ?? ""),
    enabled: !!id,
    queryFn: () => getJson<{ asset_id: string; events: HistoryEvent[] }>(`/api/v1/assets/${id}/history`),
  });
export const useIncidents = (params: Record<string, string | number | undefined>) =>
  useQuery({
    queryKey: qk.incidents(params),
    placeholderData: keepPreviousData,
    queryFn: () => unwrap(api.GET("/api/v1/incidents", { params: { query: { limit: 500, ...params } as never } })),
  });
export const useIncident = (id: string | null | undefined) =>
  useQuery({
    queryKey: qk.incident(id ?? ""),
    enabled: !!id,
    queryFn: () => unwrap(api.GET("/api/v1/incidents/{incident_id}", { params: { path: { incident_id: id! } } })),
  });
export const useInvestigations = () =>
  useQuery({
    queryKey: qk.investigations,
    queryFn: () => unwrap(api.GET("/api/v1/investigations")),
    refetchInterval: 4000,
  });
export const useInvestigation = (id: string | null | undefined, live = false) =>
  useQuery({
    queryKey: qk.investigation(id ?? ""),
    enabled: !!id,
    refetchInterval: live ? 1500 : false,
    queryFn: () => unwrap(api.GET("/api/v1/investigations/{inv_id}", { params: { path: { inv_id: id! } } })),
  });
export const useEvidence = (id: string | null | undefined, enabled = true, status?: string) =>
  useQuery({
    queryKey: [...qk.evidence(id ?? ""), status ?? ""],
    enabled: !!id && enabled,
    queryFn: () => getJson<EvidenceBundle>(`/api/v1/investigations/${id}/evidence`),
  });
export const useSensorFiles = () =>
  useQuery({ queryKey: qk.sensors, queryFn: () => getJson<SensorFileRow[]>("/api/v1/sensors") });
export const useWindows = (asset: string | null) =>
  useQuery({
    queryKey: qk.windows(asset ?? ""),
    enabled: !!asset,
    queryFn: () => getJson<SensorWindows>(`/api/v1/sensors/${asset}/windows`),
  });
export const useSpectrum = (asset: string | null, idx: number) =>
  useQuery({
    queryKey: qk.spectrum(asset ?? "", idx),
    enabled: !!asset,
    placeholderData: keepPreviousData,
    queryFn: () => getJson<Spectrum>(`/api/v1/sensors/${asset}/spectrum?window_index=${idx}&bins=512`),
  });
export const useWaterfall = (asset: string | null, fMax = 1000) =>
  useQuery({
    queryKey: [...qk.waterfall(asset ?? ""), fMax],
    enabled: !!asset,
    staleTime: 300_000,
    queryFn: () =>
      getJson<Waterfall>(`/api/v1/sensors/${asset}/waterfall?bins=${fMax > 1500 ? 128 : 160}&f_max=${fMax}`),
  });
export const useWaveform = (asset: string | null, idx: number) =>
  useQuery({
    queryKey: qk.waveform(asset ?? "", idx),
    enabled: !!asset,
    placeholderData: keepPreviousData,
    queryFn: () => getJson<Waveform>(`/api/v1/sensors/${asset}/waveform?window_index=${idx}&points=1024`),
  });
export const useDocuments = (params: Record<string, string | undefined> = {}) =>
  useQuery({
    queryKey: qk.docs(params),
    queryFn: () => unwrap(api.GET("/api/v1/documents", { params: { query: params as never } })),
  });
export const useDocument = (id: string | null | undefined) =>
  useQuery({
    queryKey: qk.doc(id ?? ""),
    enabled: !!id,
    queryFn: () => unwrap(api.GET("/api/v1/documents/{document_id}", { params: { path: { document_id: id! } } })),
  });
export const useSpans = (id: string | null | undefined) =>
  useQuery({
    queryKey: qk.spans(id ?? ""),
    enabled: !!id,
    queryFn: () => unwrap(api.GET("/api/v1/documents/{document_id}/spans", { params: { path: { document_id: id! } } })),
  });
export const useEntityQueue = (status = "pending") =>
  useQuery({
    queryKey: qk.entities(status),
    queryFn: () => unwrap(api.GET("/api/v1/entities/review", { params: { query: { status } } })),
  });
export const useJobs = () =>
  useQuery({
    queryKey: qk.jobs,
    refetchInterval: (q) => (q.state.data?.some((j) => j.status === "queued" || j.status === "running") ? 1000 : 8000),
    queryFn: () => unwrap(api.GET("/api/v1/ingestion/jobs")),
  });
export const useRuns = (live: boolean) =>
  useQuery({
    queryKey: qk.runs,
    refetchInterval: live ? 2000 : false,
    queryFn: () => unwrap(api.GET("/api/v1/benchmark/runs")),
  });
export const useModels = () => useQuery({ queryKey: qk.models, queryFn: () => unwrap(api.GET("/api/v1/models")) });
export const useContradictions = () =>
  useQuery({
    queryKey: qk.contradictions,
    queryFn: () =>
      getJson<
        {
          contradiction_id: string;
          incident_id: string;
          field: string;
          source_a: string;
          title_a: string;
          value_a: string;
          source_b: string;
          title_b: string;
          value_b: string;
          detected_by: string;
          status: string;
        }[]
      >("/api/v1/contradictions"),
  });
export const useClaims = () =>
  useQuery({
    queryKey: qk.claims,
    queryFn: () =>
      getJson<
        {
          claim_id: string;
          investigation_id: string;
          incident_id: string;
          hypothesis_id: string;
          text: string;
          verdict: string;
          support_score: number;
          evidence_ids: string[];
        }[]
      >("/api/v1/claims"),
  });
export const useAudit = (params: Record<string, string | number | undefined>, enabled: boolean) =>
  useQuery({
    queryKey: qk.audit(params),
    enabled,
    placeholderData: keepPreviousData,
    queryFn: () => unwrap(api.GET("/api/v1/audit/events", { params: { query: params as never } })),
  });

export function useSearch() {
  return useMutation({
    mutationFn: (body: { query: string; as_of?: string; config?: string; k?: number; asset_id?: string }) =>
      postJson<SearchOut>("/api/v1/search", body),
  });
}
export function useScenario() {
  return useMutation({
    mutationFn: (body: { failure_mode_id: string; action_a: string; action_b: string; asset_type?: string | null }) =>
      postJson<ScenarioResult>("/api/v1/scenarios", body),
  });
}
export function useInvalidate() {
  const qc = useQueryClient();
  return (...keys: unknown[][]) => keys.forEach((k) => qc.invalidateQueries({ queryKey: k }));
}
