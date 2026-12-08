import { CameraControls, ContactShadows, Html } from "@react-three/drei";
import { useFrame } from "@react-three/fiber";
import { Bloom, DepthOfField, EffectComposer, Vignette } from "@react-three/postprocessing";
import { useEffect, useMemo, useRef, useState } from "react";
import * as THREE from "three";
import { StudioEnvironment, type SceneProps } from "./CanvasHost";

export type BearingPart = "outer_race" | "inner_race" | "rolling_element" | "cage" | "shaft";

export interface BearingDrive {
  rpm: number; // shaft speed
  vib: number; // 0..1 vibration severity (normalised RMS vs baseline)
  heat: number; // 0..1 temperature (normalised)
  defect: "outer" | "inner" | "ball" | null;
  defectSeverity: number; // 0..1 from envelope ratios
  nBalls: number;
  ftfRatio: number; // cage speed / shaft speed
  waveform: number[]; // g, for displacement
}

export interface PartInfo {
  title: string;
  failureModes: string[];
  incidents: string[];
  note?: string;
}

const PITCH = 1.3;
const BALL_R = 0.3;
const HALF_H = 0.42;

function racesProfile(kind: "outer" | "inner"): THREE.Vector2[] {
  const gr = BALL_R * 1.04;
  const pts: THREE.Vector2[] = [];
  const steps = 24;
  if (kind === "outer") {
    const ri = PITCH + BALL_R * 0.52;
    const ro = 2.05;
    const a0 = Math.acos((ri - PITCH) / gr);
    pts.push(
      new THREE.Vector2(ri, -HALF_H),
      new THREE.Vector2(ro - 0.04, -HALF_H),
      new THREE.Vector2(ro, -HALF_H + 0.04),
    );
    pts.push(new THREE.Vector2(ro, HALF_H - 0.04), new THREE.Vector2(ro - 0.04, HALF_H), new THREE.Vector2(ri, HALF_H));
    for (let i = 0; i <= steps; i++) {
      const a = a0 - (2 * a0 * i) / steps;
      pts.push(new THREE.Vector2(PITCH + gr * Math.cos(a), gr * Math.sin(a)));
    }
    pts.push(new THREE.Vector2(ri, -HALF_H));
  } else {
    const rb = 0.62;
    const rio = PITCH - BALL_R * 0.52;
    const a1 = Math.acos((rio - PITCH) / gr);
    pts.push(
      new THREE.Vector2(rb, HALF_H),
      new THREE.Vector2(rb, -HALF_H),
      new THREE.Vector2(rio - 0.04, -HALF_H),
      new THREE.Vector2(rio, -HALF_H + 0.04),
    );
    for (let i = 0; i <= steps; i++) {
      const a = 2 * Math.PI - a1 - ((2 * Math.PI - 2 * a1) * i) / steps;
      pts.push(new THREE.Vector2(PITCH + gr * Math.cos(a), gr * Math.sin(a)));
    }
    pts.push(
      new THREE.Vector2(rio, HALF_H - 0.04),
      new THREE.Vector2(rio - 0.04, HALF_H),
      new THREE.Vector2(rb, HALF_H),
    );
  }
  return pts;
}

