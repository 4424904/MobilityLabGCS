// EVE v0.5.1 디지털 휴먼 시안 렌더러 (three.js 실시간 렌더 — EVE 에 그대로 들어갈 렌더 경로)
import * as THREE from "three";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
import { RoomEnvironment } from "three/addons/environments/RoomEnvironment.js";
import { EffectComposer } from "three/addons/postprocessing/EffectComposer.js";
import { RenderPass } from "three/addons/postprocessing/RenderPass.js";
import { UnrealBloomPass } from "three/addons/postprocessing/UnrealBloomPass.js";
import { OutputPass } from "three/addons/postprocessing/OutputPass.js";
// --- 렌더 모드 공통 유니폼: Digital Human(0) ↔ Red Hologram(1) ---
const HOLO = { uHolo: { value: 0 }, uAlert: { value: 0 }, uTime: { value: 0 }, uHoloColor: { value: new THREE.Color(1.0, 0.13, 0.16) } };
function holoPatch(sh, kind) {
  Object.assign(sh.uniforms, HOLO);
  sh.fragmentShader = sh.fragmentShader.replace("#include <common>", `#include <common>
    uniform float uHolo; uniform float uAlert; uniform float uTime; uniform vec3 uHoloColor;`)
    .replace("#include <opaque_fragment>", `
    if (uHolo > 0.001) {
      vec3 vdir = normalize(vViewPosition);
      float ndv = abs(dot(normalize(normal), vdir));
      float fres = pow(1.0 - ndv, 2.6);
      float lum = dot(outgoingLight, vec3(0.30, 0.55, 0.15));
      float k = ${kind === "eye" ? "0.55" : kind === "hair" ? "0.8" : kind === "cloth" ? "0.55" : "1.0"};
      // 형태(명암)는 유지하고 색만 적색 단색으로 — 눈·입술·눈썹이 그대로 읽히도록
      lum = ${kind === "hair" ? "min(lum, 0.22)" : "lum"};
      vec3 holo = uHoloColor * (0.02 + pow(lum, 1.15) * 0.95) * k;
      holo += uHoloColor * fres * (0.35 + 0.8 * uAlert) * k;
      holo += vec3(1.0, 0.45, 0.42) * pow(fres, 4.0) * (0.12 + 0.4 * uAlert);
      float scan = 0.88 + 0.12 * sin(gl_FragCoord.y * 1.9 + uTime * 2.0);
      float band = 1.0 + 0.10 * smoothstep(0.98, 1.0, sin(gl_FragCoord.y * 0.012 - uTime * 1.3));
      holo *= scan * band * (1.0 + 0.35 * uAlert);
      outgoingLight = mix(outgoingLight, holo, uHolo);
    }
    #include <opaque_fragment>`);
}
function withHolo(m, kind) {
  const prev = m.onBeforeCompile;
  m.onBeforeCompile = (sh, r) => { if (prev) prev.call(m, sh, r); holoPatch(sh, kind); };
  m.customProgramCacheKey = () => "holo-" + kind + (prev ? prev.toString().length : 0);
  return m;
}

const W = window.innerWidth, H = window.innerHeight;
const renderer = new THREE.WebGLRenderer({ antialias: true, preserveDrawingBuffer: true, alpha: false });
renderer.setPixelRatio(1); renderer.setSize(W, H);
renderer.toneMapping = THREE.AgXToneMapping; renderer.toneMappingExposure = 1.0;
renderer.outputColorSpace = THREE.SRGBColorSpace;
renderer.shadowMap.enabled = true; renderer.shadowMap.type = THREE.PCFSoftShadowMap;
document.body.appendChild(renderer.domElement);
const scene = new THREE.Scene();
const pmrem = new THREE.PMREMGenerator(renderer);
const envTex = pmrem.fromScene(new RoomEnvironment(), 0.04).texture;
scene.environment = envTex; scene.environmentIntensity = 0.55;
const camera = new THREE.PerspectiveCamera(22, W / H, 0.05, 20);

