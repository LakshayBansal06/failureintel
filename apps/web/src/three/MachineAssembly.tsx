import { CameraControls, ContactShadows, Html } from "@react-three/drei";
import { useFrame } from "@react-three/fiber";
import { Bloom, EffectComposer } from "@react-three/postprocessing";
import { useEffect, useMemo, useRef, useState } from "react";
import * as THREE from "three";
import { StudioEnvironment, heatColor, type SceneProps } from "./CanvasHost";

export interface PartSpec {
  key: string; // component type + position, e.g. "bearing:DE"
  componentId: string | null;
  label: string;
  risk: number; // 0..1 (incident density, documented in the legend)
  incidents: number;
}

type PartDef = {
  key: string;
  build: () => THREE.Object3D;
  base: [number, number, number];
  explode: [number, number, number];
};

const steel = (c = "#9aa1a8", r = 0.32) =>
  new THREE.MeshPhysicalMaterial({ color: c, metalness: 0.95, roughness: r, clearcoat: 0.2 });

function finnedHousing(len: number, r: number) {
  const g = new THREE.Group();
  const body = new THREE.Mesh(new THREE.CylinderGeometry(r, r, len, 64, 1, true), steel("#3d4a52", 0.55));
  body.rotation.z = Math.PI / 2;
  g.add(body);
  const finGeo = new THREE.BoxGeometry(len * 0.94, 0.05, 0.16);
  const finMat = steel("#454c55", 0.6);
  for (let i = 0; i < 28; i++) {
    const a = (i / 28) * Math.PI * 2;
    const f = new THREE.Mesh(finGeo, finMat);
    f.position.set(0, Math.cos(a) * (r + 0.06), Math.sin(a) * (r + 0.06));
    f.rotation.x = a;
    g.add(f);
  }
  for (const s of [-1, 1]) {
    const cap = new THREE.Mesh(new THREE.CylinderGeometry(r + 0.1, r + 0.1, 0.14, 64), steel("#4a525b", 0.5));
    cap.rotation.z = Math.PI / 2;
    cap.position.x = (s * len) / 2;
    g.add(cap);
  }
  return g;
}

function bearingUnit() {
  const g = new THREE.Group();
  const outer = new THREE.Mesh(new THREE.TorusGeometry(0.42, 0.09, 16, 48), steel("#c2c6cb", 0.22));
  outer.rotation.y = Math.PI / 2;
  const inner = new THREE.Mesh(new THREE.TorusGeometry(0.27, 0.06, 12, 48), steel("#cfd2d6", 0.2));
  inner.rotation.y = Math.PI / 2;
  g.add(outer, inner);
  const ball = new THREE.SphereGeometry(0.065, 16, 12);
  const bm = steel("#e2e4e7", 0.12);
  for (let i = 0; i < 9; i++) {
    const a = (i / 9) * Math.PI * 2;
    const b = new THREE.Mesh(ball, bm);
    b.position.set(0, Math.cos(a) * 0.345, Math.sin(a) * 0.345);
    g.add(b);
  }
  return g;
}

function gear(r: number, teeth: number, w: number, color: string) {
  const g = new THREE.Group();
  const disk = new THREE.Mesh(new THREE.CylinderGeometry(r, r, w, 48), steel(color, 0.35));
  disk.rotation.z = Math.PI / 2;
  g.add(disk);
  const tg = new THREE.BoxGeometry(w, 0.12, 0.09);
  const tm = steel(color, 0.35);
  for (let i = 0; i < teeth; i++) {
    const a = (i / teeth) * Math.PI * 2;
    const t = new THREE.Mesh(tg, tm);
    t.position.set(0, Math.cos(a) * (r + 0.05), Math.sin(a) * (r + 0.05));
    t.rotation.x = a;
    g.add(t);
  }
  return g;
}

