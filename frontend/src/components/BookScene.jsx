import { useEffect, useMemo, useRef } from "react";
import { Canvas, useFrame, useThree } from "@react-three/fiber";
import { RoundedBox } from "@react-three/drei";
import * as THREE from "three";

/* ------------------------------------------------------------------ */
/*  Dimensions                                                         */
/* ------------------------------------------------------------------ */
const W = 1.5; // page width
const H = 2.0; // page height
const T = 0.05; // cover thickness
const S = 0.34; // thickness of the two static page blocks combined
const N = 9; // individually animated pages
const GAP = 0.007; // spacing between animated pages
const SEG = 14; // page bend resolution
const PW = W - 0.06;
const PH = H - 0.1;
const FRONT_CLOSED_Z = S / 2 + N * GAP + 0.006 + T / 2;
const BACK_Z = -S / 2 - T / 2;
const SPINE_DEPTH = S + N * GAP + 0.006 + 2 * T;
const SPINE_Z = (N * GAP + 0.006) / 2;

/* One full loop in seconds. Everything is computed from time % CYCLE, so the
   animation repeats seamlessly for as long as the overlay is mounted.
   Timeline (seconds):
     2.0-4.6   cover opens
     4.4-10.3  pages flip, one after another
     9.0-17.6  some pages lift off and float (AI "extraction"), then return
     17.0-22.1 pages flip back
     23.4-26.2 cover closes, then settles until the loop restarts        */
const CYCLE = 28;

/* ------------------------------------------------------------------ */
/*  Helpers                                                            */
/* ------------------------------------------------------------------ */
const clamp01 = (x) => Math.min(1, Math.max(0, x));
const smooth = (x) => {
  x = clamp01(x);
  return x * x * (3 - 2 * x);
};
const easeIO = (x) => {
  x = clamp01(x);
  return x < 0.5 ? 4 * x * x * x : 1 - Math.pow(-2 * x + 2, 3) / 2;
};