// 배경: 짙은 그래파이트 그라디언트 (캔버스 텍스처)
function makeBg(holo) {
  const c = document.createElement("canvas"); c.width = 512; c.height = 640; const x = c.getContext("2d");
  const g = x.createRadialGradient(256, 250, 10, 256, 300, 520);
  g.addColorStop(0, holo ? "#2a0a0d" : "#2b2c30"); g.addColorStop(0.55, holo ? "#0b0304" : "#131417"); g.addColorStop(1, "#050506");
  x.fillStyle = g; x.fillRect(0, 0, 512, 640);
  const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; return t;
}
const BG = { human: makeBg(false), holo: makeBg(true) };
scene.background = BG.human;

// 조명: 뷰티 조명 (부드러운 키 + 넓은 필 + 머리 윤곽광)
const key = new THREE.DirectionalLight(0xfff0e4, 3.0); key.position.set(-0.55, 0.75, 1.4);
key.castShadow = true; key.shadow.mapSize.set(2048, 2048); key.shadow.radius = 6; key.shadow.bias = -0.0004; key.shadow.normalBias = 0.002;
Object.assign(key.shadow.camera, { left: -0.3, right: 0.3, top: 0.3, bottom: -0.4, near: 0.1, far: 4 });
const fill = new THREE.DirectionalLight(0xdfe8ff, 0.7); fill.position.set(0.9, 0.1, 1.0);
const rimL = new THREE.DirectionalLight(0xffe0d0, 1.6); rimL.position.set(-1.2, 0.6, -0.9);
const rimR = new THREE.DirectionalLight(0xff3040, 0.0); rimR.position.set(1.2, 0.4, -0.8);
const under = new THREE.DirectionalLight(0xffeee6, 0.35); under.position.set(0, -1, 0.9);
scene.add(key, fill, rimL, rimR, under);
const rig = new THREE.Group(); scene.add(rig);

const SSS = `
uniform vec3 uSssColor; uniform float uSss;
`;
function skinMaterial(opts) {
  const m = new THREE.MeshPhysicalMaterial({
    color: opts.color ?? 0xf0c8b0, roughness: opts.roughness ?? 0.62, metalness: 0,
    sheen: 0.12, sheenRoughness: 0.7, sheenColor: new THREE.Color(0xffe6dc),
    specularIntensity: 0.42, clearcoat: 0.0,
    map: opts.map || null, normalMap: opts.normalMap || null, roughnessMap: opts.roughMap || null,
  });
  if (opts.normalMap) m.normalScale = new THREE.Vector2(opts.nScale ?? 0.6, opts.nScale ?? 0.6);
  m.onBeforeCompile = (sh) => {
    sh.uniforms.uSssColor = { value: new THREE.Color(0.85, 0.28, 0.18) };
    sh.uniforms.uSss = { value: opts.sss ?? 0.55 };
    sh.fragmentShader = SSS + sh.fragmentShader.replace("#include <lights_fragment_end>", `#include <lights_fragment_end>
    // 피부 아래 산란 근사: 빛 경계(명암선)를 붉고 부드럽게 넘김
    #if NUM_DIR_LIGHTS > 0
    for (int i = 0; i < NUM_DIR_LIGHTS; i++) {
      vec3 L = directionalLights[i].direction;
      float nl = dot(normal, L);
      float wrap = max(0., (nl + 0.45) / 1.45) - max(0., nl);
      reflectedLight.directDiffuse += uSss * wrap * directionalLights[i].color * uSssColor * diffuseColor.rgb;
    }
    #endif`);
  };
  return m;
}

let face = null, meshes = {}, extra = [];
const loader = new GLTFLoader();
async function loadGLB(url) { return new Promise((ok, no) => loader.load(url, ok, undefined, no)); }
const texLoader = new THREE.TextureLoader();
function tex(url, srgb) { const t = texLoader.load(url); t.colorSpace = srgb ? THREE.SRGBColorSpace : THREE.NoColorSpace; t.anisotropy = 8; t.flipY = false; return t; }

