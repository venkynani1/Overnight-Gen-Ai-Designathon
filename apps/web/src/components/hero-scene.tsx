"use client";
/* The HexaIQ hero: developers on hexagon tiles build with an AI (the lime orb streams prompts to their laptops); then
   the orb goes dark, one screen turns red (the planted bug) and is repaired by hand. Everything is drawn from
   primitives and canvas textures, so nothing is fetched from a CDN. */
import { RoundedBox } from "@react-three/drei";
import { Canvas, useFrame, useThree } from "@react-three/fiber";
import { useEffect, useMemo, useRef, useState } from "react";
import * as THREE from "three";

export type Phase = "build" | "debug" | "fixed";
const LOOP = 14;                                  // seconds: build 0-7, debug 7-11, fixed 11-14
const phaseAt = (t: number): Phase => { const s = t % LOOP; return s < 7 ? "build" : s < 11 ? "debug" : "fixed"; };

const NAVY = "#0a1a66", DEEP = "#060f40", BLUE = "#0d2af2", SOFT = "#9ba7ff", LIME = "#d7f12c", PAPER = "#f6f7fb", RED = "#ff4d5e";

const CODE = [
  [["def ", SOFT], ["solve", LIME], ["(payload):", PAPER]],
  [["    tickets = ", PAPER], ["payload", SOFT], ["[\"tickets\"]", "#ffd27d"]],
  [["    rank = {", PAPER], ["\"P1\"", "#ffd27d"], [": 1, ", PAPER], ["\"P2\"", "#ffd27d"], [": 2}", PAPER]],
  [["    order = ", PAPER], ["sorted", LIME], ["(tickets,", PAPER]],
  [["        key=", SOFT], ["lambda", LIME], [" t: (rank[t[", PAPER], ["\"severity\"", "#ffd27d"], ["]],", PAPER]],
  [["                   t[", PAPER], ["\"deadline_s\"", "#ffd27d"], ["],", PAPER]],
  [["                   t[", PAPER], ["\"created_s\"", "#ffd27d"], ["]))", PAPER]],
  [["    ", PAPER], ["return", LIME], [" {", PAPER], ["\"order\"", "#ffd27d"], [": [t[", PAPER], ["\"id\"", "#ffd27d"], ["] ...]}", PAPER]],
  [["", PAPER]],
  [["# tests: 15 / 15 passed", "#7f8dff"]],
] as const;

/** One laptop screen: scrolling code drawn on a canvas, tinted by the story's phase. */
function useScreen(seed: number) {
  return useMemo(() => {
    const c = document.createElement("canvas");
    c.width = 512; c.height = 320;
    const tex = new THREE.CanvasTexture(c);
    tex.colorSpace = THREE.SRGBColorSpace;
    const draw = (scroll: number, state: "ok" | "bug" | "fixed") => {
      const g = c.getContext("2d")!;
      g.fillStyle = state === "bug" ? "#2a0a1e" : "#0b1250";
      g.fillRect(0, 0, 512, 320);
      g.font = "600 19px ui-monospace, Menlo, Consolas, monospace";
      const lines = CODE.length, lh = 27;
      for (let i = 0; i < 14; i++) {
        const li = (i + Math.floor(scroll) + seed) % lines;
        const y = 34 + i * lh - (scroll % 1) * lh;
        const bugLine = state !== "ok" && li === 6;
        if (bugLine) { g.fillStyle = state === "bug" ? "rgba(255,77,94,.28)" : "rgba(215,241,44,.22)"; g.fillRect(0, y - 20, 512, lh); }
        let x = 18;
        for (const [txt, col] of CODE[li]) {
          const t = bugLine && txt.includes("created_s") ? (state === "bug" ? "-t[\"created_s\"" : txt) : txt;
          g.fillStyle = bugLine && state === "bug" ? "#ffb3bb" : col;
          g.fillText(t, x, y);
          x += g.measureText(t).width;
        }
      }
      g.lineWidth = 10;
      g.strokeStyle = state === "bug" ? RED : state === "fixed" ? LIME : "rgba(155,167,255,.35)";
      g.strokeRect(0, 0, 512, 320);
      if (state !== "ok") {
        g.fillStyle = state === "bug" ? RED : LIME;
        g.fillRect(330, 268, 168, 36);
        g.fillStyle = state === "bug" ? "#fff" : NAVY;
        g.font = "700 18px ui-sans-serif, system-ui, sans-serif";
        g.fillText(state === "bug" ? "2 tests failing" : "All tests pass", 344, 292);
      }
      tex.needsUpdate = true;
    };
    draw(0, "ok");
    return { tex, draw };
  }, [seed]);
}

