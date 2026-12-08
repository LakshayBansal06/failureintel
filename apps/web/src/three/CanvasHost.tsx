import { AdaptiveDpr, Environment, Lightformer, PerformanceMonitor } from "@react-three/drei";
import { Canvas, useFrame, useThree } from "@react-three/fiber";
import { Suspense, useEffect, useRef, useState, type ReactNode } from "react";
import * as THREE from "three";
import { Button } from "@/components/ui/primitives";
import { useUi, prefersReducedMotion } from "@/store/ui";

let webglCache: boolean | null = null;
export function webglSupported(): boolean {
  if (webglCache != null) return webglCache;
  try {
    const c = document.createElement("canvas");
    webglCache = !!(window.WebGL2RenderingContext && c.getContext("webgl2"));
  } catch {
    webglCache = false;
  }
  return webglCache;
}

declare global {
  interface Window {
    __FI_FPS__?: Record<string, number[]>;
  }
}

/** Samples frames-per-second once a second into window.__FI_FPS__[scene] (read by the Playwright perf probe). */
function FpsProbe({ scene }: { scene: string }) {
  const frames = useRef(0);
  const last = useRef(performance.now());
  useFrame(() => {
    frames.current++;
    const now = performance.now();
    if (now - last.current >= 1000) {
      const fps = (frames.current * 1000) / (now - last.current);
      window.__FI_FPS__ = window.__FI_FPS__ ?? {};
      const arr = (window.__FI_FPS__[scene] = window.__FI_FPS__[scene] ?? []);
      arr.push(Math.round(fps * 10) / 10);
      if (arr.length > 120) arr.shift();
      frames.current = 0;
      last.current = now;
    }
  });
  return null;
}

/** Locally generated studio environment (no HDRI download). */
export function StudioEnvironment({ intensity = 1 }: { intensity?: number }) {
  return (
    <Environment resolution={128} frames={1}>
      <color attach="background" args={["#14181d"]} />
      <Lightformer form="rect" intensity={3.2 * intensity} color="#f4efe6" position={[0, 5, -3]} scale={[10, 2, 1]} />
      <Lightformer
        form="rect"
        intensity={1.4 * intensity}
        color="#e9eef3"
        position={[0, 6, 4]}
        rotation-x={Math.PI / 2}
        scale={[12, 8, 1]}
      />
      <Lightformer
        form="rect"
        intensity={1.1 * intensity}
        color="#cfe8ff"
        position={[-6, 1, 2]}
        rotation-y={Math.PI / 2}
        scale={[6, 3, 1]}
      />
      <Lightformer
        form="rect"
        intensity={0.8 * intensity}
        color="#ffffff"
        position={[6, -1, 1]}
        rotation-y={-Math.PI / 2}
        scale={[5, 2, 1]}
      />
      <Lightformer form="ring" intensity={0.6 * intensity} color="#F2A23A" position={[0, -3, 4]} scale={2.5} />
    </Environment>
  );
}

function ContextGuard({ onLost }: { onLost: () => void }) {
  const gl = useThree((s) => s.gl);
  useEffect(() => {
    const el = gl.domElement;
    const lost = (e: Event) => {
      e.preventDefault();
      onLost();
    };
    el.addEventListener("webglcontextlost", lost);
    return () => el.removeEventListener("webglcontextlost", lost);
  }, [gl, onLost]);
  return null;
}

export interface SceneProps {
  perf: boolean;
  reduced: boolean;
}

/**
 * One lazily-mounted canvas per route. Handles WebGL support, context loss, adaptive DPR,
 * Performance mode and reduced motion. `fallback` is the accessible 2D alternative.
 */
export function CanvasHost({
  scene,
  children,
  fallback,
  camera = { position: [0, 2, 7] as [number, number, number], fov: 40 },
  className,
  label,
  shadows = true,
  frameloop,
}: {
  scene: string;
  children: (p: SceneProps) => ReactNode;
  fallback: ReactNode;
  camera?: { position: [number, number, number]; fov: number };
  className?: string;
  label: string;
  shadows?: boolean;
  frameloop?: "always" | "demand";
}) {
  const perfMode = useUi((s) => s.perfMode);
  const [lost, setLost] = useState(false);
  const [key, setKey] = useState(0);
  const [dpr, setDpr] = useState(1.5);
  const [degraded, setDegraded] = useState(false);
  const reduced = prefersReducedMotion();
  const supported = webglSupported();
  const perf = perfMode || degraded;

  if (!supported) {
    return (
      <div className={className} role="region" aria-label={`${label} (2D alternative: WebGL unavailable)`}>
        {fallback}
      </div>
    );
  }
  if (lost) {
    return (
      <div className={className + " flex flex-col items-center justify-center gap-2"} role="alert">
        <p className="micro text-vermilion">graphics context lost</p>
        <Button
          size="sm"
          onClick={() => {
            setLost(false);
            setKey((k) => k + 1);
          }}
        >
          Restore 3D view
        </Button>
      </div>
    );
  }
  return (
    <div className={className} role="img" aria-label={label}>
      <Canvas
        key={key}
        dpr={perf ? 1 : [1, dpr]}
        shadows={shadows && !perf}
        frameloop={frameloop ?? (reduced ? "demand" : "always")}
        camera={camera}
        gl={{ antialias: !perf, powerPreference: "high-performance", alpha: false, preserveDrawingBuffer: true }}
        onCreated={({ gl }) => {
          gl.toneMapping = THREE.ACESFilmicToneMapping;
          gl.toneMappingExposure = 1.0;
          gl.outputColorSpace = THREE.SRGBColorSpace;
          gl.localClippingEnabled = true;
        }}
      >
        <color
          attach="background"
          args={[getComputedStyle(document.documentElement).getPropertyValue("--canvas-bg").trim() || "#0b0d10"]}
        />
        <ContextGuard onLost={() => setLost(true)} />
        <PerformanceMonitor
          onDecline={() => {
            setDpr(1);
            setDegraded(true);
          }}
          onIncline={() => setDpr(1.5)}
          flipflops={3}
          onFallback={() => setDegraded(true)}
        />
        <AdaptiveDpr pixelated={false} />
        <FpsProbe scene={scene} />
        <Suspense fallback={null}>{children({ perf, reduced })}</Suspense>
      </Canvas>
      <span className="sr-only">
        Interactive 3D view. A keyboard-accessible table with the same data is provided alongside.
      </span>
    </div>
  );
}

/** Perceptual heat ramp: teal → amber → vermilion (CVD-friendlier than rainbow; always paired with labels). */
export function heatColor(t: number, out = new THREE.Color()): THREE.Color {
  const x = Math.max(0, Math.min(1, t));
  const stops: [number, [number, number, number]][] = [
    [0, [0.09, 0.32, 0.36]],
    [0.35, [0.31, 0.82, 0.77]],
    [0.65, [0.95, 0.64, 0.23]],
    [1, [0.9, 0.33, 0.24]],
  ];
  for (let i = 0; i < stops.length - 1; i++) {
    const [a, ca] = stops[i];
    const [b, cb] = stops[i + 1];
    if (x <= b) {
      const f = (x - a) / (b - a);
      return out.setRGB(ca[0] + (cb[0] - ca[0]) * f, ca[1] + (cb[1] - ca[1]) * f, ca[2] + (cb[2] - ca[2]) * f);
    }
  }
  return out.setRGB(0.9, 0.33, 0.24);
}
