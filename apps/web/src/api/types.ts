import type { components } from "./schema";

type S = components["schemas"];
export type Asset = S["AssetOut"];
export type AssetListItem = S["AssetListItem"];
export type AssetDetail = S["AssetDetail"];
export type Component = S["ComponentOut"];
export type Incident = S["IncidentOut"];
export type IncidentListItem = S["IncidentListItem"];
export type IncidentDetail = S["IncidentDetail"];
export type DocumentOut = S["DocumentOut"];
export type DocumentDetail = S["DocumentDetail"];
export type DocumentSpans = S["DocumentSpans"];
export type Span = S["SpanOut"];
export type Entity = S["EntityOut"];
export type Job = S["JobOut"];
export type Investigation = S["InvestigationOut"];
export type InvestigationDetail = S["InvestigationDetail"];
export type InvEvent = S["EventOut"];
export type SearchOut = S["SearchOut"];
export type AskOut = S["AskOut"];
export type BenchmarkRun = S["BenchmarkRunOut"];
export type AuditOut = S["AuditOut"];
export type GraphOut = S["GraphOut"];
export type ModelOut = S["ModelOut"];
export type SystemInfo = S["SystemInfo"];
export type UserOut = S["UserOut"];

/* Free-form analytic payloads (typed here; validated by usage) */
export interface RiskRow {
  asset_id: string;
  name: string;
  asset_type: string;
  line_id: string;
  criticality: string;
  risk_index: number;
  status: "alert" | "watch" | "normal";
  factors: { factor: string; points: number }[];
  sensor_monitored: boolean;
  provenance: string;
}
export interface FleetSummary {
  data_horizon: string;
  provenance: string;
  kpis: {
    assets: number;
    assets_alert: number;
    assets_watch: number;
    open_incidents: number;
    open_investigations: number;
    incidents_12m: number;
    downtime_hours_12m: number;
    recurrence_share: number;
    verified_outcome_share: number;
  };
  incidents_by_month: { month: string; low: number; medium: number; high: number; critical: number; total: number }[];
  outcomes: { label: string; count: number }[];
  coverage: Record<string, number>;
  risk: RiskRow[];
  risk_method: { note: string; weights: unknown };
  recent_incidents: {
    incident_id: string;
    asset_id: string;
    title: string;
    severity: string;
    status: string;
    observed_at: string;
  }[];
}
export interface SearchResult {
  rank: number;
  item_id: string;
  kind: "chunk" | "case" | "intervention" | "outcome";
  score: number;
  incident_refs: string[];
  document_id: string | null;
  doc_type: string | null;
  asset_ids: string[];
  provenance: string;
  access_level: string;
  available_at: string;
  text: string;
  locator: { page_no?: number; span?: [number, number] } | null;
  injection_suspect: boolean;
  explanation: {
    matched_asset_type: string[];
    matched_symptoms: string[];
    matched_component: string | null;
    outcome: {
      label: string;
      display: string;
      window_days: number;
      verification_source: string;
      negative: boolean;
    } | null;
    confirmed_cause: string | null;
    features: Record<string, number>;
    contributions: Record<string, number>;
    why: string[];
  };
}
export interface SensorWindow {
  window_id: string;
  index: number;
  t: string;
  speed_rpm: number;
  load_pct: number | null;
  temperature_c: number | null;
  features: Record<string, number>;
  rms_rolling7: number;
  threshold_flag: boolean;
  anomaly_score: number | null;
  anomaly_flag: boolean;
  predicted_class: string | null;
  class_proba: Record<string, number>;
  label_synthetic: string | null;
}
export interface SensorEventRow {
  event_id: string;
  t_start: string;
  t_end: string;
  event_type: string;
  severity: string;
  score: number;
  detector: string;
  details: Record<string, unknown>;
}
export interface SensorWindows {
  asset_id: string;
  sensor_file: {
    sensor_file_id: string;
    provenance: string;
    scenario: Record<string, unknown>;
    quality: Record<string, unknown>;
    sampling_rate: number;
  };
  fault_frequencies: Record<string, number>;
  windows: SensorWindow[];
  events: SensorEventRow[];
}
export interface SensorFileRow {
  sensor_file_id: string;
  asset_id: string;
  asset_name: string;
  asset_type: string;
  time_start: string;
  time_end: string;
  n_windows: number;
  sampling_rate: number;
  provenance: string;
  scenario_kind: string;
  bearing: string;
  linked_incident: string | null;
  events: number;
  quality: Record<string, unknown>;
  latest: {
    rms: number;
    kurtosis: number;
    velocity_rms_mm_s: number;
    temperature_c: number | null;
    anomaly: boolean;
    predicted_class: string | null;
  } | null;
}
export interface Waterfall {
  asset_id: string;
  freqs: number[];
  times: string[];
  log10_amplitude: number[][];
  fault_frequencies: Record<string, number>;
  provenance: string;
}
export interface Spectrum {
  window_index: number;
  t: string;
  speed_rpm: number;
  fault_frequencies: Record<string, number>;
  spectrum: { f: number[]; a: number[] };
  envelope: { f: number[]; a: number[] };
}
export interface Waveform {
  window_index: number;
  fs: number;
  samples: number[];
}
export interface HistoryEvent {
  type: "incident" | "intervention" | "component_swap" | "sensor_event";
  at: string;
  id: string;
  [k: string]: unknown;
}
export interface Vocabulary {
  symptoms: { code: string; label: string }[];
  failure_modes: {
    failure_mode_id: string;
    name: string;
    component_type: string;
    asset_types: string[];
    description: string;
  }[];
  actions: { action_type: string; label: string }[];
  outcomes: { label: string; display: string }[];
  lines: { line_id: string; name: string }[];
}
export interface GraphNode {
  id: string;
  type: string;
  label: string;
  available_at: string;
  access_level: string;
  [k: string]: unknown;
}
export interface GraphEdge {
  source: string;
  target: string;
  rel: string;
  available_at: string;
}
export interface Hypothesis {
  hypothesis_id: string;
  failure_mode_id: string;
  label: string;
  explanation: string;
  status: string;
  supporting_evidence_ids: string[];
  contradicting_evidence_ids: string[];
  missing_information: string[];
  confidence: { value: number; type: string; calibrated: boolean; basis: string };
  score_breakdown: Record<string, number>;
  recommended_inspection: string;
  verified_support?: number;
  unsupported_claims?: string[];
}
export interface EvidenceItem {
  evidence_id: string;
  source_type: string;
  source_id: string;
  chunk_id?: string | null;
  document_id?: string | null;
  locator?: Record<string, unknown>;
  excerpt: string;
  provenance: string;
  incident_refs?: string[];
  kind?: string;
  relations?: Record<string, string>;
  injection_suspect?: boolean;
  score?: number;
}
export interface EvidenceBundle {
  investigation_id: string;
  claims: {
    claim_id: string;
    hypothesis_id: string;
    text: string;
    verdict: string;
    support_score: number;
    evidence_ids: string[];
  }[];
  links: {
    evidence_id: string;
    claim_id: string;
    source_type: string;
    source_id: string;
    chunk_id: string | null;
    locator: Record<string, unknown>;
    excerpt: string;
    relation: string;
    verification_status: string;
    score: number;
    provenance: string;
  }[];
  evidence: EvidenceItem[];
}
export interface BenchmarkQuestion {
  question_id: string;
  category: string;
  question: string;
  as_of: string;
  asset_id: string | null;
  split: string;
  expected_evidence: string[];
  answer_elements: string[];
  should_abstain: boolean;
  abstention_condition: string;
}
export interface ScenarioResult {
  status: "estimate" | "refused";
  label: string;
  reasons: string[];
  failure_mode?: { id: string; name: string };
  arms?: Record<
    "A" | "B",
    {
      action: string;
      label: string;
      n: number;
      n_known: number;
      unknown: number;
      success_rate: number | null;
      negative_rate: number | null;
      temporary_rate: number | null;
      success_bounds: (number | null)[];
      high_severity_share: number | null;
      mean_load_pct: number | null;
      cases: string[];
    }
  >;
  matching?: {
    method: string;
    overlap: number;
    strata: {
      severity_band: string;
      position: string;
      n_a: number;
      n_b: number;
      success_a: number;
      success_b: number;
    }[];
  };
  confounders?: string[];
  sensitivity?: { note: string };
  stratified_success_difference_A_minus_B?: number;
}
