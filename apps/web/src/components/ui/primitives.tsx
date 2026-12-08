import * as RSelect from "@radix-ui/react-select";
import * as RSwitch from "@radix-ui/react-switch";
import * as RTabs from "@radix-ui/react-tabs";
import * as RTooltip from "@radix-ui/react-tooltip";
import { animate, useMotionValue, useReducedMotion } from "framer-motion";
import { Check, ChevronDown, Loader2 } from "lucide-react";
import { forwardRef, useEffect, useRef, useState, type ButtonHTMLAttributes, type ReactNode } from "react";
import { OUTCOME_LABEL, OUTCOME_STYLE, SEVERITY_STYLE, cx, humanize } from "@/lib/format";

/* ------------------------------------------------------------------ Panel */
export function Panel({
  title,
  label,
  actions,
  children,
  className,
  bodyClassName,
  ticks = true,
  id,
}: {
  title?: ReactNode;
  label?: string;
  actions?: ReactNode;
  children: ReactNode;
  className?: string;
  bodyClassName?: string;
  ticks?: boolean;
  id?: string;
}) {
  return (
    <section
      id={id}
      className={cx("surface flex min-h-0 flex-col", ticks && "ticks", className)}
      aria-label={typeof title === "string" ? title : label}
    >
      {(title || label || actions) && (
        <header className="flex h-9 shrink-0 items-center gap-3 border-b border-hairline px-3">
          {label && <span className="micro">{label}</span>}
          {title && (
            <h2 className="truncate font-display text-lg font-semibold uppercase tracking-wide text-bone">{title}</h2>
          )}
          <div className="ml-auto flex items-center gap-1.5">{actions}</div>
        </header>
      )}
      <div className={cx("min-h-0 flex-1", bodyClassName ?? "p-3")}>{children}</div>
    </section>
  );
}

/* ------------------------------------------------------------------ Button */
type Variant = "primary" | "secondary" | "ghost" | "danger";
const variants: Record<Variant, string> = {
  primary: "bg-amber text-amber-ink hover:brightness-110 border border-amber",
  secondary: "bg-raised text-bone border border-hairline hover:border-slate",
  ghost: "text-steel hover:text-bone hover:bg-raised border border-transparent",
  danger: "bg-transparent text-vermilion border border-vermilion/60 hover:bg-vermilion/10",
};
export const Button = forwardRef<
  HTMLButtonElement,
  ButtonHTMLAttributes<HTMLButtonElement> & {
    variant?: Variant;
    size?: "sm" | "md";
    loading?: boolean;
    icon?: ReactNode;
  }
>(function Button({ variant = "secondary", size = "md", loading, icon, className, children, disabled, ...rest }, ref) {
  return (
    <button
      ref={ref}
      disabled={disabled || loading}
      className={cx(
        "inline-flex select-none items-center justify-center gap-1.5 whitespace-nowrap rounded-xs font-medium transition-[filter,background-color,border-color,color] duration-150 ease-instrument disabled:cursor-not-allowed disabled:opacity-45",
        size === "sm" ? "h-7 px-2.5 text-sm" : "h-8 px-3 text-base",
        variants[variant],
        className,
      )}
      {...rest}
    >
      {loading ? <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden /> : icon}
      {children}
    </button>
  );
});

export const IconButton = forwardRef<
  HTMLButtonElement,
  ButtonHTMLAttributes<HTMLButtonElement> & { label: string; active?: boolean }
>(function IconButton({ label, active, className, children, ...rest }, ref) {
  return (
    <Tip content={label}>
      <button
        ref={ref}
        aria-label={label}
        aria-pressed={active}
        className={cx(
          "inline-flex h-7 w-7 items-center justify-center rounded-xs border transition-colors duration-150 ease-instrument [&_svg]:h-[15px] [&_svg]:w-[15px] [&_svg]:stroke-[1.6]",
          active
            ? "border-amber/60 bg-amber/10 text-amber"
            : "border-transparent text-steel hover:border-hairline hover:bg-raised hover:text-bone",
          className,
        )}
        {...rest}
      >
        {children}
      </button>
    </Tip>
  );
});