type DevProps = { position: [number, number, number]; rotation: number; shirt: string; skin: string; hair: string; seed: number; hero?: boolean; still: boolean; clock: React.MutableRefObject<number> };

function Developer({ position, rotation, shirt, skin, hair, seed, hero, still, clock }: DevProps) {
  const left = useRef<THREE.Group>(null), right = useRef<THREE.Group>(null), head = useRef<THREE.Group>(null);
  const screen = useScreen(seed);
  const last = useRef({ t: -1, state: "" });
  useFrame(() => {
    const t = clock.current, ph = phaseAt(t);
    const state = hero && ph !== "build" ? (ph === "debug" ? "bug" : "fixed") : "ok";
    const typing = still ? 0 : ph === "debug" && hero ? 0.35 : 1;
    if (left.current && right.current) {
      left.current.rotation.x = -1.25 + Math.sin(t * 13 + seed) * 0.09 * typing;
      right.current.rotation.x = -1.25 + Math.sin(t * 13 + seed + 1.7) * 0.09 * typing;
    }
    if (head.current) {
      head.current.rotation.x = 0.12 + Math.sin(t * 1.3 + seed) * 0.04;
      head.current.rotation.y = hero && ph === "debug" ? Math.sin(t * 2.2) * 0.18 : Math.sin(t * 0.7 + seed) * 0.08;
    }
    const scroll = still ? seed : t * (hero && ph === "debug" ? 0.4 : 1.6) + seed;
    if (Math.abs(scroll - last.current.t) > 0.05 || state !== last.current.state) { screen.draw(scroll, state); last.current = { t: scroll, state }; }
  });
  return (
    <group position={position} rotation={[0, rotation, 0]}>
      {/* desk */}
      <RoundedBox args={[1.5, 0.06, 0.75]} radius={0.02} position={[0, 0.78, 0]}><meshStandardMaterial color="#1c2f9c" roughness={0.6} /></RoundedBox>
      {[[-0.68, -0.3], [0.68, -0.3], [-0.68, 0.3], [0.68, 0.3]].map(([x, z], i) => (
        <mesh key={i} position={[x, 0.39, z]}><boxGeometry args={[0.05, 0.78, 0.05]} /><meshStandardMaterial color="#111d6e" /></mesh>))}
      {/* laptop */}
      <mesh position={[0, 0.825, 0.05]}><boxGeometry args={[0.7, 0.03, 0.46]} /><meshStandardMaterial color="#c9cde0" metalness={0.6} roughness={0.35} /></mesh>
      <group position={[0, 0.84, -0.17]} rotation={[-0.22, 0, 0]}>
        <mesh position={[0, 0.23, 0]}><boxGeometry args={[0.72, 0.46, 0.02]} /><meshStandardMaterial color="#c9cde0" metalness={0.6} roughness={0.35} /></mesh>
        <mesh position={[0, 0.23, 0.012]}><planeGeometry args={[0.66, 0.41]} /><meshBasicMaterial map={screen.tex} toneMapped={false} /></mesh>
      </group>
      {/* mug */}
      <mesh position={[0.55, 0.86, 0.12]}><cylinderGeometry args={[0.05, 0.045, 0.12, 16]} /><meshStandardMaterial color={LIME} /></mesh>
      {/* chair */}
      <mesh position={[0, 0.45, 0.78]}><boxGeometry args={[0.5, 0.06, 0.46]} /><meshStandardMaterial color="#0b1450" /></mesh>
      <mesh position={[0, 0.78, 1.0]}><boxGeometry args={[0.5, 0.6, 0.06]} /><meshStandardMaterial color="#0b1450" /></mesh>
      <mesh position={[0, 0.22, 0.78]}><cylinderGeometry args={[0.03, 0.03, 0.44, 8]} /><meshStandardMaterial color="#2a3a9c" /></mesh>
      {/* person */}
      <mesh position={[0, 0.86, 0.74]}><capsuleGeometry args={[0.21, 0.36, 6, 14]} /><meshStandardMaterial color={shirt} roughness={0.8} /></mesh>
      <group ref={head} position={[0, 1.36, 0.7]}>
        <mesh><sphereGeometry args={[0.16, 24, 18]} /><meshStandardMaterial color={skin} roughness={0.7} /></mesh>
        <mesh position={[0, 0.05, 0.02]} scale={[1.05, 0.8, 1.05]}><sphereGeometry args={[0.165, 20, 14, 0, Math.PI * 2, 0, Math.PI / 2]} /><meshStandardMaterial color={hair} roughness={0.9} /></mesh>
      </group>
      {[[-0.24, left], [0.24, right]].map(([x, ref]: any, i) => (
        <group key={i} ref={ref} position={[x, 1.02, 0.7]}>
          <mesh position={[0, -0.24, 0]}><capsuleGeometry args={[0.06, 0.34, 4, 10]} /><meshStandardMaterial color={shirt} roughness={0.8} /></mesh>
          <mesh position={[0, -0.47, 0]}><sphereGeometry args={[0.06, 12, 10]} /><meshStandardMaterial color={skin} /></mesh>
        </group>))}
      {hero && <StatusRing clock={clock} />}
      {/* the screen's glow on the person */}
      <pointLight position={[0, 1.1, 0.1]} intensity={0.6} distance={1.6} color={SOFT} />
    </group>
  );
}