function rng(seed) {
  let a = seed >>> 0;
  return () => {
    a |= 0;
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

// Works on both older and newer three.js versions.
function setSRGB(tex) {
  if (THREE["SRGBColorSpace"] !== undefined) tex.colorSpace = THREE["SRGBColorSpace"];
  else if (THREE["sRGBEncoding"] !== undefined) tex.encoding = THREE["sRGBEncoding"];
}

function makeTexture(w, h, draw) {
  const c = document.createElement("canvas");
  c.width = w;
  c.height = h;
  draw(c.getContext("2d"), w, h);
  const tex = new THREE.CanvasTexture(c);
  setSRGB(tex);
  return tex;
}

function rr(ctx, x, y, w, h, r) {
  ctx.beginPath();
  ctx.moveTo(x + r, y);
  ctx.arcTo(x + w, y, x + w, y + h, r);
  ctx.arcTo(x + w, y + h, x, y + h, r);
  ctx.arcTo(x, y + h, x, y, r);
  ctx.arcTo(x, y, x + w, y, r);
  ctx.closePath();
}

function drawPage(ctx, w, h, seed, mirror) {
  const rnd = rng(seed * 101);
  ctx.save();
  if (mirror) {
    ctx.translate(w, 0);
    ctx.scale(-1, 1);
  }
  ctx.fillStyle = "#f4f0e6";
  ctx.fillRect(0, 0, w, h);
  ctx.fillStyle = "#b9b2a2";
  ctx.fillRect(w * 0.12, h * 0.1, w * (0.3 + rnd() * 0.25), h * 0.028);
  ctx.fillStyle = "#d3cdbf";
  let y = h * 0.18;
  while (y < h * 0.9) {
    const len = rnd() > 0.15 ? 0.76 : 0.3 + rnd() * 0.4;
    ctx.fillRect(w * 0.12, y, w * len, h * 0.014);
    y += h * 0.045;
    if (rnd() > 0.88) y += h * 0.04;
  }
  const g = ctx.createLinearGradient(0, 0, w * 0.14, 0); // shade near the binding
  g.addColorStop(0, "rgba(0,0,0,0.14)");
  g.addColorStop(1, "rgba(0,0,0,0)");
  ctx.fillStyle = g;
  ctx.fillRect(0, 0, w * 0.14, h);
  ctx.restore();
}

function drawEmblem(ctx, w, h) {
  ctx.clearRect(0, 0, w, h);
  const g = ctx.createLinearGradient(0, 0, w, h);
  g.addColorStop(0, "#6fb1ff");
  g.addColorStop(1, "#b58cff");
  ctx.strokeStyle = g;
  ctx.fillStyle = g;
  ctx.lineJoin = "round";
  ctx.lineCap = "round";

  ctx.globalAlpha = 0.5;
  ctx.lineWidth = 4;
  rr(ctx, 24, 24, w - 48, h - 48, 28);
  ctx.stroke();
  ctx.globalAlpha = 1;

  const dw = w * 0.38;
  const dh = dw * 1.28;
  const x = (w - dw) / 2;
  const y = h * 0.2;
  const fold = dw * 0.28;
  ctx.shadowColor = "rgba(120,150,255,0.9)";
  ctx.shadowBlur = 24;
  ctx.lineWidth = 9;
  ctx.beginPath();
  ctx.moveTo(x, y);
  ctx.lineTo(x + dw - fold, y);
  ctx.lineTo(x + dw, y + fold);
  ctx.lineTo(x + dw, y + dh);
  ctx.lineTo(x, y + dh);
  ctx.closePath();
  ctx.stroke();
  ctx.beginPath();
  ctx.moveTo(x + dw - fold, y);
  ctx.lineTo(x + dw - fold, y + fold);
  ctx.lineTo(x + dw, y + fold);
  ctx.stroke();
  ctx.lineWidth = 7;
  for (let i = 0; i < 3; i++) {
    const ly = y + dh * (0.42 + i * 0.17);
    ctx.beginPath();
    ctx.moveTo(x + dw * 0.2, ly);
    ctx.lineTo(x + dw * (i === 2 ? 0.55 : 0.8), ly);
    ctx.stroke();
  }
  // sparkle
  const cx = x + dw + 6;
  const cy = y + 4;
  const r = 30;
  ctx.beginPath();
  ctx.moveTo(cx, cy - r);
  ctx.quadraticCurveTo(cx, cy, cx + r, cy);
  ctx.quadraticCurveTo(cx, cy, cx, cy + r);
  ctx.quadraticCurveTo(cx, cy, cx - r, cy);
  ctx.quadraticCurveTo(cx, cy, cx, cy - r);
  ctx.fill();
  ctx.shadowBlur = 0;
  ctx.font = "600 34px system-ui, sans-serif";
  ctx.textAlign = "center";
  ctx.fillText("Semantiq AI", w / 2, h * 0.82);
}

function makeStripes(alongU) {
  const tex = makeTexture(64, 64, (ctx, w, h) => {
    ctx.fillStyle = "#e9e2cf";
    ctx.fillRect(0, 0, w, h);
    ctx.fillStyle = "#cdc4ad";
    for (let p = 0; p < 64; p += 4) {
      if (alongU) ctx.fillRect(p, 0, 1.6, h);
      else ctx.fillRect(0, p, w, 1.6);
    }
  });
  tex.wrapS = tex.wrapT = THREE.RepeatWrapping;
  if (alongU) tex.repeat.set(2, 1);
  else tex.repeat.set(1, 2);
  return tex;
}

function radial(size, stops) {
  return makeTexture(size, size, (ctx, w) => {
    const g = ctx.createRadialGradient(w / 2, w / 2, 0, w / 2, w / 2, w / 2);
    stops.forEach(([o, c]) => g.addColorStop(o, c));
    ctx.fillStyle = g;
    ctx.fillRect(0, 0, w, w);
  });
}

/* ------------------------------------------------------------------ */
/*  Shared resources (created once, disposed on unmount)               */
/* ------------------------------------------------------------------ */
function useBookResources() {
  const res = useMemo(() => {
    const pageTex = [1, 2, 3].map((s) => makeTexture(256, 340, (c, w, h) => drawPage(c, w, h, s, false)));
    const pageTexMirror = makeTexture(256, 340, (c, w, h) => drawPage(c, w, h, 4, true));
    const stripeU = makeStripes(true);
    const stripeV = makeStripes(false);
    const emblem = makeTexture(384, 512, drawEmblem);
    const sprite = radial(64, [
      [0, "rgba(255,255,255,1)"],
      [0.35, "rgba(255,255,255,0.55)"],
      [1, "rgba(255,255,255,0)"],
    ]);
    const glow = radial(256, [
      [0, "rgba(120,140,255,0.55)"],
      [0.5, "rgba(130,90,255,0.18)"],
      [1, "rgba(80,60,200,0)"],
    ]);
    const shadow = radial(256, [
      [0, "rgba(0,0,0,0.6)"],
      [1, "rgba(0,0,0,0)"],
    ]);

    const pageMats = pageTex.map(
      (map) =>
        new THREE.MeshStandardMaterial({
          map,
          side: THREE.DoubleSide,
          roughness: 0.9,
          emissive: new THREE.Color("#3d5bff"),
          emissiveIntensity: 0,
        })
    );
    const cream = new THREE.MeshStandardMaterial({ color: "#e9e3d3", roughness: 0.9 });
    const edgeU = new THREE.MeshStandardMaterial({ map: stripeU, roughness: 0.9 });
    const edgeV = new THREE.MeshStandardMaterial({ map: stripeV, roughness: 0.9 });
    const blockPageR = new THREE.MeshStandardMaterial({ map: pageTex[0], roughness: 0.9 });
    const blockPageL = new THREE.MeshStandardMaterial({ map: pageTexMirror, roughness: 0.9 });
    const coverMat = new THREE.MeshStandardMaterial({
      color: "#1b2a63",
      roughness: 0.42,
      metalness: 0.18,
      emissive: new THREE.Color("#0a1238"),
    });
    const spineMat = new THREE.MeshStandardMaterial({ color: "#17204a", roughness: 0.5, metalness: 0.25 });
    const bandMat = new THREE.MeshStandardMaterial({
      color: "#8fb0ff",
      roughness: 0.4,
      emissive: new THREE.Color("#4b6bff"),
      emissiveIntensity: 0.6,
    });
    const emblemMat = new THREE.MeshBasicMaterial({
      map: emblem,
      transparent: true,
      depthWrite: false,
      toneMapped: false,
    });

    const unitBox = new THREE.BoxGeometry(1, 1, 1);
    const pageGeos = Array.from({ length: N }, () => {
      const g = new THREE.PlaneGeometry(PW, PH, SEG, 1);
      g.translate(PW / 2, 0, 0); // hinge at x = 0
      return g;
    });
    const baseX = pageGeos[0].attributes.position.array.filter((_, i) => i % 3 === 0);

    // BoxGeometry face order: +x, -x, +y, -y, +z, -z
    const rightMats = [edgeU, cream, edgeV, edgeV, blockPageR, cream];
    const leftMats = [edgeU, cream, edgeV, edgeV, cream, blockPageL];

    const disposables = [
      ...pageTex, pageTexMirror, stripeU, stripeV, emblem, sprite, glow, shadow,
      ...pageMats, cream, edgeU, edgeV, blockPageR, blockPageL,
      coverMat, spineMat, bandMat, emblemMat, unitBox, ...pageGeos,
    ];

    return { pageMats, rightMats, leftMats, coverMat, spineMat, bandMat, emblemMat, unitBox, pageGeos, baseX, sprite, glow, shadow, disposables };
  }, []);

  useEffect(() => () => res.disposables.forEach((d) => d.dispose()), [res]);
  return res;
}

/* ------------------------------------------------------------------ */
/*  Orbiting AI particles + glowing ring                               */
/* ------------------------------------------------------------------ */
function OrbitRing({ radius, tilt, count, speed, seed, shared, sprite }) {
  const lineMat = useRef();
  const ptsMat = useRef();

  const data = useMemo(() => {
    const rnd = rng(seed * 7919);
    const ringArr = new Float32Array(97 * 3);
    for (let i = 0; i <= 96; i++) {
      const a = (i / 96) * Math.PI * 2;
      ringArr[i * 3] = Math.cos(a) * radius;
      ringArr[i * 3 + 1] = 0;
      ringArr[i * 3 + 2] = Math.sin(a) * radius * 0.6;
    }
    const lineGeo = new THREE.BufferGeometry();
    lineGeo.setAttribute("position", new THREE.BufferAttribute(ringArr, 3));

    const pos = new Float32Array(count * 3);
    const col = new Float32Array(count * 3);
    const a0 = new Float32Array(count);
    const rj = new Float32Array(count);
    const yj = new Float32Array(count);
    const blue = new THREE.Color("#4f8dff");
    const purple = new THREE.Color("#a276ff");
    const c = new THREE.Color();
    for (let k = 0; k < count; k++) {
      a0[k] = (k % 4) * (Math.PI / 2) + (rnd() - 0.5) * 1.1; // 4 streams per ring
      rj[k] = rnd() - 0.5;
      yj[k] = (rnd() - 0.5) * 0.5;
      c.copy(blue).lerp(purple, rnd());
      col[k * 3] = c.r;
      col[k * 3 + 1] = c.g;
      col[k * 3 + 2] = c.b;
    }
    const ptsGeo = new THREE.BufferGeometry();
    ptsGeo.setAttribute("position", new THREE.BufferAttribute(pos, 3));
    ptsGeo.setAttribute("color", new THREE.BufferAttribute(col, 3));
    return { lineGeo, ptsGeo, a0, rj, yj };
  }, [radius, count, seed]);

  useEffect(() => () => {
    data.lineGeo.dispose();
    data.ptsGeo.dispose();
  }, [data]);

  useFrame(() => {
    const { time, glow } = shared.current;
    const { ptsGeo, a0, rj, yj } = data;
    const arr = ptsGeo.attributes.position.array;
    for (let k = 0; k < count; k++) {
      const a = a0[k] + time * speed;
      const r = radius * (1 + rj[k] * 0.1);
      arr[k * 3] = Math.cos(a) * r;
      arr[k * 3 + 1] = yj[k] + Math.sin(time * 0.8 + a0[k] * 3) * 0.12;
      arr[k * 3 + 2] = Math.sin(a) * r * 0.6;
    }
    ptsGeo.attributes.position.needsUpdate = true;
    if (lineMat.current) lineMat.current.opacity = 0.14 + glow * 0.3;
    if (ptsMat.current) ptsMat.current.opacity = Math.min(1, 0.45 + glow * 0.5);
  });

  return (
    <group rotation={[0, 0, tilt]}>
      <lineLoop geometry={data.lineGeo}>
        <lineBasicMaterial ref={lineMat} color="#7b8cff" transparent opacity={0.3} blending={THREE.AdditiveBlending} depthWrite={false} />
      </lineLoop>
      <points geometry={data.ptsGeo} frustumCulled={false}>
        <pointsMaterial ref={ptsMat} map={sprite} size={0.14} sizeAttenuation vertexColors transparent depthWrite={false} blending={THREE.AdditiveBlending} />
      </points>
    </group>
  );
}

/* ------------------------------------------------------------------ */
/*  Scene                                                              */
/* ------------------------------------------------------------------ */
function Scene({ reducedMotion }) {
  const res = useBookResources();
  const { viewport, size } = useThree();

  const shared = useRef({ time: 0, glow: 0.4 });
  const rootRef = useRef();
  const bookRef = useRef();
  const offsetRef = useRef();
  const coverRef = useRef();
  const orbitRef = useRef();
  const shadowRef = useRef();
  const floorGlowRef = useRef();
  const backGlowRef = useRef();
  const pageRefs = useRef([]);
  const dirs = useRef(new Float32Array(N).fill(1));
  const prevF = useRef(new Float32Array(N));

  const compact = size.width < 460;
  const speed = reducedMotion ? 0.45 : 1;

  useFrame((_, delta) => {
    const s = shared.current;
    s.time += Math.min(delta, 0.05) * speed; // clamp so a background tab can't cause a jump
    const time = s.time;
    const t = time % CYCLE;

    const open = smooth((t - 2.0) / 2.6) * (1 - smooth((t - 23.4) / 2.8));
    const sep = smooth((t - 9.0) / 2.5) * (1 - smooth((t - 15.0) / 2.6));
    const active = smooth((t - 2.0) / 2.5) * (1 - smooth((t - 24.0) / 2.5));
    s.glow = Math.min(1.2, 0.35 + 0.4 * active + 0.45 * sep);

    // overall scale (responsive) + gentle intro
    const intro = smooth(time / 1.1);
    const base = Math.min(1, viewport.width / 6.2, viewport.height / 3.9);
    rootRef.current?.scale.setScalar(base * (0.85 + 0.15 * intro));

    // float + sway
    const book = bookRef.current;
    if (book) {
      book.position.y = Math.sin(time * 0.9) * 0.07;
      book.rotation.x = -0.28 + Math.sin(time * 0.6) * 0.03;
      book.rotation.y = 0.5 * (1 - open) + 0.12 + Math.sin(time * 0.45) * 0.12;
    }
    // keep the visual centre of the book at the origin as it opens
    if (offsetRef.current) offsetRef.current.position.x = (open * W) / 2;

    // front cover (carries the left page block with it)
    const cover = coverRef.current;
    if (cover) {
      cover.rotation.y = -open * Math.PI;
      cover.position.z = FRONT_CLOSED_Z + (BACK_Z - FRONT_CLOSED_Z) * smooth((open - 0.55) / 0.45);
    }

    // animated pages
    const dir = dirs.current;
    const prev = prevF.current;
    for (let i = 0; i < N; i++) {
      const fwd = easeIO((t - (4.4 + i * 0.55)) / 1.5);
      const back = easeIO((t - (17.0 + (N - 1 - i) * 0.45)) / 1.5);
      const f = fwd * (1 - back);
      const df = f - prev[i];
      if (Math.abs(df) > 1e-5) dir[i] = df > 0 ? 1 : -1;
      prev[i] = f;

      const zR = 0.004 + (N - 1 - i) * GAP; // position on the right stack
      const zL = 0.004 + i * GAP; // position on the left stack
      const z = zR + (zL - zR) * f;

      const g = pageRefs.current[i];
      if (!g) continue;
      g.position.set(
        -W / 2 - sep * (0.12 + i * 0.09),
        sep * (0.45 + i * 0.13) + Math.sin(time * 1.2 + i * 0.7) * 0.06 * sep,
        z + sep * (0.22 + i * 0.1)
      );
      g.rotation.set(sep * 0.14 * Math.sin(time * 0.9 + i), -f * Math.PI, sep * (i - 4) * 0.03);

      // bend: page trails behind while turning, plus a soft wave while floating
      const curl = -dir[i] * 0.5 * Math.sin(Math.PI * f);
      const wave = sep * 0.2 * Math.sin(time * 1.7 + i);
      const geo = res.pageGeos[i];
      const pos = geo.attributes.position;
      for (let v = 0; v < pos.count; v++) {
        const u = res.baseX[v] / PW;
        pos.setZ(v, (curl + wave) * u * u);
      }
      pos.needsUpdate = true;
      geo.computeVertexNormals();
    }
    res.pageMats.forEach((m) => (m.emissiveIntensity = sep * 0.22));

    if (orbitRef.current) orbitRef.current.rotation.y = time * 0.1;

    if (shadowRef.current) {
      shadowRef.current.scale.x = 1 + open * 0.85;
      shadowRef.current.material.opacity = 0.55 - Math.sin(time * 0.9) * 0.08;
    }
    if (floorGlowRef.current) {
      floorGlowRef.current.scale.x = 1 + open * 0.6;
      floorGlowRef.current.material.opacity = 0.2 + s.glow * 0.4;
    }
    if (backGlowRef.current) backGlowRef.current.material.opacity = 0.25 + s.glow * 0.45;
  });

  return (
    <group ref={rootRef}>
      <ambientLight intensity={0.6} />
      <directionalLight position={[3, 5, 6]} intensity={1.6} color="#ffffff" />
      <directionalLight position={[-5, 2, 3]} intensity={1.4} color="#5b8cff" />
      <directionalLight position={[5, -2, 2]} intensity={1.2} color="#a06bff" />
      <directionalLight position={[0, 3, -5]} intensity={1.0} color="#7aa2ff" />

      {/* soft aura behind the book */}
      <mesh ref={backGlowRef} position={[0, 0, -2]}>
        <planeGeometry args={[9, 9]} />
        <meshBasicMaterial map={res.glow} transparent depthWrite={false} blending={THREE.AdditiveBlending} toneMapped={false} />
      </mesh>

      {/* floor glow + shadow */}
      <mesh ref={floorGlowRef} rotation={[-Math.PI / 2, 0, 0]} position={[0, -1.72, 0]}>
        <planeGeometry args={[4.6, 3]} />
        <meshBasicMaterial map={res.glow} transparent depthWrite={false} blending={THREE.AdditiveBlending} toneMapped={false} />
      </mesh>
      <mesh ref={shadowRef} rotation={[-Math.PI / 2, 0, 0]} position={[0, -1.71, 0]}>
        <planeGeometry args={[3.6, 2.2]} />
        <meshBasicMaterial map={res.shadow} transparent depthWrite={false} />
      </mesh>

      {/* the book */}
      <group ref={bookRef}>
        <group ref={offsetRef}>
          {/* back cover */}
          <RoundedBox args={[W + 0.06, H + 0.1, T]} radius={0.018} smoothness={3} position={[0.03, 0, BACK_Z]} material={res.coverMat} />

          {/* spine + accent bands */}
          <RoundedBox args={[0.09, H + 0.1, SPINE_DEPTH]} radius={0.02} smoothness={3} position={[-W / 2 - 0.02, 0, SPINE_Z]} material={res.spineMat} />
          {[-0.62, 0.62].map((y) => (
            <mesh key={y} position={[-W / 2 - 0.066, y, SPINE_Z]} material={res.bandMat}>
              <boxGeometry args={[0.006, 0.05, SPINE_DEPTH * 0.97]} />
            </mesh>
          ))}

          {/* page block that stays on the right */}
          <mesh geometry={res.unitBox} material={res.rightMats} position={[0, 0, -S / 4]} scale={[W - 0.04, H - 0.06, S / 2]} />

          {/* individually animated pages, hinged at the spine */}
          {Array.from({ length: N }, (_, i) => (
            <group key={i} ref={(el) => (pageRefs.current[i] = el)} position={[-W / 2, 0, 0.004 + (N - 1 - i) * GAP]}>
              <mesh geometry={res.pageGeos[i]} material={res.pageMats[i % 3]} />
            </group>
          ))}

          {/* front cover, hinged at the spine; carries the left page block */}
          <group ref={coverRef} position={[-W / 2, 0, FRONT_CLOSED_Z]}>
            <group position={[(W + 0.06) / 2, 0, 0]}>
              <RoundedBox args={[W + 0.06, H + 0.1, T]} radius={0.018} smoothness={3} material={res.coverMat} />
              <mesh position={[0, 0, T / 2 + 0.003]} material={res.emblemMat}>
                <planeGeometry args={[0.95, 1.267]} />
              </mesh>
            </group>
            <mesh geometry={res.unitBox} material={res.leftMats} position={[W / 2, 0, -(T / 2 + S / 4)]} scale={[W - 0.04, H - 0.06, S / 2]} />
          </group>
        </group>
      </group>

      {/* AI processing: glowing rings and particle streams */}
      <group ref={orbitRef}>
        <OrbitRing radius={2.55} tilt={0.28} count={compact ? 40 : 70} speed={0.55} seed={1} shared={shared} sprite={res.sprite} />
        <OrbitRing radius={2.9} tilt={-0.55} count={compact ? 40 : 70} speed={-0.42} seed={2} shared={shared} sprite={res.sprite} />
        <OrbitRing radius={2.25} tilt={0.95} count={compact ? 40 : 70} speed={0.7} seed={3} shared={shared} sprite={res.sprite} />
      </group>
    </group>
  );
}

export default function BookScene({ reducedMotion = false }) {
  return (
    <Canvas
      dpr={[1, 1.75]}
      camera={{ position: [0, 0.4, 7.2], fov: 38 }}
      gl={{ antialias: true, alpha: true, powerPreference: "high-performance" }}
      onCreated={({ gl }) => gl.setClearColor(0x000000, 0)}
    >
      <Scene reducedMotion={reducedMotion} />
    </Canvas>
  );
}