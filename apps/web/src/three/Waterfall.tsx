import { CameraControls, Html } from "@react-three/drei";
import type { ThreeEvent } from "@react-three/fiber";
import { useEffect, useMemo, useRef } from "react";
import * as THREE from "three";
import type { Waterfall } from "@/api/types";
import { cssColor, fmtDate } from "@/lib/format";
import { heatColor, type SceneProps } from "./CanvasHost";

const W = 12; // frequency extent
const D = 14; // time extent
const H = 2.6; // amplitude extent

export const MARKERS: { key: string; label: string; cssVar: string; mult: number[] }[] = [
  { key: "shaft_hz", label: "1×", cssVar: "--steel", mult: [1, 2, 3] },
  { key: "bpfo", label: "BPFO", cssVar: "--amber", mult: [1, 2, 3] },
  { key: "bpfi", label: "BPFI", cssVar: "--vermilion", mult: [1, 2] },
  { key: "bsf", label: "2×BSF", cssVar: "--cyan", mult: [2, 4] },
  { key: "ftf", label: "FTF", cssVar: "--moss", mult: [1] },
];

export function WaterfallScene({
  data,
  range,
  selected,
  flags,
  onSelect,
  perf,
  reduced,
}: SceneProps & {
  data: Waterfall;
  range: [number, number];
  selected: number;
  flags: boolean[];
  onSelect: (i: number) => void;
}) {
  const nT = data.times.length;
  const nF = data.freqs.length;
  const fMax = data.freqs[nF - 1] + (data.freqs[1] - data.freqs[0]) / 2;
  const [lo, hi] = useMemo(() => {
    // floor at the 45th percentile so broadband noise sits flat and discrete peaks stand out
    const all = data.log10_amplitude.flat().sort((a, b) => a - b);
    return [all[Math.floor(all.length * 0.45)], all[all.length - 1]];
  }, [data]);
  const norm = (v: number) => Math.max(0, (v - lo) / Math.max(hi - lo, 1e-6));

  const surface = useMemo(() => {
    const g = new THREE.BufferGeometry();
    const pos = new Float32Array(nT * nF * 3);
    const col = new Float32Array(nT * nF * 3);
    const c = new THREE.Color();
    for (let t = 0; t < nT; t++) {
      const inRange = t >= range[0] && t <= range[1];
      for (let f = 0; f < nF; f++) {
        const i = t * nF + f;
        const a = norm(data.log10_amplitude[t][f]);
        pos[i * 3] = (f / (nF - 1) - 0.5) * W;
        pos[i * 3 + 1] = a * H;
        pos[i * 3 + 2] = (t / (nT - 1) - 0.5) * D;
        heatColor(a * 1.08, c);
        const k = inRange ? 1 : 0.22;
        col[i * 3] = c.r * k;
        col[i * 3 + 1] = c.g * k;
        col[i * 3 + 2] = c.b * k;
      }
    }
    const idx: number[] = [];
    for (let t = 0; t < nT - 1; t++)
      for (let f = 0; f < nF - 1; f++) {
        const a = t * nF + f;
        idx.push(a, a + nF, a + 1, a + 1, a + nF, a + nF + 1);
      }
    g.setIndex(idx);
    g.setAttribute("position", new THREE.BufferAttribute(pos, 3));
    g.setAttribute("color", new THREE.BufferAttribute(col, 3));
    g.computeVertexNormals();
    return g;
  }, [data, range, nT, nF]); // eslint-disable-line react-hooks/exhaustive-deps

  // classic waterfall trace lines (every 2nd capture)
  const traces = useMemo(() => {
    const step = perf ? 4 : 2;
    const pts: number[] = [];
    for (let t = 0; t < nT; t += step)
      for (let f = 0; f < nF - 1; f++) {
        const z = (t / (nT - 1) - 0.5) * D;
        pts.push((f / (nF - 1) - 0.5) * W, norm(data.log10_amplitude[t][f]) * H + 0.004, z);
        pts.push(((f + 1) / (nF - 1) - 0.5) * W, norm(data.log10_amplitude[t][f + 1]) * H + 0.004, z);
      }
    const g = new THREE.BufferGeometry();
    g.setAttribute("position", new THREE.Float32BufferAttribute(pts, 3));
    return g;
  }, [data, perf, nT, nF]); // eslint-disable-line react-hooks/exhaustive-deps

  const selLine = useMemo(() => {
    const pts: number[] = [];
    const t = Math.min(selected, nT - 1);
    for (let f = 0; f < nF; f++)
      pts.push((f / (nF - 1) - 0.5) * W, norm(data.log10_amplitude[t][f]) * H + 0.03, (t / (nT - 1) - 0.5) * D);
    const g = new THREE.BufferGeometry();
    g.setAttribute("position", new THREE.Float32BufferAttribute(pts, 3));
    return g;
  }, [data, selected, nT, nF]); // eslint-disable-line react-hooks/exhaustive-deps
  const selObj = useMemo(
    () => new THREE.Line(selLine, new THREE.LineBasicMaterial({ color: cssColor("--amber") })),
    [selLine],
  );
  useEffect(() => () => [surface, traces, selLine].forEach((g) => g.dispose()), [surface, traces, selLine]);

  const markers = useMemo(() => {
    const out: { x: number; label: string; color: string }[] = [];
    for (const m of MARKERS) {
      const base = data.fault_frequencies[m.key];
      if (!base) continue;
      for (const k of m.mult) {
        const f = m.key === "bsf" ? base * k : base * k;
        if (f >= fMax) continue;
        out.push({
          x: (f / fMax - 0.5) * W,
          label: `${k > 1 && m.key !== "bsf" ? k : ""}${m.label} ${f.toFixed(0)} Hz`,
          color: cssColor(m.cssVar),
        });
      }
    }
    return out;
  }, [data, fMax]);

  const controls = useRef<CameraControls>(null);
  const pick = (e: ThreeEvent<MouseEvent>) => {
    e.stopPropagation();
    const z = e.point.z;
    const t = Math.round(((z + D / 2) / D) * (nT - 1));
    onSelect(Math.max(0, Math.min(nT - 1, t)));
  };
  const ticksF = [0, 0.25, 0.5, 0.75, 1].map((k) => ({ x: (k - 0.5) * W, label: `${Math.round(k * fMax)} Hz` }));
  const ticksT = [0, Math.floor((nT - 1) / 2), nT - 1].map((t) => ({
    z: (t / (nT - 1) - 0.5) * D,
    label: fmtDate(data.times[t]),
  }));

  return (
    <>
      <ambientLight intensity={0.6} />
      <directionalLight position={[6, 10, 8]} intensity={1.1} />
      <mesh geometry={surface} onClick={pick}>
        <meshStandardMaterial
          vertexColors
          side={THREE.DoubleSide}
          roughness={0.6}
          metalness={0.1}
          transparent
          opacity={0.92}
        />
      </mesh>
      <lineSegments geometry={traces}>
        <lineBasicMaterial color={cssColor("--bone")} transparent opacity={0.14} />
      </lineSegments>
      <primitive object={selObj} />
      {markers.map((m) => (
        <group key={m.label} position={[m.x, 0, 0]}>
          <mesh position={[0, 0.01, 0]}>
            <boxGeometry args={[0.025, 0.02, D]} />
            <meshBasicMaterial color={m.color} transparent opacity={0.85} />
          </mesh>
          <Html position={[0, 0.1, D / 2 + 0.5]} center style={{ pointerEvents: "none" }}>
            <span className="whitespace-nowrap font-mono text-2xs" style={{ color: m.color }}>
              {m.label}
            </span>
          </Html>
        </group>
      ))}
      {flags.map((f, t) =>
        f ? (
          <mesh key={t} position={[-W / 2 - 0.35, 0.08, (t / (nT - 1) - 0.5) * D]}>
            <boxGeometry args={[0.18, 0.16, Math.max(D / nT, 0.06)]} />
            <meshBasicMaterial color={cssColor("--vermilion")} />
          </mesh>
        ) : null,
      )}
      {ticksF.map((t) => (
        <Html key={t.label} position={[t.x, -0.05, D / 2 + 1.3]} center style={{ pointerEvents: "none" }}>
          <span className="font-mono text-2xs text-dim">{t.label}</span>
        </Html>
      ))}
      {ticksT.map((t) => (
        <Html key={t.label} position={[W / 2 + 1.2, 0, t.z]} center style={{ pointerEvents: "none" }}>
          <span className="whitespace-nowrap font-mono text-2xs text-dim">{t.label}</span>
        </Html>
      ))}
      <gridHelper args={[16, 16, "#2a3038", "#191d22"]} position={[0, -0.02, 0]} />
      <CameraControls ref={controls} makeDefault minDistance={6} maxDistance={40} smoothTime={reduced ? 0 : 0.35} />
    </>
  );
}