/** The AI: a lime icosahedron that streams prompt particles to every laptop while it is on. */
function AIOrb({ targets, still, clock }: { targets: THREE.Vector3[]; still: boolean; clock: React.MutableRefObject<number> }) {
  const shell = useRef<THREE.Mesh>(null), core = useRef<THREE.Mesh>(null), group = useRef<THREE.Group>(null);
  const dots = useRef<THREE.InstancedMesh>(null);
  const PER = 14;
  const curves = useMemo(() => targets.map((t) => new THREE.QuadraticBezierCurve3(new THREE.Vector3(0, 3.1, 0), new THREE.Vector3(t.x * 0.5, 3.4, t.z * 0.5), t.clone())), [targets]);
  const tmp = useMemo(() => new THREE.Object3D(), []);
  const lime = useMemo(() => new THREE.Color(LIME), []), dim = useMemo(() => new THREE.Color("#3a4a9a"), []);
  useFrame(() => {
    const t = clock.current, on = phaseAt(t) === "build";
    if (group.current) group.current.position.y = Math.sin(t * 1.1) * 0.12;
    if (shell.current) { shell.current.rotation.y = t * 0.35; shell.current.rotation.x = t * 0.2; (shell.current.material as THREE.MeshBasicMaterial).color.lerp(on ? lime : dim, 0.08); }
    if (core.current) { const s = on ? 1 + Math.sin(t * 4) * 0.06 : 0.6; core.current.scale.setScalar(THREE.MathUtils.lerp(core.current.scale.x, s, 0.1)); (core.current.material as THREE.MeshBasicMaterial).color.lerp(on ? lime : dim, 0.08); }
    if (dots.current) {
      curves.forEach((c, i) => {
        for (let k = 0; k < PER; k++) {
          const u = (t * 0.45 + k / PER + i * 0.13) % 1;
          tmp.position.copy(c.getPoint(u));
          tmp.scale.setScalar(on && !still ? 0.014 + 0.018 * Math.sin(u * Math.PI) : 0.0001);
          tmp.updateMatrix();
          dots.current!.setMatrixAt(i * PER + k, tmp.matrix);
        }
      });
      dots.current.instanceMatrix.needsUpdate = true;
    }
  });
  return (
    <group ref={group}>
      <mesh ref={shell} position={[0, 3.1, 0]}><icosahedronGeometry args={[0.55, 1]} /><meshBasicMaterial color={LIME} wireframe toneMapped={false} /></mesh>
      <mesh ref={core} position={[0, 3.1, 0]}><sphereGeometry args={[0.2, 32, 24]} /><meshBasicMaterial color={LIME} toneMapped={false} /></mesh>
      <Halo clock={clock} />
      <pointLight position={[0, 3.1, 0]} intensity={4} distance={9} color={LIME} />
      {curves.map((c, i) => <Beam key={i} curve={c} clock={clock} />)}
      <instancedMesh ref={dots} args={[undefined, undefined, targets.length * PER]}><sphereGeometry args={[1, 10, 8]} /><meshBasicMaterial color={LIME} toneMapped={false} /></instancedMesh>
    </group>
  );
}

