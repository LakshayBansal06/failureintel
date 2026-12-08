import * as RDropdown from "@radix-ui/react-dropdown-menu";
import {
  flexRender,
  getCoreRowModel,
  getFilteredRowModel,
  getSortedRowModel,
  useReactTable,
  type ColumnDef,
  type SortingState,
  type VisibilityState,
} from "@tanstack/react-table";
import { useVirtualizer } from "@tanstack/react-virtual";
import { ArrowDown, ArrowUp, Columns3, Download, Search } from "lucide-react";
import { useMemo, useRef, useState, type ReactNode } from "react";
import { download, toCsv } from "@/lib/csv";
import { cx } from "@/lib/format";
import { EmptyState, IconButton } from "./primitives";

export interface Col<T> {
  key: string;
  header: string;
  cell?: (row: T) => ReactNode;
  value?: (row: T) => unknown;
  width?: number;
  align?: "left" | "right";
  hidden?: boolean;
  sortable?: boolean;
}

/** Sortable, filterable, column-toggleable, virtualized table with CSV export. */
export function DataTable<T extends object>({
  rows,
  columns,
  name,
  onRowClick,
  selectedId,
  rowId,
  height = 420,
  toolbar,
  emptyTitle = "No rows",
  dense = true,
}: {
  rows: T[];
  columns: Col<T>[];
  name: string;
  onRowClick?: (row: T) => void;
  selectedId?: string | null;
  rowId: (row: T) => string;
  height?: number | string;
  toolbar?: ReactNode;
  emptyTitle?: string;
  dense?: boolean;
}) {
  const [sorting, setSorting] = useState<SortingState>([]);
  const [filter, setFilter] = useState("");
  const [visibility, setVisibility] = useState<VisibilityState>(() =>
    Object.fromEntries(columns.filter((c) => c.hidden).map((c) => [c.key, false])),
  );
  const defs = useMemo<ColumnDef<T>[]>(
    () =>
      columns.map((c) => ({
        id: c.key,
        header: c.header,
        accessorFn: (r: T) => (c.value ? c.value(r) : (r as Record<string, unknown>)[c.key]),
        cell: (ctx) => (c.cell ? c.cell(ctx.row.original) : String(ctx.getValue() ?? "—")),
        enableSorting: c.sortable !== false,
        size: c.width,
        meta: { align: c.align },
      })),
    [columns],
  );
  const table = useReactTable({
    data: rows,
    columns: defs,
    state: { sorting, globalFilter: filter, columnVisibility: visibility },
    onSortingChange: setSorting,
    onGlobalFilterChange: setFilter,
    onColumnVisibilityChange: setVisibility,
    getCoreRowModel: getCoreRowModel(),
    getSortedRowModel: getSortedRowModel(),
    getFilteredRowModel: getFilteredRowModel(),
    globalFilterFn: (row, _id, value: string) => {
      const v = value.toLowerCase();
      return columns.some((c) => {
        const x = c.value ? c.value(row.original) : (row.original as Record<string, unknown>)[c.key];
        return (
          x != null &&
          String(typeof x === "object" ? JSON.stringify(x) : x)
            .toLowerCase()
            .includes(v)
        );
      });
    },
  });
  const model = table.getRowModel().rows;
  const parent = useRef<HTMLDivElement>(null);
  const rowH = dense ? 30 : 38;
  const virt = useVirtualizer({
    count: model.length,
    getScrollElement: () => parent.current,
    estimateSize: () => rowH,
    overscan: 12,
  });
  const visibleCols = table.getVisibleLeafColumns();
  const exportCsv = () => {
    const cols = columns.filter((c) => visibility[c.key] !== false);
    const data = model.map((r) =>
      Object.fromEntries(
        cols.map((c) => [c.key, c.value ? c.value(r.original) : (r.original as Record<string, unknown>)[c.key]]),
      ),
    );
    download(
      `${name}.csv`,
      toCsv(
        data,
        cols.map((c) => ({ key: c.key, header: c.header })),
      ),
    );
  };
  const template = visibleCols.map((c) => (c.columnDef.size ? `${c.columnDef.size}px` : "minmax(80px,1fr)")).join(" ");

  return (
    <div className="flex min-h-0 flex-col">
      <div className="flex items-center gap-2 border-b border-hairline px-2 py-1.5">
        <label className="relative flex items-center">
          <span className="sr-only">Filter {name}</span>
          <Search className="pointer-events-none absolute left-2 h-3.5 w-3.5 text-dim" aria-hidden />
          <input
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
            placeholder="Filter rows…"
            className="field h-7 w-56 pl-7 text-sm"
          />
        </label>
        {toolbar}
        <span className="ml-auto font-mono text-2xs text-dim tnum">
          {model.length} / {rows.length} rows
        </span>
        <RDropdown.Root>
          <RDropdown.Trigger asChild>
            <IconButton label="Choose columns">
              <Columns3 />
            </IconButton>
          </RDropdown.Trigger>
          <RDropdown.Portal>
            <RDropdown.Content
              align="end"
              sideOffset={4}
              className="z-[90] min-w-[180px] rounded-xs border border-hairline bg-raised p-1 shadow-raised"
            >
              {table.getAllLeafColumns().map((c) => (
                <RDropdown.CheckboxItem
                  key={c.id}
                  checked={c.getIsVisible()}
                  onCheckedChange={(v) => c.toggleVisibility(!!v)}
                  onSelect={(e) => e.preventDefault()}
                  className="flex h-7 cursor-pointer items-center gap-2 rounded-xs px-2 text-sm text-steel outline-none data-[highlighted]:bg-amber/10 data-[highlighted]:text-bone"
                >
                  <span
                    className={cx(
                      "inline-block h-2.5 w-2.5 border",
                      c.getIsVisible() ? "border-amber bg-amber" : "border-slate",
                    )}
                    aria-hidden
                  />
                  {String(c.columnDef.header)}
                </RDropdown.CheckboxItem>
              ))}
            </RDropdown.Content>
          </RDropdown.Portal>
        </RDropdown.Root>
        <IconButton label="Export CSV" onClick={exportCsv}>
          <Download />
        </IconButton>
      </div>
      <div role="table" aria-label={name} aria-rowcount={model.length} className="min-h-0 flex-1">
        <div role="rowgroup" className="border-b border-hairline bg-graphite">
          {table.getHeaderGroups().map((hg) => (
            <div role="row" key={hg.id} className="grid" style={{ gridTemplateColumns: template }}>
              {hg.headers.map((h) => {
                const sorted = h.column.getIsSorted();
                const align = (h.column.columnDef.meta as { align?: string } | undefined)?.align;
                return (
                  <div
                    role="columnheader"
                    key={h.id}
                    aria-sort={sorted === "asc" ? "ascending" : sorted === "desc" ? "descending" : "none"}
                    className={cx("px-2", align === "right" && "text-right")}
                  >
                    <button
                      disabled={!h.column.getCanSort()}
                      onClick={h.column.getToggleSortingHandler()}
                      className={cx(
                        "micro inline-flex h-7 items-center gap-1 hover:text-bone disabled:hover:text-dim",
                        sorted && "text-amber",
                      )}
                    >
                      {flexRender(h.column.columnDef.header, h.getContext())}
                      {sorted === "asc" ? (
                        <ArrowUp className="h-3 w-3" aria-hidden />
                      ) : sorted === "desc" ? (
                        <ArrowDown className="h-3 w-3" aria-hidden />
                      ) : null}
                    </button>
                  </div>
                );
              })}
            </div>
          ))}
        </div>
        {model.length === 0 ? (
          <EmptyState title={emptyTitle} body={filter ? "No rows match the filter." : undefined} />
        ) : (
          <div ref={parent} role="rowgroup" className="overflow-auto" style={{ height }}>
            <div style={{ height: virt.getTotalSize(), position: "relative" }}>
              {virt.getVirtualItems().map((vi) => {
                const row = model[vi.index];
                const id = rowId(row.original);
                return (
                  <div
                    role="row"
                    key={row.id}
                    aria-selected={selectedId === id}
                    tabIndex={onRowClick ? 0 : -1}
                    onClick={() => onRowClick?.(row.original)}
                    onKeyDown={(e) => {
                      if (onRowClick && (e.key === "Enter" || e.key === " ")) {
                        e.preventDefault();
                        onRowClick(row.original);
                      }
                    }}
                    className={cx(
                      "absolute left-0 top-0 grid w-full items-center border-b border-hairline/60 text-base transition-colors duration-100",
                      onRowClick && "cursor-pointer hover:bg-raised/70 focus-visible:bg-raised",
                      selectedId === id && "bg-amber/[0.07] shadow-[inset_2px_0_0_rgb(var(--amber))]",
                    )}
                    style={{ height: vi.size, transform: `translateY(${vi.start}px)`, gridTemplateColumns: template }}
                  >
                    {row.getVisibleCells().map((cell) => {
                      const align = (cell.column.columnDef.meta as { align?: string } | undefined)?.align;
                      return (
                        <div
                          role="cell"
                          key={cell.id}
                          className={cx("truncate px-2 tnum", align === "right" && "text-right")}
                        >
                          {flexRender(cell.column.columnDef.cell, cell.getContext())}
                        </div>
                      );
                    })}
                  </div>
                );
              })}
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
