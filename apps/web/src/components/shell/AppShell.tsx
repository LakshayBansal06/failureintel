import * as RDropdown from "@radix-ui/react-dropdown-menu";
import { AnimatePresence, motion, useReducedMotion } from "framer-motion";
import {
  Activity,
  BookOpenCheck,
  Boxes,
  Cpu,
  FileSearch,
  Gauge as GaugeIcon,
  History,
  Layers,
  LogOut,
  Moon,
  Network,
  PanelLeftClose,
  PanelLeftOpen,
  Search,
  Settings,
  Sun,
  Upload,
  Waves,
  Zap,
} from "lucide-react";
import { useEffect, useRef, type ReactNode } from "react";
import { NavLink, useLocation, useNavigate } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { useSystemInfo } from "@/api/hooks";
import { cx, fmtDate } from "@/lib/format";
import { useUi } from "@/store/ui";
import { Badge, IconButton, Kbd, Led, Tip } from "../ui/primitives";
import { CommandPalette } from "./CommandPalette";
import { HelpOverlay } from "./HelpOverlay";
import { InspectorDrawer } from "./Inspector";

export const NAV = [
  { to: "/", n: "01", label: "Overview", icon: GaugeIcon, key: "o" },
  { to: "/assets", n: "02", label: "Asset Explorer", icon: Boxes, key: "a" },
  { to: "/graph", n: "03", label: "Knowledge Graph", icon: Network, key: "k" },
  { to: "/sensors", n: "04", label: "Sensor Intelligence", icon: Waves, key: "s" },
  { to: "/investigations", n: "05", label: "Investigations", icon: Activity, key: "i" },
  { to: "/memory", n: "06", label: "Failure Memory", icon: History, key: "m" },
  { to: "/evidence", n: "07", label: "Evidence & Audit", icon: FileSearch, key: "e" },
  { to: "/benchmark", n: "08", label: "Benchmark", icon: BookOpenCheck, key: "b" },
] as const;
const AUX = [
  { to: "/ingestion", label: "Ingestion", icon: Upload, key: "u" },
  { to: "/settings", label: "Settings", icon: Settings, key: "," },
  { to: "/design", label: "Design system", icon: Layers, key: "d" },
] as const;

function Rail() {
  const open = useUi((s) => s.railOpen);
  const toggle = useUi((s) => s.toggleRail);
  const item = (to: string, label: string, Icon: typeof Boxes, n?: string, key?: string) => (
    <NavLink
      key={to}
      to={to}
      end={to === "/"}
      className={({ isActive }) =>
        cx(
          "group relative flex h-9 items-center gap-3 rounded-xs px-2.5 transition-colors duration-150 ease-instrument",
          isActive ? "bg-raised text-bone shadow-panel" : "text-steel hover:bg-raised/60 hover:text-bone",
        )
      }
    >
      {({ isActive }) => (
        <>
          {isActive && (
            <motion.span
              layoutId="rail-active"
              className="absolute inset-y-1.5 left-0 w-[2px] bg-amber"
              transition={{ duration: 0.2 }}
            />
          )}
          <Icon className={cx("h-[17px] w-[17px] shrink-0 stroke-[1.6]", isActive && "text-amber")} aria-hidden />
          {open ? (
            <>
              <span className="truncate text-base">{label}</span>
              <span className="ml-auto font-mono text-2xs text-dim">{n ?? (key ? `g ${key}` : "")}</span>
            </>
          ) : (
            <span className="sr-only">{label}</span>
          )}
        </>
      )}
    </NavLink>
  );
  return (
    <nav
      aria-label="Primary"
      className={cx(
        "flex shrink-0 flex-col border-r border-hairline bg-graphite transition-[width] duration-200 ease-instrument",
        open ? "w-rail-open" : "w-rail",
      )}
    >
      <div className="flex h-12 items-center gap-2.5 border-b border-hairline px-3">
        <img src="/mark.svg" alt="" className="h-6 w-6" />
        {open && (
          <div className="leading-none">
            <p className="font-display text-xl font-semibold tracking-[0.06em] text-bone">FAILUREINTEL</p>
            <p className="micro mt-0.5">forensic control room</p>
          </div>
        )}
      </div>
      <div className="flex flex-1 flex-col gap-0.5 overflow-y-auto p-2">
        {open && <p className="micro px-2.5 pb-1 pt-2">investigate</p>}
        {NAV.map((n) =>
          open ? (
            item(n.to, n.label, n.icon, n.n)
          ) : (
            <Tip key={n.to} content={n.label} side="right">
              {item(n.to, n.label, n.icon, n.n)}
            </Tip>
          ),
        )}
        {open && <p className="micro px-2.5 pb-1 pt-4">operate</p>}
        {!open && <div className="my-2 h-px bg-hairline" />}
        {AUX.map((n) =>
          open ? (
            item(n.to, n.label, n.icon, undefined, n.key)
          ) : (
            <Tip key={n.to} content={n.label} side="right">
              {item(n.to, n.label, n.icon)}
            </Tip>
          ),
        )}
      </div>
      <div className="border-t border-hairline p-2">
        <IconButton label={open ? "Collapse navigation ([)" : "Expand navigation ([)"} onClick={toggle}>
          {open ? <PanelLeftClose /> : <PanelLeftOpen />}
        </IconButton>
      </div>
    </nav>
  );
}