function Beam({ curve, clock }: { curve: THREE.QuadraticBezierCurve3; clock: React.MutableRefObject<number> }) {
  const geo = useMemo(() => new THREE.TubeGeometry(curve, 40, 0.006, 6, false), [curve]);
  const mat = useRef<THREE.MeshBasicMaterial>(null);
  useFrame(() => { if (mat.current) mat.current.opacity = THREE.MathUtils.lerp(mat.current.opacity, phaseAt(clock.current) === "build" ? 0.35 : 0, 0.08); });
  return <mesh geometry={geo}><meshBasicMaterial ref={mat} color={LIME} transparent opacity={0.35} toneMapped={false} /></mesh>;
}

/** A soft glow sprite around the orb, drawn on a canvas. */
function Halo({ clock }: { clock: React.MutableRefObject<number> }) {
  const tex = useMemo(() => {
    const c = document.createElement("canvas"); c.width = c.height = 128;
    const g = c.getContext("2d")!, gr = g.createRadialGradient(64, 64, 0, 64, 64, 64);
    gr.addColorStop(0, "rgba(215,241,44,0.55)"); gr.addColorStop(0.4, "rgba(215,241,44,0.15)"); gr.addColorStop(1, "rgba(215,241,44,0)");
    g.fillStyle = gr; g.fillRect(0, 0, 128, 128);
    return new THREE.CanvasTexture(c);
  }, []);
  const mat = useRef<THREE.SpriteMaterial>(null);
  useFrame(() => { if (mat.current) mat.current.opacity = THREE.MathUtils.lerp(mat.current.opacity, phaseAt(clock.current) === "build" ? 1 : 0.1, 0.06); });
  return <sprite position={[0, 3.1, 0]} scale={[2.6, 2.6, 1]}><spriteMaterial ref={mat} map={tex} transparent depthWrite={false} toneMapped={false} /></sprite>;
}

/** Under the developer whose code is broken: a hexagon ring that pulses red during DEBUG and turns lime when fixed. */
function StatusRing({ clock }: { clock: React.MutableRefObject<number> }) {
  const mat = useRef<THREE.MeshBasicMaterial>(null), mesh = useRef<THREE.Mesh>(null);
  const red = useMemo(() => new THREE.Color(RED), []), lime = useMemo(() => new THREE.Color(LIME), []);
  useFrame(() => {
    const t = clock.current, ph = phaseAt(t);
    if (!mat.current || !mesh.current) return;
    mat.current.color.lerp(ph === "fixed" ? lime : red, 0.15);
    mat.current.opacity = THREE.MathUtils.lerp(mat.current.opacity, ph === "build" ? 0 : ph === "debug" ? 0.55 + 0.35 * Math.sin(t * 6) : 0.8, 0.12);
    mesh.current.rotation.z = Math.PI / 6;
  });
  return <mesh ref={mesh} rotation={[-Math.PI / 2, 0, 0]} position={[0, 0.03, 0.2]}><ringGeometry args={[1.05, 1.22, 6]} /><meshBasicMaterial ref={mat} color={RED} transparent opacity={0} toneMapped={false} side={THREE.DoubleSide} /></mesh>;
}

/** The floor: a honeycomb of hexagonal tiles (the HexaIQ mark), gently breathing. */
function HexFloor({ still, clock }: { still: boolean; clock: React.MutableRefObject<number> }) {
  const ref = useRef<THREE.InstancedMesh>(null);
  const cells = useMemo(() => {
    const out: [number, number, number][] = [], R = 0.62, w = Math.sqrt(3) * R;
    for (let q = -6; q <= 6; q++) for (let r = -5; r <= 5; r++) {
      const x = w * (q + r / 2), z = 1.5 * R * r;
      if (Math.hypot(x, z) < 6.4) out.push([x, z, Math.random()]);
    }
    return out;
  }, []);
  const tmp = useMemo(() => new THREE.Object3D(), []);
  useEffect(() => {
    const c = new THREE.Color();
    cells.forEach(([x, z, r], i) => { c.set(r > 0.92 ? BLUE : r > 0.55 ? "#1b2f9a" : "#14257f"); ref.current!.setColorAt(i, c); });
    ref.current!.instanceColor!.needsUpdate = true;
  }, [cells]);
  useFrame(() => {
    const t = clock.current;
    cells.forEach(([x, z, r], i) => {
      const d = Math.hypot(x, z);
      tmp.position.set(x, (still ? 0 : Math.sin(t * 0.9 - d * 0.7 + r * 2) * 0.05) - d * 0.05, z);
      tmp.updateMatrix();
      ref.current!.setMatrixAt(i, tmp.matrix);
    });
    ref.current!.instanceMatrix.needsUpdate = true;
  });
  return (
    <instancedMesh ref={ref} args={[undefined, undefined, cells.length]} position={[0, -0.12, 0]}>
      <cylinderGeometry args={[0.55, 0.55, 0.2, 6]} />
      <meshStandardMaterial roughness={0.45} metalness={0.25} />
    </instancedMesh>
  );
}

