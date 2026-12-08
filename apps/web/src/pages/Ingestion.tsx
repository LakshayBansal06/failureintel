import { Check, Pencil, UploadCloud, X } from "lucide-react";
import { useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api, unwrap } from "@/api/client";
import { qk, useAssets, useEntityQueue, useInvalidate, useJobs } from "@/api/hooks";
import type { Entity, Job } from "@/api/types";
import { DataTable } from "@/components/ui/DataTable";
import { toast } from "@/components/ui/overlays";
import { Badge, EmptyState, FieldLabel, IconButton, Panel, Segmented, Select } from "@/components/ui/primitives";
import { cx, fmtDateTime, humanize } from "@/lib/format";
import { can, useUi } from "@/store/ui";

function upload(form: FormData, token: string | null, onProgress: (p: number) => void): Promise<Job> {
  return new Promise((resolve, reject) => {
    const x = new XMLHttpRequest();
    x.open("POST", "/api/v1/ingestion/jobs");
    if (token) x.setRequestHeader("Authorization", `Bearer ${token}`);
    x.upload.onprogress = (e) => e.lengthComputable && onProgress(e.loaded / e.total);
    x.onload = () => {
      let body: { detail?: string } = {};
      try {
        body = JSON.parse(x.responseText);
      } catch {
        /* non-JSON */
      }
      if (x.status >= 200 && x.status < 300) resolve(body as unknown as Job);
      else reject(new Error(body.detail ?? `Upload failed (${x.status})`));
    };
    x.onerror = () => reject(new Error("Network error during upload"));
    x.send(form);
  });
}

function JobStages({ job }: { job: Job }) {
  const order =
    job.kind === "sensor"
      ? ["validate", "features"]
      : ["validate", "deduplicate", "store", "parse", "chunk", "extract", "index"];
  const done = new Map(job.stages.map((s) => [String(s.stage), s]));
  return (
    <ol className="flex flex-wrap gap-1">
      {order
        .filter((s) => s !== "deduplicate" || done.has("deduplicate"))
        .map((s) => (
          <li
            key={s}
            className={cx(
              "rounded-xs border px-1.5 font-mono text-2xs",
              done.has(s)
                ? "border-cyan/50 text-cyan"
                : job.status === "failed"
                  ? "border-hairline text-dim"
                  : "border-hairline text-dim",
            )}
          >
            {done.has(s) ? "✓" : "·"} {s}
          </li>
        ))}
    </ol>
  );
}

function EntityQueue() {
  const user = useUi((s) => s.user);
  const [status, setStatus] = useState<"pending" | "corrected" | "accepted" | "rejected">("pending");
  const q = useEntityQueue(status);
  const invalidate = useInvalidate();
  const [editing, setEditing] = useState<string | null>(null);
  const [value, setValue] = useState("");
  const nav = useNavigate();
  const act = async (e: Entity, action: "accept" | "correct" | "reject", corrected?: string) => {
    try {
      await unwrap(
        api.POST("/api/v1/entities/{entity_id}/review", {
          params: { path: { entity_id: e.entity_id } },
          body: { action, corrected_value: corrected ?? null },
        }),
      );
      toast.ok(`Entity ${action}ed`, `${e.entity_type}: ${e.value}`);
      setEditing(null);
      invalidate(qk.entities(status), qk.entities("accepted"), qk.entities("corrected"), qk.entities("rejected"));
    } catch (err) {
      toast.error("Review failed", (err as Error).message);
    }
  };
  const canReview = can(user, "entity:review");
  return (
    <div className="flex min-h-0 flex-col">
      <div className="flex items-center gap-2 border-b border-hairline p-2">
        <Segmented
          label="Queue status"
          value={status}
          onChange={setStatus}
          options={[
            { value: "pending", label: "Pending" },
            { value: "corrected", label: "Corrected" },
            { value: "accepted", label: "Accepted" },
            { value: "rejected", label: "Rejected" },
          ]}
        />
        {!canReview && <span className="text-xs text-dim">Review actions need the reliability or admin role.</span>}
      </div>
      <DataTable<Entity>
        name={`entities-${status}`}
        rows={q.data ?? []}
        rowId={(e) => e.entity_id}
        height={380}
        emptyTitle="Queue empty"
        columns={[
          { key: "entity_type", header: "Type", width: 110, cell: (e) => <Badge>{humanize(e.entity_type)}</Badge> },
          {
            key: "value",
            header: "Extracted",
            width: 150,
            cell: (e) => <span className="font-mono text-xs text-bone">{e.value}</span>,
          },
          {
            key: "normalized",
            header: "Normalised",
            width: 130,
            cell: (e) => <span className="font-mono text-xs">{e.corrected_value ?? e.normalized}</span>,
          },
          {
            key: "confidence",
            header: "Conf.",
            width: 60,
            align: "right",
            cell: (e) => <span className="font-mono text-xs">{e.confidence.toFixed(2)}</span>,
          },
          { key: "method", header: "Method", width: 90 },
          {
            key: "document_id",
            header: "Source",
            width: 140,
            cell: (e) => (
              <button
                onClick={() => nav(`/evidence?doc=${e.document_id}`)}
                className="font-mono text-xs text-amber hover:underline"
              >
                {e.document_id} p{e.page_no}
              </button>
            ),
          },
          {
            key: "actions",
            header: "Review",
            width: 210,
            sortable: false,
            value: () => "",
            cell: (e) =>
              !canReview || status !== "pending" ? (
                <span className="font-mono text-2xs text-dim">{e.review_status}</span>
              ) : editing === e.entity_id ? (
                <form
                  className="flex gap-1"
                  onSubmit={(ev) => {
                    ev.preventDefault();
                    act(e, "correct", value);
                  }}
                >
                  <label className="sr-only" htmlFor={`fix-${e.entity_id}`}>
                    Corrected value
                  </label>
                  <input
                    id={`fix-${e.entity_id}`}
                    autoFocus
                    value={value}
                    onChange={(x) => setValue(x.target.value)}
                    className="field h-6 text-xs"
                  />
                  <IconButton label="Save correction" type="submit">
                    <Check />
                  </IconButton>
                </form>
              ) : (
                <span className="flex gap-1">
                  <IconButton label={`Accept ${e.value}`} onClick={() => act(e, "accept")}>
                    <Check />
                  </IconButton>
                  <IconButton
                    label={`Correct ${e.value}`}
                    onClick={() => {
                      setEditing(e.entity_id);
                      setValue(e.normalized);
                    }}
                  >
                    <Pencil />
                  </IconButton>
                  <IconButton label={`Reject ${e.value}`} onClick={() => act(e, "reject")}>
                    <X />
                  </IconButton>
                </span>
              ),
          },
        ]}
      />
    </div>
  );
}

