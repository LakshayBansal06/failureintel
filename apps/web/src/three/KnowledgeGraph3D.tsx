import { CameraControls, Html } from "@react-three/drei";
import { useFrame, type ThreeEvent } from "@react-three/fiber";
import { Bloom, EffectComposer } from "@react-three/postprocessing";
import { useEffect, useMemo, useRef, useState } from "react";
import * as THREE from "three";
import type { GraphEdge, GraphNode } from "@/api/types";
import { cssColor } from "@/lib/format";
import type { SceneProps } from "./CanvasHost";

export const NODE_STYLE: Record<string, { cssVar: string; shape: string; size: number; label: string }> = {
  Asset: { cssVar: "--bone", shape: "box", size: 1.1, label: "Asset" },
  Component: { cssVar: "--slate", shape: "hex", size: 0.55, label: "Component" },
  Incident: { cssVar: "--amber", shape: "octa", size: 0.8, label: "Incident" },
  Intervention: { cssVar: "--cyan", shape: "cone", size: 0.6, label: "Intervention" },
  Outcome: { cssVar: "--moss", shape: "sphere", size: 0.55, label: "Outcome" },
  Document: { cssVar: "--steel", shape: "plate", size: 0.6, label: "Document" },
  FailureMode: { cssVar: "--vermilion", shape: "ico", size: 1.2, label: "Failure mode" },
  Symptom: { cssVar: "--ochre", shape: "tetra", size: 0.7, label: "Symptom" },
  CauseHypothesis: { cssVar: "--steel", shape: "dodeca", size: 0.38, label: "Cause hypothesis" },
  SensorEvent: { cssVar: "--cyan", shape: "torus", size: 0.6, label: "Sensor event" },
  TechnicianRole: { cssVar: "--dim", shape: "box", size: 0.6, label: "Technician role" },
  Location: { cssVar: "--dim", shape: "plate", size: 1.4, label: "Location" },
};
const OUTCOME_VAR: Record<string, string> = {
  verified_successful: "--moss",
  temporary_improvement: "--ochre",
  no_improvement: "--slate",
  recurrence: "--vermilion",
  worsened: "--vermilion",
  unknown: "--dim",
};

function geometryFor(shape: string): THREE.BufferGeometry {
  switch (shape) {
    case "box":
      return new THREE.BoxGeometry(1, 1, 1);
    case "hex":
      return new THREE.CylinderGeometry(0.6, 0.6, 0.6, 6);
    case "octa":
      return new THREE.OctahedronGeometry(0.75);
    case "cone":
      return new THREE.ConeGeometry(0.55, 1, 4);
    case "sphere":
      return new THREE.SphereGeometry(0.6, 12, 8);
    case "plate":
      return new THREE.BoxGeometry(1, 1.3, 0.12);
    case "ico":
      return new THREE.IcosahedronGeometry(0.7, 0);
    case "tetra":
      return new THREE.TetrahedronGeometry(0.7);
    case "dodeca":
      return new THREE.DodecahedronGeometry(0.6);
    case "torus":
      return new THREE.TorusGeometry(0.5, 0.16, 6, 16);
    default:
      return new THREE.SphereGeometry(0.5, 8, 6);
  }
}

export interface GraphSceneProps extends SceneProps {
  nodes: GraphNode[];
  edges: GraphEdge[];
  positions: Float32Array | null;
  visible: Uint8Array; // per-node visibility after filters + time cutoff
  selected: string[];
  pathIds: Set<string>;
  focusId: string | null;
  onPick: (id: string, multi: boolean) => void;
  timeAxis: { x: number; label: string }[];
}