function bladed(r: number, blades: number, color: string, twist = 0.5) {
  const g = new THREE.Group();
  const hub = new THREE.Mesh(new THREE.CylinderGeometry(0.22, 0.22, 0.3, 32), steel("#6d747c", 0.4));
  hub.rotation.z = Math.PI / 2;
  g.add(hub);
  const bg = new THREE.BoxGeometry(0.05, r, 0.28);
  const bm = steel(color, 0.42);
  for (let i = 0; i < blades; i++) {
    const a = (i / blades) * Math.PI * 2;
    const b = new THREE.Mesh(bg, bm);
    b.position.set(0, Math.cos(a) * (r / 2 + 0.18), Math.sin(a) * (r / 2 + 0.18));
    b.rotation.set(a, twist, 0);
    g.add(b);
  }
  return g;
}

function cyl(r: number, len: number, color: string, rough = 0.35) {
  const m = new THREE.Mesh(new THREE.CylinderGeometry(r, r, len, 48), steel(color, rough));
  m.rotation.z = Math.PI / 2;
  return m;
}

function coupling() {
  const g = new THREE.Group();
  const a = cyl(0.34, 0.22, "#7d6a4f", 0.45);
  a.position.x = -0.13;
  const b = cyl(0.34, 0.22, "#7d6a4f", 0.45);
  b.position.x = 0.13;
  const spider = cyl(0.3, 0.06, "#1d2024", 0.9);
  g.add(a, b, spider);
  return g;
}

function layout(assetType: string): PartDef[] {
  switch (assetType) {
    case "pump":
      return [
        { key: "housing:", build: () => finnedHousing(1.9, 0.62), base: [-0.9, 0, 0], explode: [0, 1.6, 0] },
        { key: "shaft:", build: () => cyl(0.12, 4.4, "#8f969e", 0.25), base: [-0.2, 0, 0], explode: [0, 0, 0] },
        { key: "bearing:NDE", build: bearingUnit, base: [-1.65, 0, 0], explode: [-0.9, -0.3, 0] },
        { key: "bearing:DE", build: bearingUnit, base: [-0.15, 0, 0], explode: [0.1, -1.1, 0] },
        {
          key: "mechanical_seal:",
          build: () =>
            new THREE.Mesh(new THREE.TorusGeometry(0.22, 0.07, 12, 40).rotateY(Math.PI / 2), steel("#b4b8bc", 0.3)),
          base: [0.45, 0, 0],
          explode: [0.4, -0.9, 0.4],
        },
        { key: "impeller:", build: () => bladed(0.7, 7, "#a88b5c", 0.9), base: [1.35, 0, 0], explode: [1.4, 0, 0] },
        { key: "coupling:", build: coupling, base: [-2.4, 0, 0], explode: [-1.4, 0, 0] },
      ];
    case "gearbox":
      return [
        {
          key: "housing:",
          build: () => new THREE.Mesh(new THREE.BoxGeometry(2.6, 2.4, 1.4), steel("#3f464f", 0.55)),
          base: [0, 0.4, 0],
          explode: [0, 2.2, 0],
        },
        { key: "shaft:", build: () => cyl(0.11, 4.0, "#8f969e", 0.25), base: [0, -0.2, 0], explode: [0, 0, 0] },
        {
          key: "gear_set:",
          build: () => {
            const g = new THREE.Group();
            const a = gear(0.45, 22, 0.35, "#9aa1a8");
            a.position.y = -0.2;
            const b = gear(0.9, 44, 0.35, "#8a9098");
            b.position.y = 1.2;
            g.add(a, b);
            return g;
          },
          base: [0, 0, 0],
          explode: [0, 0, 1.6],
        },
        { key: "bearing:DE", build: bearingUnit, base: [1.15, -0.2, 0], explode: [1.2, -0.9, 0] },
        { key: "bearing:NDE", build: bearingUnit, base: [-1.15, -0.2, 0], explode: [-1.2, -0.9, 0] },
        {
          key: "seal:",
          build: () =>
            new THREE.Mesh(new THREE.TorusGeometry(0.18, 0.05, 10, 32).rotateY(Math.PI / 2), steel("#1f2327", 0.8)),
          base: [1.5, -0.2, 0],
          explode: [1.6, 0, 0.6],
        },
      ];
    case "fan":
      return [
        {
          key: "housing:",
          build: () =>
            new THREE.Mesh(new THREE.TorusGeometry(1.25, 0.12, 16, 96).rotateY(Math.PI / 2), steel("#454c55", 0.5)),
          base: [1.3, 0, 0],
          explode: [1.3, 1.9, 0],
        },
        { key: "shaft:", build: () => cyl(0.12, 3.8, "#8f969e", 0.25), base: [0, 0, 0], explode: [0, 0, 0] },
        { key: "fan_wheel:", build: () => bladed(1.0, 10, "#9aa1a8", 0.45), base: [1.3, 0, 0], explode: [2.2, 0, 0] },
        { key: "bearing:DE", build: bearingUnit, base: [0.3, 0, 0], explode: [0.3, -1.1, 0] },
        { key: "bearing:NDE", build: bearingUnit, base: [-1.2, 0, 0], explode: [-1.3, -1.1, 0] },
      ];
    default: // motor
      return [
        { key: "housing:", build: () => finnedHousing(2.2, 0.8), base: [-0.5, 0, 0], explode: [0, 1.9, 0] },
        { key: "rotor:", build: () => cyl(0.55, 1.6, "#7b5f3c", 0.5), base: [-0.5, 0, 0], explode: [0, 0, 1.6] },
        { key: "shaft:", build: () => cyl(0.13, 4.6, "#8f969e", 0.25), base: [0, 0, 0], explode: [0, 0, 0] },
        { key: "bearing:NDE", build: bearingUnit, base: [-1.75, 0, 0], explode: [-1.2, -0.4, 0] },
        { key: "bearing:DE", build: bearingUnit, base: [0.75, 0, 0], explode: [0.7, -1.2, 0] },
        { key: "coupling:", build: coupling, base: [1.95, 0, 0], explode: [1.4, 0, 0] },
      ];
  }
}