/* ------------------------------------------------------------------ Tooltip */
export function Tip({
  content,
  children,
  side = "top",
}: {
  content: ReactNode;
  children: ReactNode;
  side?: "top" | "bottom" | "left" | "right";
}) {
  return (
    <RTooltip.Root delayDuration={250}>
      <RTooltip.Trigger asChild>{children}</RTooltip.Trigger>
      <RTooltip.Portal>
        <RTooltip.Content
          side={side}
          sideOffset={6}
          className="z-[80] max-w-xs rounded-xs border border-hairline bg-raised px-2 py-1 font-mono text-xs text-bone shadow-raised"
        >
          {content}
        </RTooltip.Content>
      </RTooltip.Portal>
    </RTooltip.Root>
  );
}

/* ------------------------------------------------------------------ Badges */
export function Badge({
  children,
  tone = "neutral",
  className,
  title,
}: {
  children: ReactNode;
  tone?: "neutral" | "amber" | "cyan" | "vermilion" | "ochre" | "moss" | "slate";
  className?: string;
  title?: string;
}) {
  const tones = {
    neutral: "border-hairline text-steel",
    amber: "border-amber/50 text-amber",
    cyan: "border-cyan/50 text-cyan",
    vermilion: "border-vermilion/60 text-vermilion",
    ochre: "border-ochre/50 text-ochre",
    moss: "border-moss/50 text-moss",
    slate: "border-slate/50 text-slate",
  };
  return (
    <span
      title={title}
      className={cx(
        "inline-flex h-[18px] items-center gap-1 rounded-xs border px-1.5 font-mono text-2xs uppercase tracking-label",
        tones[tone],
        className,
      )}
    >
      {children}
    </span>
  );
}

export function ProvenanceBadge({ value }: { value: string | null | undefined }) {
  const v = value ?? "unknown";
  const tone = v === "synthetic" ? "slate" : v === "real_public" ? "cyan" : v === "user_uploaded" ? "amber" : "neutral";
  return (
    <Badge tone={tone} title={`Provenance: ${humanize(v)}`}>
      <span aria-hidden>{v === "synthetic" ? "◇" : v === "real_public" ? "◆" : "▣"}</span>
      {v === "synthetic" ? "synthetic" : humanize(v)}
    </Badge>
  );
}

export function OutcomeBadge({ value }: { value: string | null | undefined }) {
  if (!value) return <span className="font-mono text-xs text-dim">no outcome</span>;
  const s = OUTCOME_STYLE[value] ?? OUTCOME_STYLE.unknown;
  return (
    <span className={cx("inline-flex items-center gap-1.5 font-mono text-xs", s.color)}>
      <span aria-hidden className="w-3 text-center">
        {s.glyph}
      </span>
      {OUTCOME_LABEL[value] ?? value}
    </span>
  );
}

export function SeverityBadge({ value }: { value: string }) {
  const s = SEVERITY_STYLE[value] ?? SEVERITY_STYLE.low;
  return (
    <span className={cx("inline-flex items-center gap-1 font-mono text-xs uppercase tracking-label", s.color)}>
      <span aria-hidden className="text-[9px] leading-none">
        {s.glyph}
      </span>
      {value}
    </span>
  );
}

export function Led({
  status,
  label,
  pulse,
}: {
  status: "ok" | "watch" | "alert" | "off" | "live";
  label?: string;
  pulse?: boolean;
}) {
  const c = { ok: "bg-moss", watch: "bg-ochre", alert: "bg-vermilion", off: "bg-slate/50", live: "bg-cyan" }[status];
  const shape = {
    ok: "rounded-full",
    watch: "rotate-45 rounded-[1px]",
    alert: "rounded-[1px]",
    off: "rounded-full",
    live: "rounded-full",
  }[status];
  return (
    <span className="inline-flex items-center gap-1.5">
      <span aria-hidden className={cx("inline-block h-[7px] w-[7px]", c, shape, pulse && "animate-blink")} />
      {label && <span className="font-mono text-xs text-steel">{label}</span>}
      {!label && <span className="sr-only">{status}</span>}
    </span>
  );
}

export function Kbd({ children }: { children: ReactNode }) {
  return (
    <kbd className="inline-flex h-[18px] min-w-[18px] items-center justify-center rounded-xs border border-hairline bg-graphite px-1 font-mono text-2xs text-steel">
      {children}
    </kbd>
  );
}