export default function Ingestion() {
  const user = useUi((s) => s.user);
  const token = useUi((s) => s.token);
  const assets = useAssets();
  const invalidate = useInvalidate();
  const nav = useNavigate();
  const [kind, setKind] = useState<"document" | "sensor">("document");
  const [access, setAccess] = useState("internal");
  const [docType, setDocType] = useState("uploaded");
  const [assetId, setAssetId] = useState<string>();
  const [progress, setProgress] = useState<number | null>(null);
  const [drag, setDrag] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  const jobs = useJobs();
  const canUpload = can(user, "ingestion:upload");

  const send = async (file: File) => {
    if (kind === "sensor" && !assetId) return toast.error("Choose the asset this sensor file belongs to");
    const f = new FormData();
    f.append("file", file);
    f.append("kind", kind);
    f.append("access_level", access);
    f.append("doc_type", docType);
    if (assetId) f.append("asset_id", assetId);
    setProgress(0);
    try {
      const job = await upload(f, token, setProgress);
      toast.ok(
        `Upload accepted: ${job.filename}`,
        `Job ${job.job_id} queued. Re-uploading identical bytes is detected by SHA-256 and never duplicates a document.`,
      );
      invalidate(qk.jobs);
    } catch (e) {
      toast.error("Upload rejected", (e as Error).message);
    } finally {
      setProgress(null);
    }
  };

  return (
    <div className="grid h-full min-h-[820px] grid-cols-1 gap-3 p-3 xl:grid-cols-[420px_minmax(0,1fr)]">
      <div className="flex flex-col gap-3">
        <Panel label="ingest" title="Upload" bodyClassName="space-y-3 p-3">
          {!canUpload ? (
            <EmptyState title="Upload not permitted" body="Your role can view ingestion jobs but cannot upload." />
          ) : (
            <>
              <Segmented
                label="Upload kind"
                value={kind}
                onChange={setKind}
                options={[
                  { value: "document", label: "Document" },
                  { value: "sensor", label: "Sensor CSV" },
                ]}
              />
              <div className="grid grid-cols-2 gap-2">
                <div>
                  <FieldLabel htmlFor="up-access">Access level</FieldLabel>
                  <Select
                    id="up-access"
                    label="Access level"
                    value={access}
                    onChange={setAccess}
                    options={(user?.clearance ?? ["internal"]).map((c) => ({ value: c, label: c }))}
                  />
                </div>
                {kind === "document" ? (
                  <div>
                    <FieldLabel htmlFor="up-type">Document type</FieldLabel>
                    <Select
                      id="up-type"
                      label="Document type"
                      value={docType}
                      onChange={setDocType}
                      options={[
                        "uploaded",
                        "work_order",
                        "inspection_report",
                        "manual_excerpt",
                        "vibration_survey",
                        "shift_log",
                      ].map((x) => ({ value: x, label: humanize(x) }))}
                    />
                  </div>
                ) : (
                  <div>
                    <FieldLabel htmlFor="up-asset">Asset</FieldLabel>
                    <Select
                      id="up-asset"
                      label="Asset"
                      value={assetId}
                      onChange={setAssetId}
                      options={(assets.data ?? []).map((a) => ({ value: a.asset_id, label: a.asset_id }))}
                    />
                  </div>
                )}
              </div>
              <div
                role="button"
                tabIndex={0}
                onClick={() => input.current?.click()}
                onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && input.current?.click()}
                onDragOver={(e) => {
                  e.preventDefault();
                  setDrag(true);
                }}
                onDragLeave={() => setDrag(false)}
                onDrop={(e) => {
                  e.preventDefault();
                  setDrag(false);
                  const f = e.dataTransfer.files[0];
                  if (f) send(f);
                }}
                className={cx(
                  "ticks flex h-40 cursor-pointer flex-col items-center justify-center gap-2 border border-dashed transition-colors",
                  drag ? "border-amber bg-amber/[0.06]" : "border-hairline hover:border-slate",
                )}
              >
                <UploadCloud className="h-6 w-6 stroke-[1.4] text-steel" aria-hidden />
                <p className="text-sm text-steel">
                  {kind === "document"
                    ? "PDF, DOCX, TXT or MD · max 20 MB"
                    : "CSV: timestamp,sampling_rate_hz,speed_rpm,load_pct,temperature_c,samples"}
                </p>
                <p className="font-mono text-2xs text-dim">drop file or click to browse</p>
                {progress != null && (
                  <div className="h-[3px] w-48 bg-hairline">
                    <div className="h-full bg-amber transition-[width]" style={{ width: `${progress * 100}%` }} />
                  </div>
                )}
              </div>
              <input
                ref={input}
                type="file"
                className="sr-only"
                accept={kind === "document" ? ".pdf,.docx,.txt,.md" : ".csv"}
                aria-label="Choose file to upload"
                onChange={(e) => {
                  const f = e.target.files?.[0];
                  if (f) send(f);
                  e.target.value = "";
                }}
              />
              <p className="text-xs text-dim">
                Files are validated by extension and magic bytes, size- and page-limited, hashed for idempotency, parsed
                (OCR fallback for image-only pages) and screened for prompt-injection text. Uploaded text is always
                treated as untrusted data.
              </p>
              {kind === "sensor" && (
                <a
                  href="/samples/sample_sensor_upload.csv"
                  download
                  className="inline-block font-mono text-xs text-amber hover:underline"
                >
                  Download a sample sensor CSV (synthetic)
                </a>
              )}
            </>
          )}
        </Panel>
        <Panel label="jobs" title="Ingestion jobs" bodyClassName="max-h-[420px] overflow-auto p-0">
          {(jobs.data ?? []).length === 0 ? (
            <EmptyState
              title="No uploads yet"
              body="Seeded documents were ingested through the same pipeline at setup."
            />
          ) : (
            jobs.data!.map((j) => (
              <div key={j.job_id} className="border-b border-hairline/60 px-3 py-2">
                <div className="flex items-center gap-2">
                  <span className="truncate text-sm text-bone">{j.filename}</span>
                  <Badge
                    tone={
                      j.status === "succeeded"
                        ? "moss"
                        : j.status === "failed"
                          ? "vermilion"
                          : j.status === "duplicate"
                            ? "ochre"
                            : "amber"
                    }
                  >
                    {j.status}
                  </Badge>
                  <span className="ml-auto font-mono text-2xs text-dim">{fmtDateTime(j.created_at).slice(5)}</span>
                </div>
                <div className="mt-1">
                  <JobStages job={j} />
                </div>
                {j.error && <p className="mt-1 text-xs text-vermilion">{j.error}</p>}
                {j.status !== "failed" && Object.keys(j.result).length > 0 && (
                  <p className="mt-1 font-mono text-2xs text-steel">
                    {j.kind === "document"
                      ? `${String(j.result.pages ?? "")} pages · ${String(j.result.chunks ?? "")} chunks · ${String(j.result.entities ?? "")} entities · parser ${String(j.result.parser ?? "")}${j.result.injection_suspect ? " · ⚠ injection text flagged" : ""}${j.result.duplicate ? ` · duplicate of ${String(j.result.document_id)}` : ""}`
                      : `${String(j.result.windows ?? "")} windows · ${String(j.result.events ?? "")} anomaly events`}
                  </p>
                )}
                {j.document_id && (
                  <button
                    onClick={() => nav(`/evidence?doc=${j.document_id}`)}
                    className="mt-0.5 font-mono text-2xs text-amber hover:underline"
                  >
                    open {j.document_id}
                  </button>
                )}
              </div>
            ))
          )}
        </Panel>
      </div>
      <Panel label="human review" title="Entity review & correction queue" bodyClassName="flex min-h-0 flex-col p-0">
        <EntityQueue />
        <p className="border-t border-hairline p-3 text-xs text-dim">
          Exact IDs that link to canonical records are auto-accepted. Fuzzy matches (e.g. “PMP 203”), unknown IDs and
          OCR-derived mentions wait here for a reviewer.
        </p>
      </Panel>
    </div>
  );
}