/** Physical steel with shader hooks: vertex vibration displacement + angular heat-map emission. */
function useInstrumentMaterial(params: THREE.MeshPhysicalMaterialParameters) {
  const uniforms = useMemo(
    () => ({
      uTime: { value: 0 },
      uVib: { value: 0 },
      uHeat: { value: 0 },
      uBase: { value: 0 },
      uSpot: { value: new THREE.Vector2(0, 1) },
      uHeatColor: { value: new THREE.Color("#E5533D") },
      uHover: { value: 0 },
      uSharp: { value: 90 },
    }),
    [],
  );
  const material = useMemo(() => {
    const m = new THREE.MeshPhysicalMaterial(params);
    m.onBeforeCompile = (shader) => {
      Object.assign(shader.uniforms, uniforms);
      shader.vertexShader = shader.vertexShader
        .replace("#include <common>", "#include <common>\nuniform float uTime; uniform float uVib; varying vec3 vObj;")
        .replace(
          "#include <begin_vertex>",
          "#include <begin_vertex>\nvObj = position;\ntransformed += normal * uVib * 0.018 * sin(uTime * 41.0 + position.x * 9.0 + position.z * 7.0);",
        );
      shader.fragmentShader = shader.fragmentShader
        .replace(
          "#include <common>",
          "#include <common>\nuniform float uHeat; uniform float uBase; uniform vec2 uSpot; uniform vec3 uHeatColor; uniform float uHover; uniform float uSharp; varying vec3 vObj;",
        )
        .replace(
          "#include <emissivemap_fragment>",
          `#include <emissivemap_fragment>
           vec2 dir = normalize(vObj.xz + 1e-5);
           float d = 1.0 - dot(dir, uSpot);
           float spot = exp(-d * d * uSharp);
           totalEmissiveRadiance += uHeatColor * (uHeat * spot * 1.6 + max(uBase - 0.75, 0.0) * 0.02);
           totalEmissiveRadiance += vec3(0.95, 0.64, 0.23) * uHover * 0.18;`,
        );
    };
    return m;
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => () => material.dispose(), [material]);
  return { material, uniforms };
}

export function LivingBearingScene({
  drive,
  info,
  onSelect,
  perf,
  reduced,
}: SceneProps & { drive: BearingDrive; info: Record<BearingPart, PartInfo>; onSelect: (p: BearingPart) => void }) {
  const outerGeo = useMemo(() => new THREE.LatheGeometry(racesProfile("outer"), 128), []);
  const innerGeo = useMemo(() => new THREE.LatheGeometry(racesProfile("inner"), 128), []);
  const ballGeo = useMemo(() => new THREE.SphereGeometry(BALL_R, perf ? 20 : 40, perf ? 14 : 28), [perf]);
  const ringGeo = useMemo(() => new THREE.TorusGeometry(PITCH, 0.028, 10, 128), []);
  const barGeo = useMemo(() => new THREE.CylinderGeometry(0.03, 0.03, BALL_R * 1.75, 8), []);
  const shaftGeo = useMemo(() => new THREE.CylinderGeometry(0.6, 0.6, 2.6, 64, 1), []);
  useEffect(
    () => () => {
      [outerGeo, innerGeo, ballGeo, ringGeo, barGeo, shaftGeo].forEach((g) => g.dispose());
    },
    [outerGeo, innerGeo, ballGeo, ringGeo, barGeo, shaftGeo],
  );

  const outer = useInstrumentMaterial({
    color: "#b9bec4",
    metalness: 1,
    roughness: 0.26,
    clearcoat: 0.35,
    clearcoatRoughness: 0.35,
  });
  const inner = useInstrumentMaterial({
    color: "#c4c8cc",
    metalness: 1,
    roughness: 0.22,
    clearcoat: 0.3,
    clearcoatRoughness: 0.3,
  });
  const balls = useInstrumentMaterial({
    color: "#d9dcdf",
    metalness: 1,
    roughness: 0.12,
    clearcoat: 0.6,
    clearcoatRoughness: 0.15,
  });
  const cageMat = useMemo(
    () => new THREE.MeshPhysicalMaterial({ color: "#a8834e", metalness: 1, roughness: 0.42 }),
    [],
  );
  const shaftMat = useMemo(
    () => new THREE.MeshPhysicalMaterial({ color: "#8a9198", metalness: 0.85, roughness: 0.32 }),
    [],
  );
  const spallMat = useMemo(
    () => new THREE.MeshStandardMaterial({ color: "#1a1410", roughness: 1, metalness: 0.2 }),
    [],
  );
  useEffect(() => () => [cageMat, shaftMat, spallMat].forEach((m) => m.dispose()), [cageMat, shaftMat, spallMat]);

  const rig = useRef<THREE.Group>(null);
  const rotor = useRef<THREE.Group>(null);
  const cage = useRef<THREE.Group>(null);
  const ballMesh = useRef<THREE.InstancedMesh>(null);
  const bars = useRef<THREE.InstancedMesh>(null);
  const [hover, setHover] = useState<{ part: BearingPart; point: THREE.Vector3 } | null>(null);
  const n = Math.max(6, Math.min(18, drive.nBalls || 8));
  const tmp = useMemo(() => new THREE.Object3D(), []);
  const spin = useRef(0);
  const orbit = useRef(0);
  const waveIdx = useRef(0);
  const controls = useRef<CameraControls>(null);

  // layout bars between balls once per n
  useEffect(() => {
    const m = bars.current;
    if (!m) return;
    for (let i = 0; i < n; i++) {
      const a = ((i + 0.5) / n) * Math.PI * 2;
      tmp.position.set(Math.cos(a) * PITCH, 0, Math.sin(a) * PITCH);
      tmp.rotation.set(0, 0, 0);
      tmp.updateMatrix();
      m.setMatrixAt(i, tmp.matrix);
    }
    m.instanceMatrix.needsUpdate = true;
  }, [n, tmp]);

  useFrame((_, dt) => {
    const d = Math.min(dt, 0.05);
    const omega = (drive.rpm / 60) * Math.PI * 2 * (reduced ? 0 : 0.012);
    spin.current += omega * d;
    orbit.current += omega * drive.ftfRatio * d;
    if (rotor.current) rotor.current.rotation.y = spin.current;
    if (cage.current) cage.current.rotation.y = orbit.current;
    const m = ballMesh.current;
    if (m) {
      for (let i = 0; i < n; i++) {
        const a = (i / n) * Math.PI * 2 + orbit.current;
        tmp.position.set(Math.cos(a) * PITCH, 0, Math.sin(a) * PITCH);
        tmp.rotation.set(0, -a, spin.current * 2.4);
        tmp.updateMatrix();
        m.setMatrixAt(i, tmp.matrix);
      }
      m.instanceMatrix.needsUpdate = true;
    }
    // vibration displacement driven by the measured waveform (exaggerated for visibility)
    if (rig.current && drive.waveform.length && !reduced) {
      waveIdx.current = (waveIdx.current + Math.max(1, Math.round(d * 900))) % drive.waveform.length;
      const s = drive.waveform[waveIdx.current];
      const k = 0.06 * drive.vib;
      rig.current.position.set(s * k, drive.waveform[(waveIdx.current + 37) % drive.waveform.length] * k, 0);
    }
    const t = performance.now() / 1000;
    for (const [u, part] of [
      [outer.uniforms, "outer_race"],
      [inner.uniforms, "inner_race"],
      [balls.uniforms, "rolling_element"],
    ] as const) {
      u.uTime.value = t;
      u.uVib.value = reduced ? 0 : drive.vib;
      u.uBase.value = drive.heat;
      const isDef =
        (drive.defect === "outer" && part === "outer_race") ||
        (drive.defect === "inner" && part === "inner_race") ||
        (drive.defect === "ball" && part === "rolling_element");
      u.uHeat.value = isDef ? drive.defectSeverity : 0;
      u.uHover.value = hover?.part === part ? 1 : 0;
    }
    balls.uniforms.uSharp.value = 0; // a damaged rolling element heats uniformly
    // inner race heat spot rotates with the shaft (load-zone passage)
    inner.uniforms.uSpot.value.set(Math.sin(spin.current), Math.cos(spin.current));
    outer.uniforms.uSpot.value.set(0, 1);
  });

  const over = (part: BearingPart) => (e: { stopPropagation: () => void; point: THREE.Vector3 }) => {
    e.stopPropagation();
    setHover({ part, point: e.point.clone() });
    document.body.style.cursor = "pointer";
  };
  const out = () => {
    setHover(null);
    document.body.style.cursor = "";
  };
  const click = (part: BearingPart) => (e: { stopPropagation: () => void }) => {
    e.stopPropagation();
    onSelect(part);
  };
  const spallScale = drive.defect === "outer" ? 0.25 + drive.defectSeverity : 0;

  return (
    <>
      <StudioEnvironment />
      <ambientLight intensity={0.12} />
      <directionalLight position={[4, 6, 5]} intensity={1.4} castShadow={!perf} shadow-mapSize={[1024, 1024]} />
      <group ref={rig} rotation={[0.95, 0.1, 0.42]}>
        <mesh
          geometry={outerGeo}
          material={outer.material}
          castShadow
          onPointerOver={over("outer_race")}
          onPointerOut={out}
          onClick={click("outer_race")}
        />
        {spallScale > 0 && (
          <mesh
            position={[0, 0, PITCH + BALL_R * 0.98]}
            scale={[spallScale * 0.18, spallScale * 0.12, 0.04]}
            material={spallMat}
          >
            <sphereGeometry args={[1, 16, 12]} />
          </mesh>
        )}
        <group ref={rotor}>
          <mesh
            geometry={innerGeo}
            material={inner.material}
            castShadow
            onPointerOver={over("inner_race")}
            onPointerOut={out}
            onClick={click("inner_race")}
          />
          <mesh
            geometry={shaftGeo}
            material={shaftMat}
            onPointerOver={over("shaft")}
            onPointerOut={out}
            onClick={click("shaft")}
          />
          <mesh position={[0.58, 0, 0]} scale={[0.06, 2.5, 0.18]}>
            <boxGeometry />
            <meshStandardMaterial color="#2c3136" metalness={0.8} roughness={0.5} />
          </mesh>
        </group>
        <instancedMesh
          ref={ballMesh}
          args={[ballGeo, balls.material, n]}
          castShadow
          onPointerOver={over("rolling_element")}
          onPointerOut={out}
          onClick={click("rolling_element")}
        />
        <group ref={cage} onPointerOver={over("cage")} onPointerOut={out} onClick={click("cage")}>
          <mesh geometry={ringGeo} material={cageMat} position={[0, BALL_R * 0.86, 0]} rotation={[Math.PI / 2, 0, 0]} />
          <mesh
            geometry={ringGeo}
            material={cageMat}
            position={[0, -BALL_R * 0.86, 0]}
            rotation={[Math.PI / 2, 0, 0]}
          />
          <instancedMesh ref={bars} args={[barGeo, cageMat, n]} />
        </group>
        {hover && (
          <Html position={hover.point} style={{ pointerEvents: "none" }} zIndexRange={[40, 0]}>
            <div className="ticks surface w-64 -translate-y-full translate-x-3 bg-raised/95 p-2.5 shadow-raised">
              <p className="micro text-amber">{hover.part.replace("_", " ")}</p>
              <p className="mt-0.5 font-display text-base font-semibold uppercase tracking-wide text-bone">
                {info[hover.part].title}
              </p>
              <p className="mt-1.5 micro">failure modes</p>
              <p className="text-sm text-steel">{info[hover.part].failureModes.join(" · ") || "—"}</p>
              <p className="mt-1.5 micro">linked incidents ({info[hover.part].incidents.length})</p>
              <p className="font-mono text-xs text-bone">
                {info[hover.part].incidents.slice(0, 6).join("  ") || "none recorded"}
              </p>
              {info[hover.part].note && <p className="mt-1.5 text-xs text-dim">{info[hover.part].note}</p>}
              <p className="mt-1.5 font-mono text-2xs text-dim">click to inspect</p>
            </div>
          </Html>
        )}
      </group>
      <ContactShadows
        position={[0, -2.25, 0]}
        opacity={0.55}
        scale={9}
        blur={2.4}
        far={4}
        resolution={perf ? 256 : 512}
        frames={perf ? 1 : Infinity}
      />
      <CameraControls ref={controls} makeDefault minDistance={4} maxDistance={11} dollySpeed={0.4} smoothTime={0.35} />
      <Drift controls={controls} enabled={!reduced && !perf} />
      {!perf && (
        <EffectComposer multisampling={0}>
          <DepthOfField focusDistance={0.012} focalLength={0.04} bokehScale={1.4} />
          <Bloom luminanceThreshold={0.85} luminanceSmoothing={0.2} intensity={0.55} mipmapBlur />
          <Vignette eskil={false} offset={0.25} darkness={0.55} />
        </EffectComposer>
      )}
    </>
  );
}

/** Slow azimuth drift through CameraControls (disabled for reduced motion / performance mode). */
function Drift({ enabled, controls }: { enabled: boolean; controls: React.RefObject<CameraControls> }) {
  useFrame((_, dt) => {
    if (!enabled || !controls.current) return;
    controls.current.rotate(Math.min(dt, 0.05) * 0.035, 0, false);
  });
  return null;
}