/* ------------------------------------------------------------------ States */
export function Skeleton({ className }: { className?: string }) {
  return (
    <div className={cx("relative overflow-hidden rounded-xs bg-raised/70", className)} aria-hidden>
      <div className="absolute inset-y-0 w-1/3 animate-scan bg-gradient-to-r from-transparent via-[rgb(var(--steel)/0.08)] to-transparent" />
    </div>
  );
}

export function EmptyState({
  title,
  body,
  action,
  icon,
}: {
  title: string;
  body?: ReactNode;
  action?: ReactNode;
  icon?: ReactNode;
}) {
  return (
    <div className="flex h-full min-h-[140px] flex-col items-center justify-center gap-2 px-6 py-8 text-center">
      {icon && <div className="text-dim [&_svg]:h-6 [&_svg]:w-6 [&_svg]:stroke-[1.4]">{icon}</div>}
      <p className="font-display text-lg font-semibold uppercase tracking-wide text-steel">{title}</p>
      {body && <div className="max-w-md text-sm text-dim">{body}</div>}
      {action && <div className="mt-2">{action}</div>}
    </div>
  );
}

export function ErrorState({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  const msg = error instanceof Error ? error.message : "Unexpected error";
  return (
    <div role="alert" className="flex h-full min-h-[120px] flex-col items-center justify-center gap-2 p-6 text-center">
      <span className="micro text-vermilion">fault</span>
      <p className="max-w-md text-sm text-steel">{msg}</p>
      {onRetry && (
        <Button size="sm" onClick={onRetry}>
          Retry
        </Button>
      )}
    </div>
  );
}

export function Scanline() {
  return (
    <div className="relative h-px w-full overflow-hidden bg-hairline" role="progressbar" aria-label="Loading">
      <div className="absolute inset-y-0 w-1/3 animate-scan bg-amber" />
    </div>
  );
}

/* ------------------------------------------------------------------ Number ticker */
export function Ticker({
  value,
  digits = 0,
  suffix = "",
  className,
}: {
  value: number | null | undefined;
  digits?: number;
  suffix?: string;
  className?: string;
}) {
  const reduce = useReducedMotion();
  const mv = useMotionValue(0);
  const [display, setDisplay] = useState(0);
  const first = useRef(true);
  useEffect(() => {
    if (value == null) return;
    if (reduce) {
      setDisplay(value);
      return;
    }
    const c = animate(mv, value, {
      duration: first.current ? 0.9 : 0.4,
      ease: [0.22, 0.61, 0.36, 1],
      onUpdate: (v) => setDisplay(v),
    });
    first.current = false;
    return () => c.stop();
  }, [value, reduce, mv]);
  if (value == null) return <span className={className}>—</span>;
  return (
    <span className={cx("tnum", className)}>
      {display.toLocaleString("en-GB", { minimumFractionDigits: digits, maximumFractionDigits: digits })}
      {suffix}
    </span>
  );
}

/* ------------------------------------------------------------------ Stat */
export function Stat({
  label,
  value,
  unit,
  hint,
  tone,
  digits = 0,
}: {
  label: string;
  value: number | null | undefined;
  unit?: string;
  hint?: ReactNode;
  tone?: "amber" | "vermilion" | "cyan" | "moss";
  digits?: number;
}) {
  const color = tone
    ? { amber: "text-amber", vermilion: "text-vermilion", cyan: "text-cyan", moss: "text-moss" }[tone]
    : "text-bone";
  return (
    <div className="flex min-w-0 flex-col gap-1">
      <span className="micro truncate">{label}</span>
      <div className="flex items-baseline gap-1">
        <Ticker
          value={value}
          digits={digits}
          className={cx("font-display text-3xl font-semibold leading-none", color)}
        />
        {unit && <span className="font-mono text-xs text-dim">{unit}</span>}
      </div>
      {hint && <span className="truncate font-mono text-2xs text-dim">{hint}</span>}
    </div>
  );
}

/* ------------------------------------------------------------------ Form controls */
export function FieldLabel({ htmlFor, children, hint }: { htmlFor?: string; children: ReactNode; hint?: ReactNode }) {
  return (
    <label htmlFor={htmlFor} className="mb-1 flex items-baseline justify-between gap-2">
      <span className="label">{children}</span>
      {hint && <span className="font-mono text-2xs text-dim">{hint}</span>}
    </label>
  );
}

export function Select({
  value,
  onChange,
  options,
  placeholder,
  label,
  className,
  id,
}: {
  value: string | undefined;
  onChange: (v: string) => void;
  options: { value: string; label: string }[];
  placeholder?: string;
  label: string;
  className?: string;
  id?: string;
}) {
  const current = options.find((o) => o.value === value);
  return (
    <RSelect.Root value={value ?? ""} onValueChange={onChange}>
      <RSelect.Trigger
        id={id}
        aria-label={`${label}${current ? `: ${current.label}` : ""}`}
        className={cx("field inline-flex items-center justify-between gap-2 text-left", className)}
      >
        <RSelect.Value placeholder={<span className="text-dim">{placeholder ?? label}</span>} />
        <RSelect.Icon>
          <ChevronDown className="h-3.5 w-3.5 text-steel" aria-hidden />
        </RSelect.Icon>
      </RSelect.Trigger>
      <RSelect.Portal>
        <RSelect.Content
          position="popper"
          sideOffset={4}
          className="z-[90] max-h-[320px] min-w-[var(--radix-select-trigger-width)] overflow-hidden rounded-xs border border-hairline bg-raised shadow-raised"
        >
          <RSelect.Viewport className="p-1">
            {options.map((o) => (
              <RSelect.Item
                key={o.value}
                value={o.value}
                className="relative flex h-7 cursor-pointer select-none items-center rounded-xs pl-6 pr-2 text-base text-steel outline-none data-[highlighted]:bg-amber/10 data-[highlighted]:text-bone"
              >
                <RSelect.ItemIndicator className="absolute left-1.5">
                  <Check className="h-3.5 w-3.5 text-amber" aria-hidden />
                </RSelect.ItemIndicator>
                <RSelect.ItemText>{o.label}</RSelect.ItemText>
              </RSelect.Item>
            ))}
          </RSelect.Viewport>
        </RSelect.Content>
      </RSelect.Portal>
    </RSelect.Root>
  );
}

export function Switch({
  checked,
  onChange,
  label,
  id,
}: {
  checked: boolean;
  onChange: (v: boolean) => void;
  label: string;
  id?: string;
}) {
  return (
    <RSwitch.Root
      id={id}
      checked={checked}
      onCheckedChange={onChange}
      aria-label={label}
      className="relative h-[18px] w-8 shrink-0 rounded-xs border border-hairline bg-graphite transition-colors duration-150 data-[state=checked]:border-amber/70 data-[state=checked]:bg-amber/20"
    >
      <RSwitch.Thumb className="block h-3 w-3 translate-x-[2px] rounded-[1px] bg-steel transition-transform duration-150 ease-snap data-[state=checked]:translate-x-[16px] data-[state=checked]:bg-amber" />
    </RSwitch.Root>
  );
}

export function Segmented<T extends string>({
  value,
  onChange,
  options,
  label,
}: {
  value: T;
  onChange: (v: T) => void;
  options: { value: T; label: ReactNode }[];
  label: string;
}) {
  return (
    <div
      role="radiogroup"
      aria-label={label}
      className="inline-flex h-7 items-center rounded-xs border border-hairline bg-graphite p-0.5"
    >
      {options.map((o) => (
        <button
          key={o.value}
          role="radio"
          aria-checked={value === o.value}
          onClick={() => onChange(o.value)}
          className={cx(
            "h-full rounded-[2px] px-2.5 font-mono text-xs uppercase tracking-label transition-colors duration-150",
            value === o.value ? "bg-raised text-amber shadow-panel" : "text-dim hover:text-bone",
          )}
        >
          {o.label}
        </button>
      ))}
    </div>
  );
}

export function Tabs({
  value,
  onChange,
  tabs,
  children,
}: {
  value: string;
  onChange: (v: string) => void;
  tabs: { value: string; label: ReactNode; count?: number }[];
  children: ReactNode;
}) {
  return (
    <RTabs.Root value={value} onValueChange={onChange} className="flex min-h-0 flex-1 flex-col">
      <RTabs.List className="flex shrink-0 items-end gap-0.5 border-b border-hairline px-1" aria-label="Sections">
        {tabs.map((t) => (
          <RTabs.Trigger
            key={t.value}
            value={t.value}
            className="relative -mb-px flex h-8 items-center gap-1.5 border-b-2 border-transparent px-3 font-mono text-xs uppercase tracking-label text-dim transition-colors hover:text-bone data-[state=active]:border-amber data-[state=active]:text-bone"
          >
            {t.label}
            {t.count != null && <span className="tnum text-2xs text-dim">{t.count}</span>}
          </RTabs.Trigger>
        ))}
      </RTabs.List>
      {children}
    </RTabs.Root>
  );
}
export const TabPanel = ({
  value,
  children,
  className,
}: {
  value: string;
  children: ReactNode;
  className?: string;
}) => (
  <RTabs.Content value={value} className={cx("min-h-0 flex-1 outline-none", className)}>
    {children}
  </RTabs.Content>
);

/* ------------------------------------------------------------------ SVG instrument gauge */
export function Gauge({
  value,
  max = 100,
  label,
  unit,
  zones = [0.45, 0.75],
  size = 120,
}: {
  value: number;
  max?: number;
  label: string;
  unit?: string;
  zones?: [number, number];
  size?: number;
}) {
  const r = size / 2 - 10;
  const cx0 = size / 2;
  const cy0 = size / 2 + 6;
  const a0 = Math.PI * 0.8;
  const a1 = Math.PI * 2.2;
  const pt = (f: number, rr = r) => {
    const a = a0 + (a1 - a0) * f;
    return [cx0 + rr * Math.cos(a), cy0 + rr * Math.sin(a)];
  };
  const arc = (f0: number, f1: number) => {
    const [x0, y0] = pt(f0);
    const [x1, y1] = pt(f1);
    return `M ${x0} ${y0} A ${r} ${r} 0 ${f1 - f0 > 0.5 ? 1 : 0} 1 ${x1} ${y1}`;
  };
  const f = Math.max(0, Math.min(1, value / max));
  const [nx, ny] = pt(f, r - 6);
  const color = f >= zones[1] ? "rgb(var(--vermilion))" : f >= zones[0] ? "rgb(var(--ochre))" : "rgb(var(--moss))";
  return (
    <svg
      viewBox={`0 0 ${size} ${size * 0.86}`}
      width={size}
      role="img"
      aria-label={`${label}: ${value.toFixed(0)}${unit ?? ""} of ${max}`}
    >
      <path d={arc(0, 1)} stroke="rgb(var(--hairline))" strokeWidth={6} fill="none" />
      <path d={arc(zones[0], zones[1])} stroke="rgb(var(--ochre) / 0.25)" strokeWidth={6} fill="none" />
      <path d={arc(zones[1], 1)} stroke="rgb(var(--vermilion) / 0.25)" strokeWidth={6} fill="none" />
      <path d={arc(0, Math.max(f, 0.001))} stroke={color} strokeWidth={2} fill="none" />
      {Array.from({ length: 11 }, (_, i) => {
        const [x0, y0] = pt(i / 10, r + 4);
        const [x1, y1] = pt(i / 10, r + (i % 5 === 0 ? 9 : 6));
        return <line key={i} x1={x0} y1={y0} x2={x1} y2={y1} stroke="rgb(var(--steel) / 0.6)" strokeWidth={1} />;
      })}
      <line x1={cx0} y1={cy0} x2={nx} y2={ny} stroke="rgb(var(--bone))" strokeWidth={1.5} />
      <circle cx={cx0} cy={cy0} r={2.5} fill="rgb(var(--amber))" />
      <text x={cx0} y={cy0 + 20} textAnchor="middle" className="fill-bone font-display" fontSize={20} fontWeight={600}>
        {value.toFixed(0)}
        {unit}
      </text>
    </svg>
  );
}

/* ------------------------------------------------------------------ Micro ruler (decorative scale with real ticks) */
export function Ruler({ ticks = 24 }: { ticks?: number }) {
  return (
    <div aria-hidden className="flex h-2 items-end gap-0 overflow-hidden">
      {Array.from({ length: ticks }, (_, i) => (
        <span
          key={i}
          className="flex-1 border-l border-steel/30"
          style={{ height: i % 6 === 0 ? 8 : i % 3 === 0 ? 5 : 3 }}
        />
      ))}
    </div>
  );
}