function CommandBar() {
  const { data: info } = useSystemInfo();
  const user = useUi((s) => s.user);
  const theme = useUi((s) => s.theme);
  const setTheme = useUi((s) => s.setTheme);
  const perf = useUi((s) => s.perfMode);
  const setPerf = useUi((s) => s.setPerfMode);
  const setPalette = useUi((s) => s.setPalette);
  const setSession = useUi((s) => s.setSession);
  const qc = useQueryClient();
  const loc = useLocation();
  const page = [...NAV, ...AUX].find((n) => (n.to === "/" ? loc.pathname === "/" : loc.pathname.startsWith(n.to)));
  const llm = info?.llm as { label?: string; offline?: boolean } | undefined;
  return (
    <header className="flex h-12 shrink-0 items-center gap-3 border-b border-hairline bg-graphite/80 px-4 backdrop-blur">
      <div className="flex min-w-0 items-baseline gap-2">
        <span className="font-mono text-xs text-dim">{"n" in (page ?? {}) ? (page as { n: string }).n : "··"}</span>
        <h1 className="truncate font-display text-xl font-semibold uppercase tracking-[0.04em]">
          {page?.label ?? "FailureIntel"}
        </h1>
      </div>
      <button
        onClick={() => setPalette(true)}
        className="ml-4 flex h-8 w-[min(360px,28vw)] shrink-0 items-center gap-2 rounded-xs border border-hairline bg-obsidian/60 px-2.5 text-left text-steel transition-colors hover:border-slate"
        aria-keyshortcuts="Control+K"
      >
        <Search className="h-3.5 w-3.5" aria-hidden />
        <span className="flex-1 truncate text-sm">Search assets, incidents, actions…</span>
        <Kbd>Ctrl</Kbd>
        <Kbd>K</Kbd>
      </button>
      <div className="ml-auto flex shrink-0 items-center gap-2 whitespace-nowrap">
        {info && (
          <>
            <Tip content={`Data horizon: the synthetic casebook ends ${fmtDate(info.data_horizon)}`}>
              <span className="hidden whitespace-nowrap font-mono text-2xs text-dim 2xl:inline">
                horizon {fmtDate(info.data_horizon)}
              </span>
            </Tip>
            <Badge tone="slate" title="All demonstration data is synthetic">
              ◇ synthetic data
            </Badge>
            <Tip
              content={
                llm?.offline
                  ? "No LLM is called. Answers are extractive and template-based, built only from verified evidence."
                  : `Narratives rephrased by ${llm?.label}`
              }
            >
              <span>
                <Badge tone={llm?.offline ? "cyan" : "amber"}>
                  <Cpu className="h-3 w-3" aria-hidden /> {llm?.label ?? "…"}
                </Badge>
              </span>
            </Tip>
          </>
        )}
        <IconButton label={`Performance mode ${perf ? "on" : "off"} (p)`} active={perf} onClick={() => setPerf(!perf)}>
          <Zap />
        </IconButton>
        <IconButton
          label={`Switch to ${theme === "dark" ? "paper" : "dark"} theme (t)`}
          onClick={() => setTheme(theme === "dark" ? "light" : "dark")}
        >
          {theme === "dark" ? <Sun /> : <Moon />}
        </IconButton>
        <RDropdown.Root>
          <RDropdown.Trigger asChild>
            <button className="flex h-8 items-center gap-2 rounded-xs border border-hairline px-2 hover:border-slate">
              <Led status="live" />
              <span className="sr-only">Account menu: </span>
              <span className="whitespace-nowrap text-sm text-bone">{user?.name}</span>
              <span className="font-mono text-2xs uppercase text-amber">{user?.role}</span>
            </button>
          </RDropdown.Trigger>
          <RDropdown.Portal>
            <RDropdown.Content
              align="end"
              sideOffset={6}
              className="z-[90] w-60 rounded-xs border border-hairline bg-raised p-1 shadow-raised"
            >
              <div className="px-2 py-1.5">
                <p className="text-sm text-bone">{user?.email}</p>
                <p className="font-mono text-2xs text-dim">clearance: {user?.clearance.join(", ")}</p>
              </div>
              <RDropdown.Separator className="my-1 h-px bg-hairline" />
              <RDropdown.Item
                onSelect={() => {
                  setSession(null, null);
                  qc.clear();
                }}
                className="flex h-8 cursor-pointer items-center gap-2 rounded-xs px-2 text-sm text-steel outline-none data-[highlighted]:bg-amber/10 data-[highlighted]:text-bone"
              >
                <LogOut className="h-3.5 w-3.5" aria-hidden /> Sign out
              </RDropdown.Item>
            </RDropdown.Content>
          </RDropdown.Portal>
        </RDropdown.Root>
      </div>
    </header>
  );
}