function Rig({ still }: { still: boolean }) {
  const { camera, pointer } = useThree();
  useFrame((s) => {
    const t = still ? 0 : s.clock.elapsedTime;
    const a = Math.sin(t * 0.08) * 0.35 + pointer.x * 0.15;
    camera.position.set(Math.sin(a) * 9.4, 4.9 + pointer.y * 0.4, Math.cos(a) * 9.4);
    camera.lookAt(0, 1.2, 0);
  });
  return null;
}

function Clock({ clock, still, onPhase }: { clock: React.MutableRefObject<number>; still: boolean; onPhase?: (p: Phase) => void }) {
  const last = useRef<Phase | null>(null);
  useFrame((s) => {
    clock.current = still ? 3 : s.clock.elapsedTime;
    const p = phaseAt(clock.current);
    if (p !== last.current) { last.current = p; onPhase?.(p); }
  });
  return null;
}

const DEVS = [
  { position: [-2.3, 0, 0.6], rotation: 0.55, shirt: BLUE, skin: "#c68642", hair: "#1b1410", seed: 0 },
  { position: [1.8, 0, 1.2], rotation: -0.6, shirt: PAPER, skin: "#f1c7a5", hair: "#3b2416", seed: 3, hero: true },
  { position: [0, 0, -2.3], rotation: 0, shirt: SOFT, skin: "#8d5524", hair: "#0e0a08", seed: 6 },
  { position: [-0.2, 0, 2.6], rotation: Math.PI + 0.15, shirt: "#e8edf9", skin: "#e0ac69", hair: "#2a1a10", seed: 8 },
] as const;

export default function HeroScene({ onPhase }: { onPhase?: (p: Phase) => void }) {
  const [still, setStill] = useState(false);
  const [small, setSmall] = useState(false);
  const clock = useRef(0);
  useEffect(() => {
    const m = window.matchMedia("(prefers-reduced-motion: reduce)");
    setStill(m.matches); setSmall(window.innerWidth < 720);
    const f = () => setStill(m.matches);
    m.addEventListener("change", f);
    return () => m.removeEventListener("change", f);
  }, []);
  const devs = small ? DEVS.slice(0, 3) : DEVS;
  const targets = useMemo(() => devs.map((d) => {
    const v = new THREE.Vector3(0, 1.15, -0.1).applyAxisAngle(new THREE.Vector3(0, 1, 0), d.rotation);
    return v.add(new THREE.Vector3(...(d.position as unknown as [number, number, number])));
  }), [devs]);
  return (
    <Canvas dpr={[1, 1.75]} camera={{ position: [0, 4.6, 8.6], fov: 36 }} frameloop={still ? "demand" : "always"} gl={{ antialias: true, alpha: true }}
      aria-hidden="true" style={{ touchAction: "pan-y" }}>
      <fog attach="fog" args={[DEEP, 9, 19]} />
      <ambientLight intensity={0.55} color="#8fa0ff" />
      <directionalLight position={[4, 8, 5]} intensity={1.4} color="#ffffff" />
      <directionalLight position={[-6, 3, -4]} intensity={0.6} color={BLUE} />
      <Clock clock={clock} still={still} onPhase={onPhase} />
      <Rig still={still} />
      <HexFloor still={still} clock={clock} />
      {devs.map((d) => <Developer key={d.seed} {...(d as any)} still={still} clock={clock} />)}
      <AIOrb targets={targets} still={still} clock={clock} />
    </Canvas>
  );
}