export function KnowledgeGraphScene({
  nodes,
  edges,
  positions,
  visible,
  selected,
  pathIds,
  focusId,
  onPick,
  timeAxis,
  perf,
  reduced,
}: GraphSceneProps) {
  const groups = useMemo(() => {
    const m = new Map<string, number[]>();
    nodes.forEach((n, i) => {
      const t = NODE_STYLE[n.type] ? n.type : "Location";
      if (!m.has(t)) m.set(t, []);
      m.get(t)!.push(i);
    });
    return [...m.entries()];
  }, [nodes]);
  const index = useMemo(() => new Map(nodes.map((n, i) => [n.id, i])), [nodes]);
  const controls = useRef<CameraControls>(null);
  const [hover, setHover] = useState<number | null>(null);

  // fly to focus
  useEffect(() => {
    if (!focusId || !positions || !controls.current) return;
    const i = index.get(focusId);
    if (i == null) return;
    const [x, y, z] = [positions[i * 3], positions[i * 3 + 1], positions[i * 3 + 2]];
    controls.current.setLookAt(x + 10, y + 6, z + 14, x, y, z, !reduced);
  }, [focusId, positions, index, reduced]);

  const selectedSet = useMemo(() => new Set(selected), [selected]);
  const labelIdx = useMemo(() => {
    const s = new Set<number>();
    selected.forEach((id) => index.has(id) && s.add(index.get(id)!));
    pathIds.forEach((id) => index.has(id) && s.add(index.get(id)!));
    if (hover != null) s.add(hover);
    return [...s].slice(0, 14);
  }, [selected, pathIds, hover, index]);

  return (
    <>
      <ambientLight intensity={0.55} />
      <directionalLight position={[30, 40, 25]} intensity={1.1} />
      <directionalLight position={[-30, -10, -20]} intensity={0.35} color="#9ec9ff" />
      {positions &&
        groups.map(([type, idx]) => (
          <NodeGroup
            key={type}
            type={type}
            idx={idx}
            nodes={nodes}
            positions={positions}
            visible={visible}
            selected={selectedSet}
            pathIds={pathIds}
            hover={hover}
            onHover={setHover}
            onPick={onPick}
          />
        ))}
      {positions && (
        <Edges
          nodes={nodes}
          edges={edges}
          index={index}
          positions={positions}
          visible={visible}
          pathIds={pathIds}
          perf={perf}
          reduced={reduced}
        />
      )}
      {positions &&
        labelIdx.map((i) => (
          <Html
            key={nodes[i].id}
            position={[positions[i * 3], positions[i * 3 + 1] + 1.4, positions[i * 3 + 2]]}
            center
            style={{ pointerEvents: "none" }}
            zIndexRange={[30, 0]}
          >
            <div className="whitespace-nowrap rounded-xs border border-hairline bg-raised/90 px-1.5 py-0.5 font-mono text-2xs text-bone">
              <span className="text-dim">{NODE_STYLE[nodes[i].type]?.label ?? nodes[i].type} · </span>
              {String(nodes[i].label).slice(0, 48)}
            </div>
          </Html>
        ))}
      {timeAxis.map((t) => (
        <group key={t.label} position={[t.x, -40, 0]}>
          <mesh>
            <boxGeometry args={[0.06, 2.2, 0.06]} />
            <meshBasicMaterial color={cssColor("--steel")} transparent opacity={0.6} />
          </mesh>
          <Html center position={[0, -2.2, 0]} style={{ pointerEvents: "none" }}>
            <span className="font-mono text-2xs text-dim">{t.label}</span>
          </Html>
        </group>
      ))}
      <mesh position={[0, -40, 0]}>
        <boxGeometry
          args={[timeAxis.length ? Math.abs(timeAxis[timeAxis.length - 1].x - timeAxis[0].x) + 12 : 100, 0.04, 0.04]}
        />
        <meshBasicMaterial color={cssColor("--hairline")} />
      </mesh>
      <CameraControls ref={controls} makeDefault minDistance={8} maxDistance={260} smoothTime={0.5} />
      {!perf && (
        <EffectComposer multisampling={0}>
          <Bloom luminanceThreshold={0.7} intensity={0.5} mipmapBlur />
        </EffectComposer>
      )}
    </>
  );
}

function NodeGroup({
  type,
  idx,
  nodes,
  positions,
  visible,
  selected,
  pathIds,
  hover,
  onHover,
  onPick,
}: {
  type: string;
  idx: number[];
  nodes: GraphNode[];
  positions: Float32Array;
  visible: Uint8Array;
  selected: Set<string>;
  pathIds: Set<string>;
  hover: number | null;
  onHover: (i: number | null) => void;
  onPick: (id: string, multi: boolean) => void;
}) {
  const style = NODE_STYLE[type] ?? NODE_STYLE.Location;
  const geo = useMemo(() => geometryFor(style.shape), [style.shape]);
  const mat = useMemo(
    () => new THREE.MeshStandardMaterial({ metalness: 0.35, roughness: 0.45, emissiveIntensity: 0.25 }),
    [],
  );
  useEffect(
    () => () => {
      geo.dispose();
      mat.dispose();
    },
    [geo, mat],
  );
  const ref = useRef<THREE.InstancedMesh>(null);
  useEffect(() => {
    const m = ref.current;
    if (!m) return;
    const o = new THREE.Object3D();
    const c = new THREE.Color();
    const base = new THREE.Color(cssColor(style.cssVar));
    const amber = new THREE.Color(cssColor("--amber"));
    idx.forEach((ni, k) => {
      const n = nodes[ni];
      const vis = visible[ni] === 1;
      const sev = n.severity === "critical" ? 1.5 : n.severity === "high" ? 1.25 : 1;
      const s = vis
        ? 2.4 * style.size * sev * (selected.has(n.id) || pathIds.has(n.id) ? 1.7 : hover === ni ? 1.35 : 1)
        : 0.0001;
      o.position.set(positions[ni * 3], positions[ni * 3 + 1], positions[ni * 3 + 2]);
      o.scale.setScalar(s);
      o.rotation.set(0.4, ni * 0.7, 0);
      o.updateMatrix();
      m.setMatrixAt(k, o.matrix);
      if (type === "Outcome") c.set(cssColor(OUTCOME_VAR[String(n.outcome_label)] ?? "--dim"));
      else c.copy(base);
      if (selected.has(n.id) || pathIds.has(n.id)) c.lerp(amber, 0.65);
      m.setColorAt(k, c);
    });
    m.instanceMatrix.needsUpdate = true;
    if (m.instanceColor) m.instanceColor.needsUpdate = true;
    m.computeBoundingSphere();
  }, [idx, nodes, positions, visible, selected, pathIds, hover, style, type]);

  const toNode = (e: ThreeEvent<PointerEvent | MouseEvent>) => (e.instanceId != null ? idx[e.instanceId] : null);
  return (
    <instancedMesh
      ref={ref}
      args={[geo, mat, idx.length]}
      frustumCulled={false}
      onPointerMove={(e) => {
        e.stopPropagation();
        const ni = toNode(e);
        if (ni != null && visible[ni]) {
          onHover(ni);
          document.body.style.cursor = "pointer";
        }
      }}
      onPointerOut={() => {
        onHover(null);
        document.body.style.cursor = "";
      }}
      onClick={(e) => {
        e.stopPropagation();
        const ni = toNode(e);
        if (ni != null && visible[ni]) onPick(nodes[ni].id, e.shiftKey);
      }}
    />
  );
}