function Part({
  def,
  spec,
  explode,
  selected,
  section,
  onPick,
}: {
  def: PartDef;
  spec?: PartSpec;
  explode: number;
  selected: boolean;
  section: THREE.Plane | null;
  onPick: (k: string) => void;
}) {
  const obj = useMemo(() => def.build(), [def]);
  const ref = useRef<THREE.Group>(null);
  const [hover, setHover] = useState(false);
  const tint = useMemo(() => heatColor(spec ? 0.15 + spec.risk * 0.85 : 0.1), [spec]);
  useEffect(() => {
    obj.traverse((o) => {
      const m = (o as THREE.Mesh).material as THREE.MeshPhysicalMaterial | undefined;
      if (!m || !("emissive" in m)) return;
      if (!m.userData.base) m.userData.base = m.color.clone();
      m.color.copy(m.userData.base as THREE.Color).lerp(tint, spec ? spec.risk * 0.28 : 0);
      m.emissive = new THREE.Color("#F2A23A");
      m.emissiveIntensity = selected ? 0.22 : hover ? 0.12 : 0;
      m.clippingPlanes = def.key === "housing:" && section ? [section] : [];
      m.side = def.key === "housing:" && section ? THREE.DoubleSide : THREE.FrontSide;
      m.needsUpdate = true;
    });
  }, [obj, tint, selected, hover, section, spec, def.key]);
  useEffect(
    () => () =>
      obj.traverse((o) => {
        const mesh = o as THREE.Mesh;
        mesh.geometry?.dispose();
        (mesh.material as THREE.Material | undefined)?.dispose?.();
      }),
    [obj],
  );
  useFrame((_, dt) => {
    const g = ref.current;
    if (!g) return;
    const k = 1 - Math.pow(0.0015, Math.min(dt, 0.05));
    g.position.x += (def.base[0] + def.explode[0] * explode - g.position.x) * k;
    g.position.y += (def.base[1] + def.explode[1] * explode - g.position.y) * k;
    g.position.z += (def.base[2] + def.explode[2] * explode - g.position.z) * k;
  });
  return (
    <group
      ref={ref}
      position={def.base}
      name={def.key}
      onPointerOver={(e) => {
        e.stopPropagation();
        setHover(true);
        document.body.style.cursor = "pointer";
      }}
      onPointerOut={() => {
        setHover(false);
        document.body.style.cursor = "";
      }}
      onClick={(e) => {
        e.stopPropagation();
        onPick(def.key);
      }}
    >
      <primitive object={obj} />
      {(hover || selected) && spec && (
        <Html position={[0, 0.95, 0]} center style={{ pointerEvents: "none" }} zIndexRange={[40, 0]}>
          <div className="surface whitespace-nowrap bg-raised/95 px-2 py-1 shadow-raised">
            <p className="font-mono text-xs text-bone">{spec.label}</p>
            <p className="font-mono text-2xs text-dim">
              {spec.componentId ?? "not in configuration"} · {spec.incidents} incidents
            </p>
          </div>
        </Html>
      )}
    </group>
  );
}

