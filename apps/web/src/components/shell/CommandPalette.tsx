import { Command } from "cmdk";
import { Activity, Boxes, CornerDownLeft, FileText, Moon, Play, Search, Zap } from "lucide-react";
import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { useAssets, useDocuments, useIncidents } from "@/api/hooks";
import { useUi } from "@/store/ui";
import { Dialog } from "../ui/overlays";
import { Kbd } from "../ui/primitives";
import { NAV } from "./AppShell";

const itemCls =
  "flex h-8 cursor-pointer items-center gap-2.5 rounded-xs px-2 text-base text-steel aria-selected:bg-amber/10 aria-selected:text-bone [&_svg]:h-3.5 [&_svg]:w-3.5 [&_svg]:shrink-0";
const groupCls =
  "[&_[cmdk-group-heading]]:micro [&_[cmdk-group-heading]]:px-2 [&_[cmdk-group-heading]]:pb-1 [&_[cmdk-group-heading]]:pt-2.5";

export function CommandPalette() {
  const open = useUi((s) => s.paletteOpen);
  const setOpen = useUi((s) => s.setPalette);
  const inspect = useUi((s) => s.inspect);
  const nav = useNavigate();
  const [q, setQ] = useState("");
  const assets = useAssets();
  const incidents = useIncidents({});
  const docs = useDocuments();
  const go = (fn: () => void) => {
    fn();
    setOpen(false);
    setQ("");
  };
  return (
    <Dialog open={open} onOpenChange={setOpen} title="Command palette" width={640}>
      <Command label="Command palette" className="-m-4" loop>
        <div className="flex items-center gap-2 border-b border-hairline px-3">
          <Search className="h-4 w-4 text-dim" aria-hidden />
          <Command.Input
            value={q}
            onValueChange={setQ}
            autoFocus
            placeholder="Type a command, asset ID (PMP-314), incident (INC-0042) or a question…"
            className="h-11 flex-1 bg-transparent text-md text-bone outline-none placeholder:text-dim"
          />
        </div>
        <Command.List className="max-h-[52vh] overflow-auto p-2">
          <Command.Empty className="px-2 py-6 text-center text-sm text-dim">No matches.</Command.Empty>
          {q.trim().length > 3 && (
            <Command.Group heading="Ask the failure memory" className={groupCls}>
              <Command.Item
                value={`ask ${q}`}
                className={itemCls}
                onSelect={() => go(() => nav(`/memory?q=${encodeURIComponent(q.trim())}`))}
              >
                <Search /> Search evidence for “{q.trim()}”
                <CornerDownLeft className="ml-auto" />
              </Command.Item>
            </Command.Group>
          )}
          <Command.Group heading="Navigate" className={groupCls}>
            {NAV.map((n) => (
              <Command.Item key={n.to} value={`go ${n.label}`} className={itemCls} onSelect={() => go(() => nav(n.to))}>
                <n.icon /> {n.label}
                <span className="ml-auto font-mono text-2xs text-dim">g {n.key}</span>
              </Command.Item>
            ))}
            <Command.Item value="go ingestion upload" className={itemCls} onSelect={() => go(() => nav("/ingestion"))}>
              <FileText /> Ingestion & entity review
            </Command.Item>
          </Command.Group>
          <Command.Group heading="Actions" className={groupCls}>
            <Command.Item
              value="new incident create investigation"
              className={itemCls}
              onSelect={() => go(() => nav("/investigations?new=1"))}
            >
              <Activity /> Create incident and start investigation
            </Command.Item>
            <Command.Item
              value="run benchmark baselines b0 b5"
              className={itemCls}
              onSelect={() => go(() => nav("/benchmark?run=baselines"))}
            >
              <Play /> Run benchmark (B0–B5, dev split)
            </Command.Item>
            <Command.Item
              value="toggle theme paper dark"
              className={itemCls}
              onSelect={() => go(() => useUi.getState().setTheme(useUi.getState().theme === "dark" ? "light" : "dark"))}
            >
              <Moon /> Toggle dark / paper theme{" "}
              <span className="ml-auto">
                <Kbd>t</Kbd>
              </span>
            </Command.Item>
            <Command.Item
              value="toggle performance mode"
              className={itemCls}
              onSelect={() => go(() => useUi.getState().setPerfMode(!useUi.getState().perfMode))}
            >
              <Zap /> Toggle performance mode{" "}
              <span className="ml-auto">
                <Kbd>p</Kbd>
              </span>
            </Command.Item>
          </Command.Group>
          <Command.Group heading="Assets" className={groupCls}>
            {(assets.data ?? []).map((a) => (
              <Command.Item
                key={a.asset_id}
                value={`asset ${a.asset_id} ${a.name} ${a.asset_type} ${a.model}`}
                className={itemCls}
                onSelect={() =>
                  go(() => {
                    useUi.getState().setFocusAsset(a.asset_id);
                    nav(`/assets?asset=${a.asset_id}`);
                  })
                }
              >
                <Boxes /> <span className="font-mono text-sm text-bone">{a.asset_id}</span> {a.name}
                <span className="ml-auto font-mono text-2xs text-dim">{a.asset_type}</span>
              </Command.Item>
            ))}
          </Command.Group>
          <Command.Group heading="Incidents" className={groupCls}>
            {(incidents.data?.items ?? []).slice(0, 400).map((i) => (
              <Command.Item
                key={i.incident_id}
                value={`incident ${i.incident_id} ${i.asset_id} ${i.title}`}
                className={itemCls}
                onSelect={() => go(() => inspect({ kind: "incident", id: i.incident_id }))}
              >
                <Activity /> <span className="font-mono text-sm text-bone">{i.incident_id}</span>
                <span className="truncate">{i.title}</span>
              </Command.Item>
            ))}
          </Command.Group>
          <Command.Group heading="Documents" className={groupCls}>
            {(docs.data ?? []).map((d) => (
              <Command.Item
                key={d.document_id}
                value={`document ${d.document_id} ${d.title}`}
                className={itemCls}
                onSelect={() => go(() => nav(`/evidence?doc=${d.document_id}`))}
              >
                <FileText /> <span className="font-mono text-sm text-bone">{d.document_id}</span>
                <span className="truncate">{d.title}</span>
              </Command.Item>
            ))}
          </Command.Group>
        </Command.List>
      </Command>
    </Dialog>
  );
}