function Edges({
  nodes,
  edges,
  index,
  positions,
  visible,
  pathIds,
  perf,
  reduced,
}: {
  nodes: GraphNode[];
  edges: GraphEdge[];
  index: Map<string, number>;
  positions: Float32Array;
  visible: Uint8Array;
  pathIds: Set<string>;
  perf: boolean;
  reduced: boolean;
}) {
  const live = useMemo(() => {
    const out: [number, number, boolean][] = [];
    for (const e of edges) {
      const a = index.get(e.source);
      const b = index.get(e.target);
      if (a == null || b == null || !visible[a] || !visible[b]) continue;
      out.push([a, b, pathIds.has(nodes[a].id) && pathIds.has(nodes[b].id)]);
    }
    return out;
  }, [edges, index, visible, pathIds, nodes]);
  const lineGeo = useMemo(() => {
    const g = new THREE.BufferGeometry();
    const pos = new Float32Array(live.length * 6);
    const col = new Float32Array(live.length * 6);
    const dimC = new THREE.Color(cssColor("--steel"));
    const hiC = new THREE.Color(cssColor("--amber"));
    live.forEach(([a, b, hi], i) => {
      pos.set(
        [
          positions[a * 3],
          positions[a * 3 + 1],
          positions[a * 3 + 2],
          positions[b * 3],
          positions[b * 3 + 1],
          positions[b * 3 + 2],
        ],
        i * 6,
      );
      const c = hi ? hiC : dimC;
      const k = hi ? 1 : 0.13;
      col.set([c.r * k, c.g * k, c.b * k, c.r * k, c.g * k, c.b * k], i * 6);
    });
    g.setAttribute("position", new THREE.BufferAttribute(pos, 3));
    g.setAttribute("color", new THREE.BufferAttribute(col, 3));
    return g;
  }, [live, positions]);
  useEffect(() => () => lineGeo.dispose(), [lineGeo]);

  // directional flow particles (source → target)
  const nP = perf ? 0 : Math.min(1800, live.length);
  const pGeo = useMemo(() => {
    const g = new THREE.BufferGeometry();
    g.setAttribute("position", new THREE.BufferAttribute(new Float32Array(nP * 3), 3));
    return g;
  }, [nP]);
  useEffect(() => () => pGeo.dispose(), [pGeo]);
  const phase = useMemo(() => Float32Array.from({ length: nP }, () => Math.random()), [nP]);
  const pick = useMemo(
    () => Uint32Array.from({ length: nP }, (_, i) => Math.floor((i / Math.max(nP, 1)) * live.length)),
    [nP, live.length],
  );
  useFrame((_, dt) => {
    if (!nP || reduced) return;
    const arr = pGeo.getAttribute("position") as THREE.BufferAttribute;
    const p = arr.array as Float32Array;
    for (let i = 0; i < nP; i++) {
      phase[i] = (phase[i] + dt * 0.35) % 1;
      const [a, b] = live[pick[i]] ?? [0, 0];
      const t = phase[i];
      p[i * 3] = positions[a * 3] + (positions[b * 3] - positions[a * 3]) * t;
      p[i * 3 + 1] = positions[a * 3 + 1] + (positions[b * 3 + 1] - positions[a * 3 + 1]) * t;
      p[i * 3 + 2] = positions[a * 3 + 2] + (positions[b * 3 + 2] - positions[a * 3 + 2]) * t;
    }
    arr.needsUpdate = true;
  });
  return (
    <>
      <lineSegments geometry={lineGeo}>
        <lineBasicMaterial vertexColors transparent opacity={0.85} />
      </lineSegments>
      {nP > 0 && (
        <points geometry={pGeo}>
          <pointsMaterial
            size={0.55}
            color={cssColor("--cyan")}
            transparent
            opacity={0.8}
            sizeAttenuation
            depthWrite={false}
          />
        </points>
      )}
    </>
  );
}