window.setup = async function (o) {
  for (const m of [...Object.values(meshes), ...extra]) rig.remove(m);
  meshes = {}; extra = [];
  const g = await loadGLB(o.face);
  const src = g.scene.getObjectByProperty("type", "Mesh");
  const geo = src.geometry; const groups = src.userData.groups || g.parser.json.meshes[0].extras.groups;
  geo.clearGroups();
  const mats = {};
  const T = o.tex || {};
  const skin = skinMaterial({ map: T.albedo && tex(T.albedo, true), normalMap: T.normal && tex(T.normal, false),
    roughMap: T.rough && tex(T.rough, false), color: T.albedo ? 0xffffff : 0xe8c0a8, sss: o.sss });
  mats[0] = skin; mats[1] = new THREE.MeshStandardMaterial({ color: new THREE.Color().setRGB(0.05, 0.04, 0.035, THREE.SRGBColorSpace), roughness: 0.8 });
  mats[2] = new THREE.MeshStandardMaterial({ color: 0x5a1f22, roughness: 0.6 });
  mats[3] = new THREE.MeshStandardMaterial({ color: 0xc46a6e, roughness: 0.45 });
  mats[4] = new THREE.MeshPhysicalMaterial({ color: 0xece6da, roughness: 0.28, clearcoat: 0.3 });
  mats[5] = eyeMaterial();
  mats[6] = irisMaterial(o.iris || [0.20, 0.11, 0.06]);
  mats[9] = new THREE.MeshPhysicalMaterial({ color: 0xb06a62, roughness: 0.25, clearcoat: .6 });
  mats[8] = lashMaterial();
  for (const k in mats) withHolo(mats[k], k == 5 || k == 6 ? "eye" : k == 8 ? "hair" : "skin");
  const matArr = []; const slot = {};
  for (const [p, start, count] of groups) {
    if (!(p in slot)) { slot[p] = matArr.length; matArr.push(mats[p] || skin); }
    geo.addGroup(start, count, slot[p]);
  }
  face = new THREE.Mesh(geo, matArr);
  face.morphTargetInfluences = src.morphTargetInfluences; face.morphTargetDictionary = src.morphTargetDictionary;
  face.castShadow = true; face.receiveShadow = true;
  rig.add(face); meshes.face = face;
  for (const url of (o.extra || [])) {
    const e = await loadGLB(url.url);
    e.scene.traverse((m) => { if (m.isMesh) { m.castShadow = true; m.receiveShadow = true;
      if (url.kind === "hair") m.material = withHolo(hairMaterial(url), "hair");
      if (url.kind === "outfit") m.material = withHolo(outfitMaterial(url), "cloth"); } });
    rig.add(e.scene); extra.push(e.scene);
  }
  return Object.keys(face.morphTargetDictionary || {});
};

