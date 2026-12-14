import { useEffect, useMemo, useRef, type RefObject } from "react";
import { Canvas, useFrame, useThree } from "@react-three/fiber";
import { Environment } from "@react-three/drei/core/Environment.js";
import { Lightformer } from "@react-three/drei/core/Lightformer.js";
import { BackSide, Group, MathUtils, TorusGeometry } from "three";

export interface RingScrollState {
  progress: number;
}

interface Props {
  running: boolean;
  aim: { x: number; y: number };
  scrollState?: RefObject<RingScrollState> | undefined;
  onFrame: () => void;
  onFallback: () => void;
}

// A continuous ring with a rolling groove. Periodic harmonics match at the
// seams in both directions. The same indexed vertices stay on the GPU.
function liquidRing() {
  const radial = 72;
  const tubular = 176;
  const geometry = new TorusGeometry(1.32, 0.48, radial, tubular);
  const position = geometry.getAttribute("position");
  for (let j = 0; j <= radial; j++) {
    const v = (2 * Math.PI * j) / radial;
    for (let i = 0; i <= tubular; i++) {
      const u = (2 * Math.PI * i) / tubular;
      const roll = v + u + 0.33 * Math.sin(2 * u);
      const thickness =
        0.45 +
        0.04 * Math.cos(3 * roll) +
        0.02 * Math.sin(2 * roll) +
        0.04 * Math.sin(2 * u - 0.45);
      const radius = 1.37 + thickness * Math.cos(v) + 0.026 * Math.cos(3 * u);
      position.setXYZ(
        j * (tubular + 1) + i,
        radius * Math.cos(u),
        radius * Math.sin(u),
        thickness * Math.sin(v) + 0.065 * Math.sin(2 * u + 0.35),
      );
    }
  }
  // Central differences keep reflections continuous across both UV seams.
  const normal = geometry.getAttribute("normal");
  const point = (i: number, j: number) =>
    ((j + radial) % radial) * (tubular + 1) + ((i + tubular) % tubular);
  for (let j = 0; j <= radial; j++)
    for (let i = 0; i <= tubular; i++) {
      const a = point(i + 1, j),
        b = point(i - 1, j),
        c = point(i, j + 1),
        d = point(i, j - 1);
      const x = position.getX(a) - position.getX(b),
        y = position.getY(a) - position.getY(b),
        z = position.getZ(a) - position.getZ(b);
      const s = position.getX(c) - position.getX(d),
        t = position.getY(c) - position.getY(d),
        r = position.getZ(c) - position.getZ(d);
      normal.setXYZ(j * (tubular + 1) + i, y * r - z * t, z * s - x * r, x * t - y * s);
    }
  geometry.normalizeNormals();
  return geometry;
}

// Render a local light tent once. No HDR downloads, remote presets or live
// refraction passes. The black spaces between the panels define the metal.
function Studio() {
  return (
    <Environment resolution={128} frames={1}>
      <mesh scale={18}>
        <sphereGeometry args={[1, 24, 16]} />
        <meshBasicMaterial color="#252525" side={BackSide} />
      </mesh>
      <Lightformer intensity={3.1} position={[-2, 5, 1]} scale={[9, 4, 1]} />
      <Lightformer intensity={1.35} position={[-5, 0, -2]} scale={[3, 8, 1]} />
      <Lightformer intensity={2} position={[-4, 2, 4]} scale={[1, 8, 1]} />
      <Lightformer intensity={0.68} position={[3, 0, 5]} scale={[4, 8, 1]} />
      <Lightformer intensity={4.6} position={[6, 1, -2]} scale={[1.6, 10, 1]} />
      <Lightformer intensity={2.8} position={[0, -1, -5]} scale={[11, 4, 1]} />
      <Lightformer intensity={0.94} position={[-1, -5, 1]} scale={[8, 3, 1]} />
      <Lightformer intensity={2.2} position={[0, -3, 4]} scale={[10, 0.38, 1]} />
    </Environment>
  );
}

function Sculpture({ aim, scrollState, onFrame, onFallback, running }: Props) {
  const group = useRef<Group>(null);
  const mesh = useRef<Group>(null);
  const geometry = useMemo(liquidRing, []);
  const time = useRef(0);
  const frames = useRef(0);
  const slow = useRef(0);
  const gl = useThree((s) => s.gl);
  const camera = useThree((s) => s.camera);
  useEffect(() => {
    const canvas = gl.domElement;
    canvas.addEventListener("webglcontextlost", onFallback);
    return () => canvas.removeEventListener("webglcontextlost", onFallback);
  }, [gl, onFallback]);
  useFrame((_, delta) => {
    const outer = group.current,
      inner = mesh.current;
    if (!outer || !inner || !running) return;
    const dt = Math.min(delta, 0.055);
    time.current += dt;
    const elapsed = time.current;
    const p = MathUtils.clamp(scrollState?.current?.progress ?? 0, 0, 1);
    const targetRotX = -0.94 + p * 0.72 + 0.075 * Math.sin(0.41 * elapsed) - aim.y * 0.22;
    const targetRotY = aim.x * 0.44 + p * Math.PI * 1.1 + 0.12 * Math.sin(0.56 * elapsed);
    const targetRotZ = 0.43 - p * 0.34;
    const targetScale = 1 + p * 0.22 - Math.max(0, p - 0.65) * 0.75;
    const targetCamZ = 12 - p * 2.1 + Math.max(0, p - 0.68) * 4.8;

    outer.rotation.x = MathUtils.damp(outer.rotation.x, targetRotX, 5.5, dt);
    outer.rotation.y = MathUtils.damp(outer.rotation.y, targetRotY, 5.5, dt);
    outer.rotation.z = MathUtils.damp(outer.rotation.z, targetRotZ, 5.5, dt);
    outer.position.y = 0.048 * Math.sin(0.65 * elapsed) - p * 0.12;
    const nextScale = MathUtils.damp(outer.scale.x, targetScale, 5.5, dt);
    outer.scale.setScalar(nextScale);
    camera.position.z = MathUtils.damp(camera.position.z, targetCamZ, 5.5, dt);
    inner.rotation.z = elapsed * 0.14;
    if (++frames.current === 2) onFrame();
    // Ignore shader warmup and isolated stalls. Stop entirely on sustained
    // single-digit frame rates instead of draining the battery for a logo.
    if (frames.current > 18) {
      slow.current = delta > 0.11 ? slow.current + 1 : 0;
      if (slow.current === 18) onFallback();
    }
  });
  return (
    <>
      <Studio />
      <group ref={group} rotation={[-0.94, 0, 0.43, "ZXY"]}>
        <group ref={mesh}>
          <mesh geometry={geometry}>
            <meshPhysicalMaterial
              color="#f9f9f9"
              metalness={1}
              roughness={0.115}
              clearcoat={0.22}
              clearcoatRoughness={0.15}
            />
          </mesh>
        </group>
      </group>
    </>
  );
}

export default function Ring(props: Props) {
  return (
    <Canvas
      dpr={[1, 1.5]}
      frameloop={props.running ? "always" : "demand"}
      camera={{ position: [0, 0, 12], fov: 18.6 }}
      gl={{ alpha: true, antialias: true, powerPreference: "low-power" }}
    >
      <Sculpture {...props} />
    </Canvas>
  );
}
