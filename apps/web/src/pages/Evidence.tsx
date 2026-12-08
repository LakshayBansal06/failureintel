import { useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { useAudit, useClaims, useContradictions, useDocuments } from "@/api/hooks";
import type { AuditOut, DocumentOut } from "@/api/types";
import { DocumentViewer } from "@/components/DocumentViewer";
import { DataTable } from "@/components/ui/DataTable";
import {
  Badge,
  Button,
  EmptyState,
  FieldLabel,
  Panel,
  ProvenanceBadge,
  Select,
  Tabs,
  TabPanel,
} from "@/components/ui/primitives";
import { fmtDate, fmtDateTime, humanize } from "@/lib/format";
import { can, useUi } from "@/store/ui";

function AuditLog() {
  const [f, setF] = useState<{
    actor_id?: string;
    action?: string;
    entity_type?: string;
    date_from?: string;
    date_to?: string;
  }>({});
  const [page, setPage] = useState(0);
  const q = useAudit({ ...f, offset: page * 200, limit: 200 }, true);
  const items = q.data?.items ?? [];
  return (
    <div className="flex min-h-0 flex-col">
      <div className="grid grid-cols-2 gap-2 border-b border-hairline p-2 md:grid-cols-5">
        <div>
          <FieldLabel htmlFor="au-actor">Actor</FieldLabel>
          <Select
            id="au-actor"
            label="Actor"
            value={f.actor_id ?? "all"}
            onChange={(v) => setF({ ...f, actor_id: v === "all" ? undefined : v })}
            options={[
              { value: "all", label: "All" },
              ...["U-ENG-1", "U-REL-1", "U-MGR-1", "U-ADM-1", "seed", "anonymous"].map((x) => ({ value: x, label: x })),
            ]}
          />
        </div>
        <div>
          <FieldLabel htmlFor="au-action">Action prefix</FieldLabel>
          <input
            id="au-action"
            className="field"
            value={f.action ?? ""}
            onChange={(e) => setF({ ...f, action: e.target.value || undefined })}
            placeholder="e.g. review, document"
          />
        </div>
        <div>
          <FieldLabel htmlFor="au-entity">Entity</FieldLabel>
          <Select
            id="au-entity"
            label="Entity type"
            value={f.entity_type ?? "all"}
            onChange={(v) => setF({ ...f, entity_type: v === "all" ? undefined : v })}
            options={[
              { value: "all", label: "All" },
              ...[
                "investigation",
                "incident",
                "document",
                "ingestion_job",
                "entity",
                "user",
                "query",
                "benchmark_group",
                "model",
                "upload",
              ].map((x) => ({ value: x, label: x })),
            ]}
          />
        </div>
        <div>
          <FieldLabel htmlFor="au-from">From</FieldLabel>
          <input
            id="au-from"
            type="date"
            className="field"
            value={f.date_from?.slice(0, 10) ?? ""}
            onChange={(e) => setF({ ...f, date_from: e.target.value ? `${e.target.value}T00:00:00` : undefined })}
          />
        </div>
        <div>
          <FieldLabel htmlFor="au-to">To</FieldLabel>
          <input
            id="au-to"
            type="date"
            className="field"
            value={f.date_to?.slice(0, 10) ?? ""}
            onChange={(e) => setF({ ...f, date_to: e.target.value ? `${e.target.value}T23:59:59` : undefined })}
          />
        </div>
      </div>
      <DataTable<AuditOut>
        name="audit-events"
        rows={items}
        rowId={(r) => String(r.event_id)}
        height={420}
        columns={[
          { key: "event_id", header: "#", width: 64, align: "right" },
          {
            key: "created_at",
            header: "Time (UTC)",
            width: 150,
            cell: (r) => <span className="font-mono text-xs">{fmtDateTime(r.created_at)}</span>,
          },
          {
            key: "actor_id",
            header: "Actor",
            width: 96,
            cell: (r) => <span className="font-mono text-xs">{r.actor_id}</span>,
          },
          {
            key: "action",
            header: "Action",
            width: 190,
            cell: (r) => <span className="font-mono text-xs text-amber">{r.action}</span>,
          },
          {
            key: "entity",
            header: "Entity",
            value: (r) => `${r.entity_type} ${r.entity_id}`,
            cell: (r) => (
              <span className="font-mono text-xs">
                {r.entity_type} · {r.entity_id}
              </span>
            ),
          },
          {
            key: "payload",
            header: "Payload",
            value: (r) => JSON.stringify(r.payload),
            cell: (r) => <span className="truncate font-mono text-2xs text-dim">{JSON.stringify(r.payload)}</span>,
          },
        ]}
      />
      <div className="flex items-center gap-2 border-t border-hairline p-2">
        <span className="font-mono text-2xs text-dim">{q.data?.total ?? 0} events total</span>
        <Button size="sm" className="ml-auto" disabled={page === 0} onClick={() => setPage(page - 1)}>
          Newer
        </Button>
        <Button size="sm" disabled={(page + 1) * 200 >= (q.data?.total ?? 0)} onClick={() => setPage(page + 1)}>
          Older
        </Button>
      </div>
    </div>
  );
}

export default function Evidence() {
  const [params, setParams] = useSearchParams();
  const user = useUi((s) => s.user);
  const inspect = useUi((s) => s.inspect);
  const [docType, setDocType] = useState("all");
  const docs = useDocuments(docType === "all" ? {} : { doc_type: docType });
  const claims = useClaims();
  const contra = useContradictions();
  const docId = params.get("doc") ?? docs.data?.[0]?.document_id ?? null;
  const [tab, setTab] = useState(params.get("tab") ?? "documents");
  const types = useMemo(
    () => [
      "work_order",
      "inspection_report",
      "vibration_survey",
      "manual_excerpt",
      "field_note",
      "shift_log",
      "warranty_claim",
      "vendor_bulletin",
      "uploaded",
    ],
    [],
  );
  const canAudit = can(user, "audit:read");

  return (
    <div className="h-full p-3">
      <Panel bodyClassName="flex min-h-[820px] flex-col p-0" className="h-full">
        <Tabs
          value={tab}
          onChange={setTab}
          tabs={[
            { value: "documents", label: "Source documents", count: docs.data?.length },
            { value: "claims", label: "Claim verification", count: claims.data?.length },
            { value: "contradictions", label: "Contradictions", count: contra.data?.length },
            ...(canAudit ? [{ value: "audit", label: "Audit log" }] : []),
          ]}
        >
          <TabPanel value="documents" className="grid min-h-0 grid-cols-1 gap-0 xl:grid-cols-[460px_minmax(0,1fr)]">
            <div className="flex min-h-0 flex-col border-r border-hairline">
              <div className="border-b border-hairline p-2">
                <Select
                  label="Document type"
                  value={docType}
                  onChange={setDocType}
                  options={[
                    { value: "all", label: "All document types" },
                    ...types.map((x) => ({ value: x, label: humanize(x) })),
                  ]}
                />
              </div>
              <DataTable<DocumentOut>
                name="documents"
                rows={docs.data ?? []}
                rowId={(d) => d.document_id}
                selectedId={docId}
                height={640}
                onRowClick={(d) => setParams({ doc: d.document_id })}
                columns={[
                  {
                    key: "document_id",
                    header: "ID",
                    width: 88,
                    cell: (d) => <span className="font-mono text-xs text-amber">{d.document_id}</span>,
                  },
                  { key: "title", header: "Title", cell: (d) => <span className="truncate text-sm">{d.title}</span> },
                  {
                    key: "authored_at",
                    header: "Dated",
                    width: 92,
                    cell: (d) => <span className="font-mono text-xs">{fmtDate(d.authored_at)}</span>,
                  },
                  { key: "doc_type", header: "Type", width: 120, hidden: true },
                  { key: "access_level", header: "Access", width: 90, hidden: true },
                  {
                    key: "flags",
                    header: "Flags",
                    width: 64,
                    value: (d) => ((d.flags as { injection_suspect?: boolean }).injection_suspect ? "untrusted" : ""),
                    cell: (d) =>
                      (d.flags as { injection_suspect?: boolean }).injection_suspect ? (
                        <Badge tone="vermilion">inj.</Badge>
                      ) : null,
                  },
                ]}
              />
            </div>
            <div className="min-h-0 overflow-auto p-3">
              {docId ? (
                <DocumentViewer documentId={docId} chunkId={params.get("chunk")} />
              ) : (
                <EmptyState title="No document selected" />
              )}
            </div>
          </TabPanel>
          <TabPanel value="claims" className="p-0">
            <DataTable
              name="claims"
              rows={claims.data ?? []}
              rowId={(c) => c.claim_id}
              height={700}
              onRowClick={(c) => inspect({ kind: "incident", id: c.incident_id })}
              emptyTitle="No claims yet — run an investigation"
              columns={[
                {
                  key: "claim_id",
                  header: "Claim",
                  width: 170,
                  cell: (c) => <span className="font-mono text-xs">{c.claim_id}</span>,
                },
                {
                  key: "investigation_id",
                  header: "Investigation",
                  width: 130,
                  cell: (c) => <span className="font-mono text-xs text-amber">{c.investigation_id}</span>,
                },
                {
                  key: "incident_id",
                  header: "Incident",
                  width: 90,
                  cell: (c) => <span className="font-mono text-xs">{c.incident_id}</span>,
                },
                { key: "text", header: "Claim text" },
                {
                  key: "evidence_ids",
                  header: "Cited evidence",
                  width: 220,
                  value: (c) => c.evidence_ids.join(" "),
                  cell: (c) => <span className="truncate font-mono text-2xs text-dim">{c.evidence_ids.join(" ")}</span>,
                },
                {
                  key: "verdict",
                  header: "Verdict",
                  width: 110,
                  cell: (c) => (
                    <Badge
                      tone={c.verdict === "supported" ? "moss" : c.verdict === "conflicting" ? "vermilion" : "ochre"}
                    >
                      {c.verdict}
                    </Badge>
                  ),
                },
                {
                  key: "support_score",
                  header: "Support",
                  width: 80,
                  align: "right",
                  cell: (c) => <span className="font-mono text-xs">{c.support_score.toFixed(2)}</span>,
                },
              ]}
            />
          </TabPanel>
          <TabPanel value="contradictions" className="p-0">
            <DataTable
              name="contradictions"
              rows={contra.data ?? []}
              rowId={(c) => c.contradiction_id}
              height={700}
              onRowClick={(c) => inspect({ kind: "incident", id: c.incident_id })}
              columns={[
                {
                  key: "incident_id",
                  header: "Incident",
                  width: 96,
                  cell: (c) => <span className="font-mono text-xs text-amber">{c.incident_id}</span>,
                },
                { key: "field", header: "Field", width: 70 },
                {
                  key: "a",
                  header: "Record A",
                  value: (c) => `${c.source_a} ${c.value_a}`,
                  cell: (c) => (
                    <button
                      onClick={(e) => {
                        e.stopPropagation();
                        setParams({ doc: c.source_a });
                        setTab("documents");
                      }}
                      className="truncate text-left text-sm hover:text-amber"
                    >
                      <span className="font-mono text-xs text-dim">{c.source_a}</span> {c.value_a}
                    </button>
                  ),
                },
                {
                  key: "b",
                  header: "Record B",
                  value: (c) => `${c.source_b} ${c.value_b}`,
                  cell: (c) => (
                    <button
                      onClick={(e) => {
                        e.stopPropagation();
                        setParams({ doc: c.source_b });
                        setTab("documents");
                      }}
                      className="truncate text-left text-sm hover:text-amber"
                    >
                      <span className="font-mono text-xs text-dim">{c.source_b}</span> {c.value_b}
                    </button>
                  ),
                },
                {
                  key: "detected_by",
                  header: "Source",
                  width: 170,
                  cell: (c) => <span className="font-mono text-2xs text-dim">{c.detected_by}</span>,
                },
                { key: "status", header: "Status", width: 80 },
              ]}
            />
            <p className="p-3 text-xs text-dim">
              Contradictory evidence is displayed, not discarded. Investigations surface contradictions touching the
              incident and its retrieved precedents. <ProvenanceBadge value="synthetic" />
            </p>
          </TabPanel>
          {canAudit && (
            <TabPanel value="audit" className="flex min-h-0 flex-col">
              <AuditLog />
            </TabPanel>
          )}
        </Tabs>
      </Panel>
    </div>
  );
}
