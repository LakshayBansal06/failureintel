import { CameraControls, Html } from "@react-three/drei";
import { useFrame } from "@react-three/fiber";
import { Bloom, EffectComposer } from "@react-three/postprocessing";
import { useMemo, useRef, useState } from "react";
import * as THREE from "three";
import type { EvidenceItem, Hypothesis } from "@/api/types";
import { cssColor } from "@/lib/format";
import type { SceneProps } from "./CanvasHost";

interface Sat {
  id: string;
  pos: THREE.Vector3;
  relation: "supports" | "contradicts";
  hyp: number;
  item?: EvidenceItem;
}

/** Hypotheses as large nodes; evidence satellites linked by support (cyan) / contradict (vermilion); missing info as hollow ghosts. */
export function ConstellationScene({
  hypotheses,
  evidence,
  selected,
  onPickEvidence,
  onPickHypothesis,
  perf,
  reduced,
}: SceneProps & {
  hypotheses: Hypothesis[];
  evidence: Record<string, EvidenceItem>;
  selected: string | null;
  onPickEvidence: (e: EvidenceItem) => void;
  onPickHypothesis: (h: Hypothesis) => void;
}) {
  const layout = useMemo(() => {
    const R = 5.2;
    const hyps = hypotheses.map((h, i) => {
      const a = (i / Math.max(hypotheses.length, 1)) * Math.PI * 2 - Math.PI / 2;
      return {
        h,
        pos: new THREE.Vector3(Math.cos(a) * R, Math.sin(a) * R * 0.62, Math.sin(a * 1.7) * 1.2),
        r: 0.45 + h.confidence.value * 0.9,
      };
    });
    const sats: Sat[] = [];
    const ghosts: { pos: THREE.Vector3; text: string }[] = [];
    const seenMissing = new Set<string>();
    hyps.forEach(({ h, pos }, hi) => {
      const items: [string, "supports" | "contradicts"][] = [
        ...h.supporting_evidence_ids.map((e) => [e, "supports"] as [string, "supports"]),
        ...h.contradicting_evidence_ids.map((e) => [e, "contradicts"] as [string, "contradicts"]),
      ];
      items.forEach(([id, rel], k) => {
        const a = (k / Math.max(items.length, 1)) * Math.PI * 2 + hi;
        const rr = 2.1 + (k % 2) * 0.5;
        sats.push({
          id,
          relation: rel,
          hyp: hi,
          item: evidence[id],
          pos: pos.clone().add(new THREE.Vector3(Math.cos(a) * rr, Math.sin(a) * rr * 0.8, Math.sin(a * 2) * 1.1)),
        });
      });
      h.missing_information
        .filter((m) => !seenMissing.has(m))
        .slice(0, 2)
        .forEach((m, k) => {
          seenMissing.add(m);
          const a = Math.PI * 0.3 + k * 0.9 + hi;
          ghosts.push({
            text: m,
            pos: pos.clone().add(new THREE.Vector3(Math.cos(a) * 2.9, -1.5 - k * 0.7, Math.sin(a) * 1.6)),
          });
        });
    });
    return { hyps, sats, ghosts };
  }, [hypotheses, evidence]);

  const cyan = cssColor("--cyan");
  const verm = cssColor("--vermilion");
  const amber = cssColor("--amber");
  const links = useMemo(() => {
    const g = new THREE.BufferGeometry();
    const pts: number[] = [];
    const cols: number[] = [];
    const cc = new THREE.Color(cyan);
    const cv = new THREE.Color(verm);
    layout.sats.forEach((s) => {
      const h = layout.hyps[s.hyp].pos;
      pts.push(h.x, h.y, h.z, s.pos.x, s.pos.y, s.pos.z);
      const c = s.relation === "supports" ? cc : cv;
      cols.push(c.r, c.g, c.b, c.r, c.g, c.b);
    });
    g.setAttribute("position", new THREE.Float32BufferAttribute(pts, 3));
    g.setAttribute("color", new THREE.Float32BufferAttribute(cols, 3));
    return g;
  }, [layout, cyan, verm]);
  const group = useRef<THREE.Group>(null);
  const [hover, setHover] = useState<string | null>(null);
  useFrame((_, dt) => {
    if (group.current && !reduced) group.current.rotation.y += Math.min(dt, 0.05) * 0.04;
  });

  return (
    <>
      <ambientLight intensity={0.5} />
      <pointLight position={[0, 0, 8]} intensity={40} color="#ffe2b8" />
      <group ref={group}>
        <lineSegments geometry={links}>
          <lineBasicMaterial vertexColors transparent opacity={0.75} />
        </lineSegments>
        {layout.hyps.map(({ h, pos, r }) => (
          <group key={h.hypothesis_id} position={pos}>
            <mesh
              onClick={(e) => {
                e.stopPropagation();
                onPickHypothesis(h);
              }}
              onPointerOver={() => (document.body.style.cursor = "pointer")}
              onPointerOut={() => (document.body.style.cursor = "")}
            >
              <icosahedronGeometry args={[r, perf ? 1 : 3]} />
              <meshStandardMaterial
                color={amber}
                emissive={amber}
                emissiveIntensity={0.25 + h.confidence.value * 0.6}
                metalness={0.3}
                roughness={0.35}
              />
            </mesh>
            <Html position={[0, r + 0.55, 0]} center style={{ pointerEvents: "none" }} zIndexRange={[20, 0]}>
              <div className="whitespace-nowrap text-center">
                <p className="font-display text-sm font-semibold uppercase tracking-wide text-bone">{h.label}</p>
                <p className="font-mono text-2xs text-dim">score {h.confidence.value.toFixed(2)} · uncalibrated</p>
              </div>
            </Html>
          </group>
        ))}
        {layout.sats.map((s) => (
          <mesh
            key={`${s.hyp}-${s.id}`}
            position={s.pos}
            onClick={(e) => {
              e.stopPropagation();
              if (s.item) onPickEvidence(s.item);
            }}
            onPointerOver={(e) => {
              e.stopPropagation();
              setHover(`${s.hyp}-${s.id}`);
              document.body.style.cursor = "pointer";
            }}
            onPointerOut={() => {
              setHover(null);
              document.body.style.cursor = "";
            }}
          >
            {s.item?.source_type === "sensor_window" ? (
              <torusGeometry args={[0.22, 0.07, 8, 20]} />
            ) : s.item?.source_type === "document" ? (
              <boxGeometry args={[0.3, 0.4, 0.05]} />
            ) : (
              <octahedronGeometry args={[0.26]} />
            )}
            <meshStandardMaterial
              color={s.relation === "supports" ? cyan : verm}
              emissive={s.relation === "supports" ? cyan : verm}
              emissiveIntensity={selected === s.id || hover === `${s.hyp}-${s.id}` ? 1.2 : 0.35}
            />
            {(hover === `${s.hyp}-${s.id}` || selected === s.id) && (
              <Html position={[0, 0.5, 0]} center style={{ pointerEvents: "none" }} zIndexRange={[30, 0]}>
                <div className="w-56 rounded-xs border border-hairline bg-raised/95 p-1.5 shadow-raised">
                  <p className="font-mono text-2xs" style={{ color: s.relation === "supports" ? cyan : verm }}>
                    {s.relation} · {s.item?.source_type ?? "evidence"}
                  </p>
                  <p className="line-clamp-3 text-xs text-bone">{s.item?.excerpt ?? s.id}</p>
                </div>
              </Html>
            )}
          </mesh>
        ))}
        {layout.ghosts.map((g, i) => (
          <group key={i} position={g.pos}>
            <mesh>
              <sphereGeometry args={[0.28, 12, 8]} />
              <meshBasicMaterial color={cssColor("--steel")} wireframe transparent opacity={0.45} />
            </mesh>
            <Html position={[0.45, 0, 0]} style={{ pointerEvents: "none" }}>
              <span className="whitespace-nowrap font-mono text-2xs text-dim">
                ◌ {g.text.length > 34 ? g.text.slice(0, 33) + "…" : g.text}
              </span>
            </Html>
          </group>
        ))}
      </group>
      <CameraControls makeDefault minDistance={6} maxDistance={30} />
      {!perf && (
        <EffectComposer multisampling={0}>
          <Bloom luminanceThreshold={0.6} intensity={0.6} mipmapBlur />
        </EffectComposer>
      )}
    </>
  );
}