export type CameraPreset = "iso" | "front" | "section";

export function MachineAssemblyScene({
  assetType,
  parts,
  explode,
  preset,
  selected,
  onPick,
  perf,
  reduced,
}: SceneProps & {
  assetType: string;
  parts: Record<string, PartSpec>;
  explode: number;
  preset: CameraPreset;
  selected: string | null;
  onPick: (k: string) => void;
}) {
  const defs = useMemo(() => layout(assetType), [assetType]);
  const controls = useRef<CameraControls>(null);
  const plane = useMemo(() => new THREE.Plane(new THREE.Vector3(0, 0, -1), 0), []);
  const root = useRef<THREE.Group>(null);
  useEffect(() => {
    const c = controls.current;
    if (!c) return;
    const smooth = !reduced;
    if (preset === "front") c.setLookAt(0, 0.3, 5.6, 0, 0, 0, smooth);
    else if (preset === "section") c.setLookAt(0.4, 1.2, 4.8, 0, 0, 0, smooth);
    else c.setLookAt(3.9, 2.4, 4.2, 0, 0, 0, smooth);
  }, [preset, reduced]);
  useEffect(() => {
    const c = controls.current;
    if (!c || !selected || !root.current) return;
    const obj = root.current.getObjectByName(selected);
    if (obj) {
      const box = new THREE.Box3().setFromObject(obj);
      c.fitToBox(box, !reduced, { paddingTop: 1.2, paddingBottom: 1.2, paddingLeft: 1.8, paddingRight: 1.8 });
    }
  }, [selected, reduced]);
  return (
    <>
      <StudioEnvironment intensity={0.9} />
      <ambientLight intensity={0.15} />
      <directionalLight position={[5, 7, 4]} intensity={1.3} castShadow={!perf} />
      <group ref={root}>
        {defs.map((d) => (
          <Part
            key={d.key}
            def={d}
            spec={parts[d.key]}
            explode={explode}
            selected={selected === d.key}
            section={preset === "section" ? plane : null}
            onPick={onPick}
          />
        ))}
      </group>
      <gridHelper args={[14, 28, "#2a3038", "#191d22"]} position={[0, -1.6, 0]} />
      <ContactShadows
        position={[0, -1.59, 0]}
        opacity={0.5}
        scale={12}
        blur={2.5}
        far={4}
        frames={perf ? 1 : Infinity}
      />
      <CameraControls ref={controls} makeDefault minDistance={3} maxDistance={14} smoothTime={0.4} />
      {!perf && (
        <EffectComposer multisampling={0}>
          <Bloom luminanceThreshold={0.9} intensity={0.4} mipmapBlur />
        </EffectComposer>
      )}
    </>
  );
}
