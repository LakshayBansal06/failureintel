import { AlertTriangle } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { useDocument, useSpans } from "@/api/hooks";
import { downloadFile } from "@/api/client";
import { cx, fmtDate, humanize } from "@/lib/format";
import { Badge, Button, ErrorState, ProvenanceBadge, Segmented, Skeleton } from "./ui/primitives";

/**
 * Source viewer that highlights the exact cited span (chunk) and, optionally, extracted entities.
 * Text shown here is untrusted document content and is rendered as plain text only.
 */
export function DocumentViewer({
  documentId,
  chunkId,
  compact = false,
}: {
  documentId: string;
  chunkId?: string | null;
  compact?: boolean;
}) {
  const doc = useDocument(documentId);
  const spans = useSpans(documentId);
  const [mode, setMode] = useState<"spans" | "entities">("spans");
  const [active, setActive] = useState<string | null>(chunkId ?? null);
  const mark = useRef<HTMLElement | null>(null);
  useEffect(() => setActive(chunkId ?? null), [chunkId, documentId]);
  useEffect(() => {
    mark.current?.scrollIntoView({ block: "center", behavior: "smooth" });
  }, [active, doc.data]);

  const pages = useMemo(() => {
    if (!doc.data || !spans.data) return [];
    return doc.data.pages.map((p) => {
      const text = String(p.text ?? "");
      const pageNo = Number(p.page_no);
      const segs: {
        s: number;
        e: number;
        kind: "chunk" | "entity" | "plain";
        id?: string;
        label?: string;
        suspect?: boolean;
      }[] = [];
      const ranges =
        mode === "spans"
          ? spans.data.spans
              .filter((s) => s.page_no === pageNo)
              .map((s) => ({
                s: s.span_start,
                e: s.span_end,
                kind: "chunk" as const,
                id: s.chunk_id,
                suspect: !!(s.metadata as { injection_suspect?: boolean }).injection_suspect,
              }))
          : spans.data.entities
              .filter((e) => e.page_no === pageNo)
              .map((e) => ({
                s: e.span_start,
                e: e.span_end,
                kind: "entity" as const,
                id: e.entity_id,
                label: `${e.entity_type}: ${e.normalized} (${e.confidence.toFixed(2)}, ${e.review_status})`,
              }));
      ranges.sort((a, b) => a.s - b.s);
      let cur = 0;
      for (const r of ranges) {
        if (r.s < cur) continue;
        if (r.s > cur) segs.push({ s: cur, e: r.s, kind: "plain" });
        segs.push(r);
        cur = r.e;
      }
      if (cur < text.length) segs.push({ s: cur, e: text.length, kind: "plain" });
      return { pageNo, method: String(p.method), text, segs };
    });
  }, [doc.data, spans.data, mode]);

  if (doc.isLoading || spans.isLoading) return <Skeleton className="h-64 w-full" />;
  if (doc.error) return <ErrorState error={doc.error} onRetry={() => doc.refetch()} />;
  const d = doc.data!.document;
  const flags = d.flags as { injection_suspect?: boolean };
  return (
    <div className="flex min-h-0 flex-col gap-2">
      <div className="flex flex-wrap items-center gap-1.5">
        <span className="font-mono text-xs text-amber">{d.document_id}</span>
        <Badge>{humanize(d.doc_type)}</Badge>
        <ProvenanceBadge value={d.provenance} />
        <Badge tone={d.access_level === "internal" ? "neutral" : "ochre"}>{d.access_level}</Badge>
        <span className="font-mono text-2xs text-dim">
          {fmtDate(d.authored_at)} · {d.page_count} p · {d.parser}
        </span>
      </div>
      {!compact && <p className="text-md font-medium text-bone">{d.title}</p>}
      {flags?.injection_suspect && (
        <div
          role="note"
          className="flex items-start gap-2 rounded-xs border border-vermilion/50 bg-vermilion/5 p-2 text-sm text-steel"
        >
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-vermilion" aria-hidden />
          <span>
            This document contains text that looks like instructions to an AI system. It is treated as untrusted data
            only: it cannot change workflow policy, tool permissions or hypothesis status. Flagged spans are outlined in
            vermilion.
          </span>
        </div>
      )}
      <div className="flex items-center gap-2">
        <Segmented
          label="Highlight mode"
          value={mode}
          onChange={setMode}
          options={[
            { value: "spans", label: "Citable spans" },
            { value: "entities", label: "Entities" },
          ]}
        />
        <Button
          size="sm"
          variant="ghost"
          className="ml-auto"
          onClick={() => downloadFile(`/api/v1/documents/${d.document_id}/file`, d.filename)}
        >
          Original file
        </Button>
      </div>
      <div
        className={cx(
          "min-h-0 overflow-auto rounded-xs border border-hairline bg-obsidian/50 p-3",
          compact ? "max-h-[46vh]" : "max-h-[62vh]",
        )}
      >
        {pages.map((p) => (
          <div key={p.pageNo} className="mb-4 last:mb-0">
            <p className="micro mb-1.5">
              page {p.pageNo} · {p.method === "ocr" ? "OCR (rapidocr)" : p.method}
            </p>
            <p className="whitespace-pre-wrap font-mono text-sm leading-6 text-steel">
              {p.segs.map((sg, i) =>
                sg.kind === "plain" ? (
                  <span key={i}>{p.text.slice(sg.s, sg.e)}</span>
                ) : sg.kind === "chunk" ? (
                  <mark
                    key={i}
                    ref={(el) => {
                      if (sg.id === active) mark.current = el;
                    }}
                    onClick={() => setActive(sg.id!)}
                    title={sg.id}
                    className={cx(
                      "cursor-pointer rounded-[1px] bg-transparent text-steel transition-colors",
                      sg.id === active
                        ? "bg-amber/20 text-bone shadow-[inset_0_-1px_0_rgb(var(--amber))]"
                        : "hover:bg-raised",
                      sg.suspect && "outline outline-1 outline-vermilion/70",
                    )}
                  >
                    {p.text.slice(sg.s, sg.e)}
                  </mark>
                ) : (
                  <mark
                    key={i}
                    title={sg.label}
                    className="rounded-[1px] bg-cyan/15 text-bone shadow-[inset_0_-1px_0_rgb(var(--cyan))]"
                  >
                    {p.text.slice(sg.s, sg.e)}
                  </mark>
                ),
              )}
            </p>
          </div>
        ))}
      </div>
      {active && <p className="font-mono text-2xs text-dim">selected span {active}</p>}
    </div>
  );
}
