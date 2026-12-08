import * as RSlider from "@radix-ui/react-slider";
import { Pause, Play } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { cx } from "@/lib/format";
import { IconButton } from "./primitives";

/** Time scrubber with play/pause, event ticks (e.g. anomaly flags) and labelled ends. */
export function Scrubber({
  value,
  onChange,
  max,
  label,
  format,
  marks = [],
  fps = 6,
  range,
  onRangeChange,
}: {
  value: number;
  onChange: (v: number) => void;
  max: number;
  label: string;
  format: (v: number) => string;
  marks?: { at: number; tone: "vermilion" | "amber" | "cyan" }[];
  fps?: number;
  range?: [number, number];
  onRangeChange?: (r: [number, number]) => void;
}) {
  const [playing, setPlaying] = useState(false);
  const ref = useRef(value);
  ref.current = value;
  useEffect(() => {
    if (!playing) return;
    const h = window.setInterval(() => {
      const next = ref.current + 1;
      if (next > max) {
        setPlaying(false);
        return;
      }
      onChange(next);
    }, 1000 / fps);
    return () => window.clearInterval(h);
  }, [playing, max, fps, onChange]);
  const isRange = !!range && !!onRangeChange;
  return (
    <div className="flex items-center gap-2">
      {!isRange && (
        <IconButton
          label={playing ? "Pause playback" : "Play through time"}
          onClick={() => {
            if (!playing && value >= max) onChange(0);
            setPlaying(!playing);
          }}
          active={playing}
        >
          {playing ? <Pause /> : <Play />}
        </IconButton>
      )}
      <div className="relative min-w-0 flex-1">
        <div className="pointer-events-none absolute inset-x-0 top-0 h-full">
          {marks.map((m, i) => (
            <span
              key={i}
              aria-hidden
              className={cx(
                "absolute top-[3px] h-[6px] w-[2px]",
                m.tone === "vermilion" ? "bg-vermilion" : m.tone === "amber" ? "bg-amber" : "bg-cyan",
              )}
              style={{ left: `${(m.at / Math.max(max, 1)) * 100}%` }}
            />
          ))}
        </div>
        <RSlider.Root
          className="relative flex h-6 touch-none select-none items-center"
          min={0}
          max={max}
          step={1}
          value={isRange ? range : [value]}
          onValueChange={(v) => (isRange ? onRangeChange!([v[0], v[1]] as [number, number]) : onChange(v[0]))}
          aria-label={label}
          minStepsBetweenThumbs={1}
        >
          <RSlider.Track className="relative h-[3px] grow bg-hairline">
            <RSlider.Range className="absolute h-full bg-amber/70" />
          </RSlider.Track>
          {(isRange ? [0, 1] : [0]).map((i) => (
            <RSlider.Thumb
              key={i}
              aria-label={isRange ? (i === 0 ? `${label} start` : `${label} end`) : label}
              className="block h-3.5 w-2 rounded-[1px] border border-amber bg-obsidian shadow-[0_0_0_3px_rgb(var(--amber)/0.15)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-amber"
            />
          ))}
        </RSlider.Root>
      </div>
      <span className="w-[150px] shrink-0 text-right font-mono text-2xs text-steel tnum">
        {isRange ? `${format(range![0])} → ${format(range![1])}` : format(value)}
      </span>
    </div>
  );
}