function useShortcuts() {
  const nav = useNavigate();
  const pending = useRef<number | null>(null);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const s = useUi.getState();
      const target = e.target as HTMLElement;
      const typing = /INPUT|TEXTAREA|SELECT/.test(target.tagName) || target.isContentEditable;
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        s.setPalette(!s.paletteOpen);
        return;
      }
      if (typing || e.ctrlKey || e.metaKey || e.altKey) return;
      if (pending.current) {
        const all = [...NAV, ...AUX];
        const hit = all.find((n) => n.key === e.key);
        window.clearTimeout(pending.current);
        pending.current = null;
        if (hit) {
          e.preventDefault();
          nav(hit.to);
        }
        return;
      }
      if (e.key === "g") pending.current = window.setTimeout(() => (pending.current = null), 900);
      else if (e.key === "?") s.setHelp(!s.helpOpen);
      else if (e.key === "[") s.toggleRail();
      else if (e.key === "t") s.setTheme(s.theme === "dark" ? "light" : "dark");
      else if (e.key === "p") s.setPerfMode(!s.perfMode);
      else if (e.key === "Escape") s.inspect(null);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [nav]);
}

export function AppShell({ children }: { children: ReactNode }) {
  useShortcuts();
  const loc = useLocation();
  const reduce = useReducedMotion();
  return (
    <div className="flex h-full overflow-hidden">
      <a
        href="#main"
        className="sr-only focus:not-sr-only focus:absolute focus:left-2 focus:top-2 focus:z-[200] focus:bg-amber focus:px-3 focus:py-1 focus:text-amber-ink"
      >
        Skip to content
      </a>
      <Rail />
      <div className="flex min-w-0 flex-1 flex-col">
        <CommandBar />
        <div className="flex min-h-0 flex-1">
          <main id="main" className="grid-bg min-w-0 flex-1 overflow-auto" tabIndex={-1}>
            <AnimatePresence mode="wait" initial={false}>
              <motion.div
                key={loc.pathname.split("/")[1]}
                initial={reduce ? false : { opacity: 0, y: 6 }}
                animate={{ opacity: 1, y: 0 }}
                exit={reduce ? undefined : { opacity: 0, y: -4 }}
                transition={{ duration: 0.2, ease: [0.22, 0.61, 0.36, 1] }}
                className="h-full"
              >
                {children}
              </motion.div>
            </AnimatePresence>
          </main>
          <InspectorDrawer />
        </div>
      </div>
      <CommandPalette />
      <HelpOverlay />
    </div>
  );
}