function eyeMaterial() {
  // 각막(투명 껍질): 색 없이 반사광만 더함
  return new THREE.MeshPhysicalMaterial({ color: 0x000000, roughness: 0.04, metalness: 0, specularIntensity: 1.0,
    transparent: true, blending: THREE.AdditiveBlending, depthWrite: false, envMapIntensity: 0.0 });
}
function irisMaterial(c) {
  // 안구: 흰자 + 홍채 + 동공 (발광 없음)
  const m = new THREE.MeshPhysicalMaterial({ color: new THREE.Color(...c), roughness: 0.55, envMapIntensity: 0.15 });
  m.onBeforeCompile = (sh) => {
    sh.vertexShader = sh.vertexShader.replace("#include <common>", "#include <common>\nattribute vec2 _eyep; varying vec2 vEP;")
      .replace("#include <begin_vertex>", "#include <begin_vertex>\nvEP=_eyep;");
    sh.fragmentShader = sh.fragmentShader.replace("#include <common>", `#include <common>
      varying vec2 vEP;
      float h1(float n){return fract(sin(n)*43758.5453);}
      float vn(float x){float i=floor(x),f=fract(x);return mix(h1(i),h1(i+1.),f*f*(3.-2.*f));}`)
      .replace("#include <color_fragment>", `#include <color_fragment>
      float R = length(vEP) / 0.53; float a = atan(vEP.y, vEP.x);   // 1 = 홍채 가장자리
      float fib = vn(a*42.+R*4.)*.55 + vn(a*97.+1.3)*.45;
      vec3 base = diffuseColor.rgb;
      vec3 iris = mix(base*0.4, base*1.25, fib);
      iris = mix(iris, base*1.5*vec3(1.08,.95,.7), smoothstep(.62,.40,R)*.4);
      iris *= mix(1., .28, smoothstep(.72, 1.0, R));
      iris = mix(iris, vec3(.006), smoothstep(.50, .43, R));           // 동공
      vec3 sclera = vec3(.72,.66,.62) * mix(1., .72, smoothstep(1.1, 1.9, R));
      float limb = smoothstep(0.95, 1.1, R);
      vec3 ec = mix(iris, sclera, limb);
      ec *= mix(1., .45, smoothstep(.15, .75, vEP.y));          // 위 눈꺼풀 그림자
      ec *= mix(1., .7, smoothstep(.55, .95, abs(vEP.x)));     // 눈 양끝 어둡게
      diffuseColor.rgb = ec;`);
  };
  return m;
}
function lashMaterial() {
  const m = new THREE.MeshStandardMaterial({ color: 0x050403, roughness: 0.55, side: THREE.DoubleSide, alphaTest: 0.3, alphaToCoverage: true, transparent: false });
  m.onBeforeCompile = (sh) => {
    sh.vertexShader = sh.vertexShader.replace("#include <common>", "#include <common>\nattribute vec2 _eyep; varying vec2 vEP;")
      .replace("#include <begin_vertex>", "#include <begin_vertex>\nvEP=_eyep;");
    sh.fragmentShader = sh.fragmentShader.replace("#include <common>", `#include <common>
      varying vec2 vEP; float hh(float n){return fract(sin(n*12.9898)*43758.5453);}`)
      .replace("#include <alphatest_fragment>", `
      float upper = step(5., vEP.x); float u = fract(vEP.x/10.)*10. ; u = vEP.x - upper*10.;
      float N = mix(70., 95., upper); float id = floor(u*N); float f = fract(u*N);
      float t = vEP.y;
      float len = upper > .5 ? mix(.55, 1.0, hh(id+31.)) : mix(.05, .16, hh(id)) * step(.6, hh(id*1.7));
      float off = (hh(id*3.1)-.5)*.5 + t*t*(hh(id*7.)-.5)*.9;
      float w = mix(upper>.5 ? .5 : .22, .12, t/max(len,.01));
      float strand = smoothstep(w, w*.4, abs(f-.5-off*.3)) * step(t, len) * step(.03, t);
      diffuseColor.a = strand * (upper < .5 ? 0.0 : 1.0);
      if (diffuseColor.a < .35) discard;`);
  };
  return m;
}
const hairAtlas = tex("hair_atlas.png", true);
function hairMaterial(o) {
  const m = new THREE.MeshPhysicalMaterial({ color: new THREE.Color().setRGB(...(o.color || [0.022, 0.018, 0.016]), THREE.SRGBColorSpace),
    map: hairAtlas, alphaTest: 0.42, alphaToCoverage: true, side: THREE.DoubleSide, roughness: 0.55,
    anisotropy: 0.6, anisotropyRotation: Math.PI / 2, specularIntensity: 0.32, sheen: 0.0, envMapIntensity: 0.12 });
  m.onBeforeCompile = (sh) => {
    sh.vertexShader = sh.vertexShader.replace("#include <common>", "#include <common>\nattribute float _ao; varying float vAO;")
      .replace("#include <begin_vertex>", "#include <begin_vertex>\nvAO=_ao;");
    sh.fragmentShader = sh.fragmentShader.replace("#include <common>", "#include <common>\nvarying float vAO;")
      .replace("#include <color_fragment>", "#include <color_fragment>\n diffuseColor.rgb *= mix(0.45, 1.1, smoothstep(0.0, 0.35, vAO));")
      .replace("#include <opaque_fragment>", "outgoingLight *= mix(0.4, 1.0, smoothstep(0.0, 0.3, vAO));\n#include <opaque_fragment>");
  };
  return m;
}
function outfitMaterial(o) {
  const m = new THREE.MeshPhysicalMaterial({ color: new THREE.Color().setRGB(...(o.color || [0.012, 0.012, 0.014]), THREE.SRGBColorSpace),
    roughness: o.roughness ?? 0.85, sheen: o.sheen ?? 0.5, sheenRoughness: 0.5, sheenColor: new THREE.Color(0x1a1a20), envMapIntensity: 0.5, side: THREE.DoubleSide,
    clearcoat: o.clearcoat ?? 0, clearcoatRoughness: 0.35 });
  const rib = o.rib ?? 1;
  m.onBeforeCompile = (sh) => {
    sh.vertexShader = sh.vertexShader.replace("#include <common>", "#include <common>\nvarying vec3 vObj;")
      .replace("#include <begin_vertex>", "#include <begin_vertex>\nvObj=position;");
    sh.fragmentShader = sh.fragmentShader.replace("#include <common>", "#include <common>\nvarying vec3 vObj;")
      .replace("#include <normal_fragment_maps>", `#include <normal_fragment_maps>
      // 니트 골지: 세로 골 (몸 둘레 각도 기준)
      float ang = atan(vObj.x, vObj.z + 0.01);
      float rb = sin(ang * ${(260 * rib).toFixed(1)} + vObj.y * 3.0);
      vec3 tx = normalize(cross(vec3(0.,1.,0.), normal) + 1e-5);
      normal = normalize(normal + tx * rb * ${(0.18 * rib).toFixed(3)});`);
  };
  return m;
}
window.pose = function (o) {
  // o: { yaw (deg), pitch, morph:{name:w}, holo:0..1 }
  const d = face.morphTargetDictionary;
  if (face.morphTargetInfluences) face.morphTargetInfluences.fill(0);
  for (const [k, w] of Object.entries(o.morph || {})) if (d && k in d) face.morphTargetInfluences[d[k]] = w;
  for (const e of extra) e.traverse((m) => { if (m.isMesh && m.morphTargetDictionary) { m.morphTargetInfluences.fill(0); for (const [k, w] of Object.entries(o.morph || {})) if (k in m.morphTargetDictionary) m.morphTargetInfluences[m.morphTargetDictionary[k]] = w; } });
  rig.rotation.set(THREE.MathUtils.degToRad(o.pitch || 0), THREE.MathUtils.degToRad(o.yaw || 0), 0);
  const fr = Object.assign({ y: 0.0, h: 0.42, z: 0 }, o.frame || {});
  const dist = fr.h / (2 * Math.tan(THREE.MathUtils.degToRad(camera.fov / 2)));
  camera.position.set(o.camx || 0, fr.y + (o.camy || 0), dist + fr.z); camera.lookAt(0, fr.y, 0);
  const h = o.holo || 0; HOLO.uHolo.value = h; HOLO.uAlert.value = o.alert || 0; HOLO.uTime.value = o.time || 1.3;
  scene.background = h > 0.5 ? BG.holo : BG.human;
  bloom.strength = h * (0.32 + 0.45 * (o.alert || 0)); bloom.threshold = 0.42; bloom.radius = 0.35;
  scene.environmentIntensity = h > 0.5 ? 0.25 : 0.55;
  composer.render();
  return true;
};
const composer = new EffectComposer(renderer);
composer.addPass(new RenderPass(scene, camera));
const bloom = new UnrealBloomPass(new THREE.Vector2(W, H), 0.0, 0.55, 0.18); composer.addPass(bloom);
composer.addPass(new OutputPass());
window.snap = () => renderer.domElement.toDataURL("image/jpeg", 0.93);
window.THREE = THREE; window.rig = rig; window.scene = scene; window.lights = { key, fill, rimL, rimR, under }; window.renderer = renderer;
window.ready = true;
