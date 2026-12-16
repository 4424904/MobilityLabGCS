/* MOBILITY LAB EVE — 실시간 3D 홀로그램 아바타 (v0.5.0)
 *
 * 얼굴: ICT-FaceKit (USC ICT, MIT License) 의 실측 기반 얼굴 메시 + 44개 표정 형태(ARKit 방식 블렌드셰이프)로
 *       EVE 고유 얼굴형을 만들어 쓴다 (eve_face.glb). 머리카락·상반신·입자·광섬유는 코드로 생성.
 * 렌더링: three.js (MIT) — 인터넷 없이 동작 (vendor/three 에 포함)
 * 연동: /ws/avatar (docs/AVATAR_API.md) 의 state·emotion·intensity·envelope·visemes 를 실제 재생 시각에 맞춰 적용
 */
import * as THREE from "three";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
import { EffectComposer } from "three/addons/postprocessing/EffectComposer.js";
import { RenderPass } from "three/addons/postprocessing/RenderPass.js";
import { UnrealBloomPass } from "three/addons/postprocessing/UnrealBloomPass.js";
import { OutputPass } from "three/addons/postprocessing/OutputPass.js";

const QUALITY = {
  high: { ratio: 2.0, bloom: 1.0, hair: 3000, body: 160, dust: 700, wire: true, fps: 60 },
  balanced: { ratio: 1.0, bloom: 0.5, hair: 1800, body: 110, dust: 350, wire: true, fps: 60 },
  low: { ratio: 0.75, bloom: 0, hair: 800, body: 60, dust: 120, wire: false, fps: 30 },
};

// 감정 → 표정 형태 가중치 (기본 강도 1 기준)
const EXPRESSIONS = {
  neutral: { mouthSmile_L: 0.04, mouthSmile_R: 0.04 },
  focused: { browInnerUp_L: 0.12, browInnerUp_R: 0.12, eyeWide_L: 0.1, eyeWide_R: 0.1 },
  listening: { browInnerUp_L: 0.18, browInnerUp_R: 0.18, eyeWide_L: 0.14, eyeWide_R: 0.14, mouthSmile_L: 0.06, mouthSmile_R: 0.06 },
  thinking: { browDown_L: 0.4, browInnerUp_R: 0.32, browOuterUp_R: 0.15, eyeSquint_L: 0.26, eyeSquint_R: 0.16, mouthPress_L: 0.26, mouthPress_R: 0.16, mouthRollLower: 0.12 },
  positive: { mouthSmile_L: 0.62, mouthSmile_R: 0.58, cheekSquint_L: 0.38, cheekSquint_R: 0.34, eyeSquint_L: 0.22, eyeSquint_R: 0.2, mouthDimple_L: 0.2, mouthDimple_R: 0.2 },
  curious: { browOuterUp_L: 0.6, browOuterUp_R: 0.3, browInnerUp_L: 0.38, browInnerUp_R: 0.3, eyeWide_L: 0.32, eyeWide_R: 0.26, mouthSmile_L: 0.12 },
  concern: { browInnerUp_L: 0.7, browInnerUp_R: 0.7, browDown_L: 0.25, browDown_R: 0.25, mouthFrown_L: 0.4, mouthFrown_R: 0.4, mouthPress_L: 0.25, mouthPress_R: 0.25, eyeSquint_L: 0.1, eyeSquint_R: 0.1 },
  alert: { browDown_L: 0.6, browDown_R: 0.6, eyeSquint_L: 0.28, eyeSquint_R: 0.28, mouthPress_L: 0.35, mouthPress_R: 0.35, noseSneer_L: 0.12, noseSneer_R: 0.12, eyeWide_L: 0.08, eyeWide_R: 0.08 },
};
// 한국어 입모양 → 표정 형태
const VISEME = {
  A: { jawOpen: 0.5, mouthLowerDown_L: 0.3, mouthLowerDown_R: 0.3, mouthUpperUp_L: 0.1, mouthUpperUp_R: 0.1 },
  E: { jawOpen: 0.24, mouthStretch_L: 0.42, mouthStretch_R: 0.42, mouthSmile_L: 0.16, mouthSmile_R: 0.16, mouthLowerDown_L: 0.18, mouthLowerDown_R: 0.18 },
  I: { jawOpen: 0.12, mouthSmile_L: 0.32, mouthSmile_R: 0.32, mouthStretch_L: 0.3, mouthStretch_R: 0.3 },
  O: { jawOpen: 0.32, mouthFunnel: 0.55, mouthPucker: 0.22 },
  U: { jawOpen: 0.1, mouthPucker: 0.62, mouthFunnel: 0.3 },
  M: { mouthClose: 0.55, mouthPress_L: 0.4, mouthPress_R: 0.4, mouthRollLower: 0.15 },
  X: {},
};
const MOUTH_KEYS = [...new Set(Object.values(VISEME).flatMap((o) => Object.keys(o)))];

const rand = (a, b) => a + Math.random() * (b - a);
const clamp = (x, a, b) => Math.max(a, Math.min(b, x));
// 부드러운 잡음 (여러 주기 사인 합 — 같은 움직임 반복 방지)
function noise1(seed) {
  const f = [0.13, 0.31, 0.57, 0.97].map((x) => x * rand(0.8, 1.25));
  const p = f.map(() => rand(0, 6.28));
  const w = [0.5, 0.28, 0.14, 0.08];
  return (t) => f.reduce((s, fi, i) => s + w[i] * Math.sin(t * fi * 6.283 + p[i] + seed), 0);
}

const HOLO_VERT = /* glsl */`
#include <common>
#include <morphtarget_pars_vertex>
attribute float _part;
#ifdef HAS_EYER
attribute float _eyer;
#endif
varying vec3 vN; varying vec3 vV; varying vec3 vW; varying float vPart; varying vec3 vObj; varying vec2 vUv; varying float vEye;
void main(){
  #ifdef HAS_EYER
  vEye = _eyer;
  #else
  vEye = 0.0;
  #endif
  #include <morphinstance_vertex>
  #include <beginnormal_vertex>
  #include <morphnormal_vertex>
  #include <defaultnormal_vertex>
  #include <begin_vertex>
  #include <morphtarget_vertex>
  #include <project_vertex>
  vN = normalize(transformedNormal);
  vV = -mvPosition.xyz;
  vW = (modelMatrix * vec4(transformed, 1.0)).xyz;
  vObj = transformed;
  vPart = _part;
  vUv = uv;
}`;
// 얼굴 셰이더: 은회색 반투명 피부 + 붉은 윤곽광 + 얼굴 가장자리·목을 흐르는 붉은 광섬유 + 빛나는 홍채 + 스캔라인
const HOLO_FRAG = /* glsl */`
uniform vec3 uColor; uniform vec3 uRim; uniform vec3 uHot;
uniform float uTime, uGlow, uAlert, uReveal, uOpacity, uSpeak, uFade0, uFade1, uSkin, uFiber;
varying vec3 vN; varying vec3 vV; varying vec3 vW; varying float vPart; varying vec3 vObj; varying vec2 vUv; varying float vEye;
float hash(vec3 p){ return fract(sin(dot(p, vec3(12.9898,78.233,37.719))) * 43758.5453); }
float vnoise(vec3 p){ vec3 i=floor(p), f=fract(p); f=f*f*(3.-2.*f);
  return mix(mix(mix(hash(i),hash(i+vec3(1,0,0)),f.x),mix(hash(i+vec3(0,1,0)),hash(i+vec3(1,1,0)),f.x),f.y),
             mix(mix(hash(i+vec3(0,0,1)),hash(i+vec3(1,0,1)),f.x),mix(hash(i+vec3(0,1,1)),hash(i+vec3(1,1,1)),f.x),f.y),f.z); }
float fiberLines(vec2 uv, float n, float seed){
  float w = uv.x + 0.035 * sin(uv.y * 9.0 + seed) + 0.02 * (vnoise(vec3(uv * 6.0, seed)) - 0.5);
  float x = fract(w * n);
  float d = min(x, 1.0 - x) / (fwidth(w * n) + 1e-4);
  return 1.0 - smoothstep(0.4, 1.4, d);
}
void main(){
  vec3 n = normalize(vN); vec3 v = normalize(vV);
  float ndv = clamp(dot(n, v), 0.0, 1.0);
  float fres = pow(1.0 - ndv, 2.6);
  float h = (vW.y - uFade0) / (uFade1 - uFade0);
  float edge = uReveal * 1.25 - h - 0.15 * vnoise(vW * 38.0 + uTime * 0.6);
  if (edge < 0.0) discard;
  float edgeGlow = 1.0 - smoothstep(0.0, 0.05, edge);
  float diff = max(dot(n, normalize(vec3(0.35, 0.55, 0.9))), 0.0);
  float fill = max(dot(n, normalize(vec3(-0.6, 0.1, 0.5))), 0.0);
  float scan = 0.95 + 0.05 * sin(vW.y * 1600.0 - uTime * 6.0);
  float band = smoothstep(0.992, 1.0, sin(vW.y * 7.0 - uTime * 1.1)) * 0.6;
  vec3 skinC = mix(vec3(0.58, 0.58, 0.6), uColor * 1.2, 0.08 + 0.22 * uAlert);
  float lipz = smoothstep(0.018, 0.004, length((vUv - vec2(0.5, 0.435)) * vec2(1.0, 2.4)));
  vec3 col = skinC * (0.012 + 0.42 * pow(diff, 1.4) + 0.08 * fill) * uSkin + uColor * lipz * 0.12 * diff;
  col += uRim * fres * (0.9 + 0.8 * uAlert);
  float a = 0.5;
  if (vPart < 0.5) {
    // 눈썹: 얼굴 좌표(UV)에 그린 결 있는 눈썹 — 표정 형태를 따라 함께 움직임
    float bx = abs(vUv.x - 0.5);
    float tb = clamp((bx - 0.04) / 0.217, 0.0, 1.0);
    float by = 0.800 + 0.016 * sin(3.14159 * pow(tb, 0.8)) - 0.006 * tb;
    float th = mix(0.0105, 0.0045, tb);
    float inBrow = step(0.04, bx) * (1.0 - smoothstep(0.25, 0.262, bx));
    float dy = abs(vUv.y - by) / th;
    float strokes = 0.6 + 0.4 * smoothstep(0.2, 0.9, vnoise(vec3(bx * 900.0 + (vUv.y - by) * 300.0, (vUv.y - by) * 60.0, 3.0)));
    float brow = inBrow * (1.0 - smoothstep(0.6, 1.0, dy)) * strokes;
    col += uRim * brow * 0.32;
    // 입술: 살짝 더 붉고 윤기
    vec2 ld = (vUv - vec2(0.5, 0.437)) / vec2(0.112, 0.074);
    float lips = 1.0 - smoothstep(0.75, 1.0, length(ld));
    col = mix(col, col * 0.6 + uColor * (0.08 + 0.3 * diff) + vec3(0.35) * pow(diff, 30.0) * 0.4, lips * 0.75);
  }
  // 광섬유: 이마·관자놀이·볼 바깥·턱선·목 위로 흐르는 빛의 선 (얼굴 중앙은 깨끗하게)
  if (vPart < 1.5) {
    float side = smoothstep(0.17, 0.36, abs(vUv.x - 0.5));
    float top = smoothstep(0.74, 0.86, vUv.y) * (1.0 - smoothstep(0.9, 0.98, vUv.y)) * 0.7;
    float neck = smoothstep(0.32, 0.12, vUv.y);
    float mask = max(max(side, top), neck);
    float lines = fiberLines(vUv, 46.0, 1.7) + 0.6 * fiberLines(vUv.yx * vec2(1.0, 0.6) + 0.13, 31.0, 4.1) * neck;
    float pulse = smoothstep(0.82, 1.0, sin(vUv.y * 24.0 + uTime * (1.4 + 2.5 * uAlert) + floor(vUv.x * 46.0) * 2.3));
    float f = lines * mask * (0.35 + 1.4 * pulse) * uFiber;
    col += uHot * f * (0.8 + 1.2 * uAlert);
    if (vPart > 0.5) { col *= 0.18 + 0.6 * smoothstep(0.0, -0.08, vObj.y); }   // 두피·뒷머리는 머리카락에 가려지므로 흐리게 (목은 유지)
    else { col *= 1.0 - 0.92 * smoothstep(0.88, 0.97, vUv.y); }              // 이마 위 머리선 근처 (머리카락에 가려짐)
  }
  // 부위: 6 홍채, 5 흰자, 4 치아, 3 잇몸·혀, 2 입·눈 안쪽, 8 속눈썹
  if (vPart > 5.5 && vPart < 6.5) {
    // 홍채: 가운데 어두운 동공, 붉게 빛나는 홍채 결, 바깥 어두운 테두리
    float r = vEye;
    float ang = atan(vObj.y - 0.0346, abs(vObj.x) - 0.0295);
    float fib = 0.75 + 0.25 * sin(ang * 38.0 + r * 9.0) * sin(ang * 13.0 - uTime * 0.4);
    float iris = smoothstep(0.15, 0.19, r) * (1.0 - smoothstep(0.38, 0.43, r));
    float pupilEdge = smoothstep(0.13, 0.17, r) * (1.0 - smoothstep(0.17, 0.24, r));
    float limbus = smoothstep(0.36, 0.42, r) * (1.0 - smoothstep(0.42, 0.47, r));
    float sclera = smoothstep(0.44, 0.5, r);
    col = uHot * (0.75 * iris * fib + 0.8 * pupilEdge) * (0.9 + 0.7 * uAlert) + uRim * 0.25 * limbus
        + vec3(0.07, 0.065, 0.07) * sclera + vec3(0.7) * pow(ndv, 80.0);
    a = 1.0;
  }
  else if (vPart > 4.5 && vPart < 5.5) { col = vec3(0.05, 0.045, 0.05) + uRim * 0.05 * fres + vec3(0.5) * pow(ndv, 60.0) * 0.6; }
  else if (vPart > 3.5 && vPart < 4.5) { col = vec3(0.35) * uSpeak * diff; }
  else if (vPart > 2.5 && vPart < 3.5) { col = uColor * 0.12 * uSpeak; }
  else if (vPart > 1.5 && vPart < 2.5) { col = vec3(0.0); }
  else if (vPart > 7.5) { col = uRim * 0.06; }
  col *= scan * uGlow;
  col += uHot * (band * 0.25 + edgeGlow * 1.6);
  a = a * uOpacity;
  // 목 아래로 갈수록 사라짐 (상반신과 자연스럽게 이어짐)
  float fadeNeck = smoothstep(-0.155, -0.105, vObj.y);
  gl_FragColor = vec4(col * uOpacity * fadeNeck, a * fadeNeck);
}`;

export class EveAvatar {
  constructor(container, opts = {}) {
    this.el = container;
    this.base = opts.base || "/static/avatar/";
    this.q = QUALITY[opts.quality] ? opts.quality : "balanced";
    this.cfg = { color: "#ff2a3a", glow: 1.0, expr: 1.0, motion: 1.0, size: 1.0, x: 0, y: 0, latency: 0.06, ...opts };
    this.state = "idle"; this.emotion = "neutral"; this.intensity = 0.2;
    this.utt = null; this.levelOut = 0; this.alive = false;
    this.weights = {}; this.mouth = {}; this.expr = {};
    this.reveal = 0; this.revealTarget = 1; this.alert = 0; this.attention = 0;
    this.fpsLog = []; this.onFail = opts.onFail || (() => {});
    this.clock = new THREE.Clock();
    this.nYaw = noise1(1); this.nPitch = noise1(2); this.nRoll = noise1(3); this.nGx = noise1(4); this.nGy = noise1(5);
    this.nextBlink = rand(1.5, 4); this.blink = 0; this.blinkT = -1; this.dbl = false;
    this.gaze = { x: 0, y: 0, tx: 0, ty: 0, next: 1 };
  }

  async init() {
    const c = document.createElement("canvas");
    c.className = "eve-avatar-canvas";
    this.el.appendChild(c);
    this.canvas = c;
    let r;
    try {
      r = new THREE.WebGLRenderer({ canvas: c, antialias: this.q !== "low", alpha: false, powerPreference: "high-performance" });
    } catch (e) {
      throw new Error("WebGL 을 사용할 수 없음: " + e.message);
    }
    this.renderer = r;
    r.setClearColor(0x050608, 1);
    r.outputColorSpace = THREE.SRGBColorSpace;
    c.addEventListener("webglcontextlost", (e) => { e.preventDefault(); this.fail("그래픽 장치 연결이 끊어짐 (WebGL context lost)"); });
    this.scene = new THREE.Scene();
    this.camera = new THREE.PerspectiveCamera(24, 1, 0.01, 20);
    this.root = new THREE.Group(); this.scene.add(this.root);
    this.headPivot = new THREE.Group(); this.headPivot.position.set(0, -0.12, -0.02); this.root.add(this.headPivot);
    this.head = new THREE.Group(); this.head.position.set(0, 0.12, 0.02); this.headPivot.add(this.head);
    this.uniforms = {
      uColor: { value: new THREE.Color() }, uRim: { value: new THREE.Color() }, uHot: { value: new THREE.Color() },
      uTime: { value: 0 }, uGlow: { value: 1 }, uAlert: { value: 0 }, uReveal: { value: 0 }, uOpacity: { value: 1 },
      uSpeak: { value: 0 }, uWire: { value: 0 }, uSkin: { value: 1 }, uFiber: { value: 1 }, uFade0: { value: -0.62 }, uFade1: { value: 0.2 },
    };
    this.setColor(this.cfg.color);
    this.buildBackdrop();
    await this.loadFace();
    this.buildHair();
    this.buildBody();
    this.buildDust();
    this.buildComposer();
    this.resize();
    this.ro = new ResizeObserver(() => this.resize()); this.ro.observe(this.el);
    this.alive = true;
    this.form();
    this.loop = this.loop.bind(this);
    requestAnimationFrame(this.loop);
    document.addEventListener("visibilitychange", () => { if (!document.hidden && this.alive) { this.clock.getDelta(); requestAnimationFrame(this.loop); } });
    return true;
  }

  async loadFace() {
    const g = await new GLTFLoader().loadAsync(this.base + "eve_face.glb");
    const src = g.scene.getObjectByProperty("type", "Mesh") || g.scene.children[0];
    const geo = src.geometry;
    this.dict = src.morphTargetDictionary;
    const infl = src.morphTargetInfluences;
    this.infl = infl;
    // 깊이만 기록하는 재질 (뒤쪽 면 숨김). 각막(흰자 메시)은 투명해야 홍채가 보이므로 제외
    const depthMat = new THREE.ShaderMaterial({ vertexShader: HOLO_VERT, colorWrite: false,
      fragmentShader: `varying float vPart; varying vec3 vObj; void main(){ if ((vPart > 4.5 && vPart < 5.5) || vPart > 7.5 || vObj.y < -0.13) discard; gl_FragColor = vec4(0.0); }` });
    const holo = new THREE.ShaderMaterial({ uniforms: this.uniforms, vertexShader: HOLO_VERT, fragmentShader: HOLO_FRAG, defines: { HAS_EYER: 1 },
      transparent: true, depthWrite: false, blending: THREE.AdditiveBlending, side: THREE.FrontSide });
    const mk = (mat, order) => { const m = new THREE.Mesh(geo, mat); m.morphTargetInfluences = infl; m.morphTargetDictionary = this.dict; m.renderOrder = order; m.frustumCulled = false; return m; };
    this.faceDepth = mk(depthMat, 0); this.face = mk(holo, 2);
    this.head.add(this.faceDepth, this.face);
    if (QUALITY[this.q].wire) {
      const wmat = new THREE.ShaderMaterial({ uniforms: { ...this.uniforms, uOpacity: { value: 0.05 }, uFiber: { value: 0 } }, vertexShader: HOLO_VERT,
        fragmentShader: HOLO_FRAG, transparent: true, depthWrite: false, blending: THREE.AdditiveBlending, wireframe: true });
      this.wire = mk(wmat, 3); this.head.add(this.wire);
    }
    // 머리 모양 정보 (머리카락 생성용)
    geo.computeBoundingBox();
    this.headBox = geo.boundingBox.clone();
    this.headPos = geo.attributes.position;
    this.headPart = geo.attributes._part;
  }

  /* 광섬유 머리카락: 정수리·옆머리에서 시작해 머리 표면을 따라 어깨 아래로 흐르는 빛의 가닥 */
  buildHair() {
    const n = QUALITY[this.q].hair, seg = 22;
    const pos = new Float32Array(n * (seg - 1) * 2 * 3), along = new Float32Array(n * (seg - 1) * 2), phase = new Float32Array(n * (seg - 1) * 2);
    const c = new THREE.Vector3(0, 0.038, 0.012), R = new THREE.Vector3(0.084, 0.104, 0.094);   // 머리 덮개 타원체 (얼굴 메시 실측)
    let k = 0;
    for (let s = 0; s < n; s++) {
      // 뿌리: 이마선 위·옆·뒤 (얼굴 앞쪽 아래는 제외)
      let th, ph, p;
      const hairline = s < n * 0.28;                       // 이마 머리선 (얼굴 테두리)
      for (let tries = 0; tries < 30; tries++) {
        th = hairline ? rand(-1.25, 1.25) : rand(-Math.PI, Math.PI);
        ph = hairline ? rand(0.5, 0.78) + 0.18 * Math.pow(Math.abs(th) / 1.25, 2) : rand(0.05, 1.35);
        p = new THREE.Vector3(Math.sin(th) * Math.sin(ph), Math.cos(ph), Math.cos(th) * Math.sin(ph));
        const front = p.z > 0.35 && p.y < 0.5;            // 얼굴 쪽은 비움
        if (!front || hairline) break;
      }
      p.multiply(R).add(c);
      const part = Math.sign(p.x || 0.01);
      const Rs = R.clone().multiplyScalar(rand(1.02, 1.09));
      let d = new THREE.Vector3(part * rand(0.15, 0.45), -0.35, rand(-0.55, -0.15)).normalize();
      const len = rand(0.24, 0.46), step = len / (seg - 1);
      let prev = p.clone().sub(c).divide(R).normalize().multiply(Rs).add(c); const ph0 = rand(0, 6.28);
      for (let i = 1; i < seg; i++) {
        d.add(new THREE.Vector3(0, -0.16, -0.01)).normalize();
        const cur = prev.clone().addScaledVector(d, step);
        // 머리 위쪽에서는 두피 곡면을 따라 흐르고(볼륨), 귀 아래부터는 어깨 뒤로 자연스럽게 떨어짐
        const q = cur.clone().sub(c).divide(Rs);
        if (cur.y > c.y - 0.06 || q.length() < 1) cur.copy(q.normalize().multiply(Rs).add(c));
        if (cur.y < c.y - 0.06) { cur.z = Math.min(cur.z, c.z - 0.02 + 0.05 * Math.min(1, Math.abs(cur.x) / 0.09)); cur.x += part * 0.0018; }
        pos.set([prev.x, prev.y, prev.z, cur.x, cur.y, cur.z], k * 6);
        along[k * 2] = (i - 1) / (seg - 1); along[k * 2 + 1] = i / (seg - 1);
        phase[k * 2] = phase[k * 2 + 1] = ph0;
        k++; prev = cur;
      }
    }
    const g = new THREE.BufferGeometry();
    g.setAttribute("position", new THREE.BufferAttribute(pos, 3));
    g.setAttribute("along", new THREE.BufferAttribute(along, 1));
    g.setAttribute("phase", new THREE.BufferAttribute(phase, 1));
    const m = new THREE.ShaderMaterial({ uniforms: this.uniforms, transparent: true, depthWrite: false, blending: THREE.AdditiveBlending,
      vertexShader: `attribute float along; attribute float phase; uniform float uTime; varying float vA; varying float vY; varying float vP;
        void main(){ vec3 p = position; float w = along*along;
          p.x += sin(uTime*0.7 + phase + along*3.0) * 0.012 * w; p.z += cos(uTime*0.5 + phase*1.3) * 0.008 * w;
          vA = along; vP = phase; vec4 wp = modelMatrix*vec4(p,1.0); vY = wp.y; gl_Position = projectionMatrix*viewMatrix*wp; }`,
      fragmentShader: `uniform vec3 uColor; uniform vec3 uHot; uniform float uTime, uGlow, uReveal, uOpacity, uFade0, uFade1, uAlert; varying float vA; varying float vY; varying float vP;
        void main(){ float h = (vY-uFade0)/(uFade1-uFade0); if (uReveal*1.25 - h - 0.1 < 0.0) discard;
          float pulse = 0.55 + 0.45*sin(uTime*1.6 + vP*4.0 - vA*9.0);
          float a = (0.06 + 0.1*pulse) * (1.0 - smoothstep(0.55, 1.0, vA)) * (0.45 + 0.55*smoothstep(0.0, 0.1, vA)) * uOpacity;
          vec3 c = mix(uColor, uHot, 0.35 + 0.4*pulse*(0.5+uAlert)) * uGlow;
          gl_FragColor = vec4(c*a, a); }` });
    this.hair = new THREE.LineSegments(g, m); this.hair.renderOrder = 4; this.hair.frustumCulled = false;
    this.head.add(this.hair);
  }

  /* 상반신: 목·어깨·가슴 곡면 + 몸을 따라 흐르는 광섬유 (아래로 갈수록 사라짐) */
  buildBody() {
    // 상반신 곡면: 목 → 승모근 경사 → 어깨 → 가슴 (앞·뒤 두 면, 아래로 갈수록 사라짐)
    const yTop = (x) => {
      const ax = Math.abs(x);
      if (ax < 0.05) return -0.112;
      if (ax < 0.168) return -0.112 - 0.085 * smoothstep(0.05, 0.168, ax) ** 0.8;
      const k = (ax - 0.168) / 0.034; return -0.197 - 0.075 * (1 - Math.sqrt(Math.max(0, 1 - k * k)));
    };
    const BOT = -0.52, XMAX = 0.202;
    const zOf = (x, y, front) => {
      const t = clamp((-0.112 - y) / 0.35, 0, 1);
      const r = clamp(Math.abs(x) / (XMAX + 0.004), 0, 1);
      const shape = Math.sqrt(Math.max(0, 1 - Math.pow(r, 2.2)));
      if (front) return 0.012 + (0.03 + 0.055 * smoothstep(0.1, 0.6, t)) * shape + 0.012 * smoothstep(0.45, 0.85, t) * Math.exp(-((Math.abs(x) - 0.07) ** 2) / 0.0012);
      return 0.012 - (0.03 + 0.045 * smoothstep(0.05, 0.5, t)) * shape;
    };
    const rows = 46, cols = 90, pos = [], idx = [];
    const grid = (front) => {
      const base = pos.length / 3;
      for (let i = 0; i <= rows; i++) {
        const v = i / rows;
        for (let j = 0; j <= cols; j++) {
          const x = (j / cols * 2 - 1) * XMAX, yt = yTop(x), y = yt + (BOT - yt) * Math.pow(v, 1.15);
          pos.push(x, y, zOf(x, y, front));
        }
      }
      for (let i = 0; i < rows; i++) for (let j = 0; j < cols; j++) {
        const a = base + i * (cols + 1) + j, b2 = a + cols + 1;
        if (front) idx.push(a, b2, a + 1, b2, b2 + 1, a + 1); else idx.push(a, a + 1, b2, b2, a + 1, b2 + 1);
      }
    };
    grid(true); grid(false);
    const g = new THREE.BufferGeometry();
    g.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3));
    g.setAttribute("_part", new THREE.Float32BufferAttribute(new Array(pos.length / 3).fill(1.2), 1));
    g.setAttribute("uv", new THREE.Float32BufferAttribute(new Array(pos.length / 3 * 2).fill(0), 2));
    g.setIndex(idx); g.computeVertexNormals();
    const mat = new THREE.ShaderMaterial({ uniforms: { ...this.uniforms, uFiber: { value: 0 }, uSkin: { value: 0.35 } }, vertexShader: HOLO_VERT,
      fragmentShader: HOLO_FRAG.replace("float fadeNeck = smoothstep(-0.155, -0.105, vObj.y);",
        "float fadeNeck = smoothstep(-0.46, -0.24, vObj.y) * smoothstep(-0.118, -0.165, vObj.y) * 0.75;")
        .replace("vec3 col = skinC * (0.012 + 0.42 * pow(diff, 1.4) + 0.08 * fill) * uSkin", "vec3 col = skinC * (0.01 + 0.12 * diff + 0.04 * fill) * uSkin")
        .replace("if (vPart > 0.5) { col *= 0.18 + 0.6 * smoothstep(0.0, -0.08, vObj.y); }", "if (vPart > 0.5) { col *= 1.0; }"),
      transparent: true, depthWrite: false, blending: THREE.AdditiveBlending });
    this.body = new THREE.Mesh(g, mat); this.body.renderOrder = 2;
    this.chest = new THREE.Group(); this.chest.add(this.body); this.root.add(this.chest);
    // 몸 표면 광섬유: 목 아래에서 시작해 쇄골·어깨·가슴으로 부드럽게 퍼지는 빛의 선
    const n = QUALITY[this.q].body, seg = 36, fp = [], fa = [], fph = [];
    const onBody = (x, v, front) => { const yt = yTop(x), y = yt + (BOT - yt) * Math.pow(clamp(v, 0, 1), 1.15); return [x, y, zOf(x, y, front) + (front ? 0.0012 : -0.0012)]; };
    for (let s = 0; s < n; s++) {
      const side = Math.random() < 0.5 ? -1 : 1, front = Math.random() < 0.85;
      const x0 = side * rand(0.0, 0.045), v0 = rand(0.0, 0.08);
      const spread = s / n;                                          // 고르게 펼침 (0: 가슴 쪽, 1: 어깨 끝)
      const x3 = side * (0.015 + spread * 0.18), v3 = 0.95 - 0.25 * spread;
      const x1 = x0 + (x3 - x0) * 0.25, v1 = v0 + 0.12;
      const x2 = x3 * 0.97, v2 = v3 - 0.35;
      const ph = rand(0, 6.28);
      let prev = null;
      for (let i = 0; i < seg; i++) {
        const t = i / (seg - 1), u = 1 - t;
        const x = u * u * u * x0 + 3 * u * u * t * x1 + 3 * u * t * t * x2 + t * t * t * x3;
        const v = u * u * u * v0 + 3 * u * u * t * v1 + 3 * u * t * t * v2 + t * t * t * v3;
        const p = onBody(clamp(x, -XMAX * 0.98, XMAX * 0.98), v, front);
        if (prev) { fp.push(...prev, ...p); fa.push((i - 1) / seg, i / seg); fph.push(ph, ph); }
        prev = p;
      }
    }
    const fg = new THREE.BufferGeometry();
    fg.setAttribute("position", new THREE.Float32BufferAttribute(fp, 3));
    fg.setAttribute("along", new THREE.Float32BufferAttribute(fa, 1));
    fg.setAttribute("phase", new THREE.Float32BufferAttribute(fph, 1));
    const fm = new THREE.ShaderMaterial({ uniforms: this.uniforms, transparent: true, depthWrite: false, blending: THREE.AdditiveBlending,
      vertexShader: `attribute float along; attribute float phase; varying float vA; varying float vP; varying float vY;
        void main(){ vA=along; vP=phase; vec4 wp = modelMatrix*vec4(position,1.0); vY=wp.y; gl_Position=projectionMatrix*viewMatrix*wp; }`,
      fragmentShader: `uniform vec3 uColor; uniform vec3 uHot; uniform float uTime, uGlow, uReveal, uOpacity, uFade0, uFade1, uAlert; varying float vA; varying float vP; varying float vY;
        void main(){ float h=(vY-uFade0)/(uFade1-uFade0); if (uReveal*1.25 - h - 0.1 < 0.0) discard;
          float flow = smoothstep(0.6, 1.0, sin(vA*7.0 - uTime*(1.2+uAlert*3.0) + vP*3.0));
          float a = (0.1 + 0.4*flow) * smoothstep(-0.48, -0.26, vY) * smoothstep(-0.105, -0.125, vY) * uOpacity;
          vec3 c = mix(uColor, uHot, 0.3 + 0.7*flow) * uGlow; gl_FragColor = vec4(c*a, a); }` });
    this.fibers = new THREE.LineSegments(fg, fm); this.fibers.renderOrder = 3; this.chest.add(this.fibers);
  }

  /* 배경: 블랙·다크 그래파이트, 아주 옅은 육각 격자(하이브)와 천천히 도는 스캔 고리 */
  buildBackdrop() {
    const m = new THREE.ShaderMaterial({ uniforms: this.uniforms, depthWrite: false, depthTest: false,
      vertexShader: `varying vec2 vP; void main(){ vP = position.xy; gl_Position = vec4(position.xy, 0.9999, 1.0); }`,
      fragmentShader: `uniform vec3 uColor; uniform float uTime, uAlert, uReveal, uGlow; varying vec2 vP;
        float hex(vec2 p){ p.x *= 1.1547; p.y += mod(floor(p.x), 2.0) * 0.5; p = abs(fract(p) - 0.5);
          return abs(max(p.x * 1.5 + p.y, p.y * 2.0) - 1.0); }
        void main(){ vec2 p = vP; float r = length(p * vec2(1.0, 0.85) - vec2(0.0, 0.1));
          vec3 bg = mix(vec3(0.045, 0.047, 0.055), vec3(0.012, 0.013, 0.016), smoothstep(0.0, 1.3, r));
          float hx = 1.0 - smoothstep(0.0, 0.06, hex(p * 9.0 + vec2(0.0, uTime * 0.01)));
          bg += uColor * hx * 0.025 * (1.0 - smoothstep(0.2, 1.2, r)) * (0.6 + 0.4 * uAlert);
          float ring = exp(-pow((r - mod(uTime * 0.06, 1.4)) * 30.0, 2.0)) * 0.012 * (1.0 - smoothstep(0.4, 1.2, r));
          bg += uColor * ring * uReveal;
          bg += uColor * 0.09 * (1.0 - smoothstep(0.0, 0.9, r)) * (0.5 + 0.8 * uAlert) * uReveal * uGlow;
          gl_FragColor = vec4(bg, 1.0); }` });
    const q = new THREE.Mesh(new THREE.PlaneGeometry(2, 2), m); q.frustumCulled = false; q.renderOrder = -10;
    this.scene.add(q);
  }

  buildDust() {
    const n = QUALITY[this.q].dust, p = new Float32Array(n * 3), s = new Float32Array(n);
    for (let i = 0; i < n; i++) { p.set([rand(-0.45, 0.45), rand(-0.6, 0.35), rand(-0.3, 0.25)], i * 3); s[i] = rand(0, 1); }
    const g = new THREE.BufferGeometry(); g.setAttribute("position", new THREE.BufferAttribute(p, 3)); g.setAttribute("seed", new THREE.BufferAttribute(s, 1));
    const m = new THREE.ShaderMaterial({ uniforms: this.uniforms, transparent: true, depthWrite: false, blending: THREE.AdditiveBlending,
      vertexShader: `attribute float seed; uniform float uTime; varying float vS;
        void main(){ vec3 p = position; p.y = mod(p.y + uTime*0.012*(0.5+seed) + 0.6, 0.95) - 0.6; p.x += sin(uTime*0.3+seed*20.0)*0.01;
          vS = seed; vec4 mv = modelViewMatrix*vec4(p,1.0); gl_PointSize = (1.5 + 2.5*seed) * (1.0/-mv.z); gl_Position = projectionMatrix*mv; }`,
      fragmentShader: `uniform vec3 uHot; uniform float uOpacity, uReveal; varying float vS;
        void main(){ vec2 c = gl_PointCoord-0.5; float d = dot(c,c); if (d>0.25) discard; float a = (1.0-d*4.0)*0.35*uOpacity*uReveal*(0.4+0.6*vS);
          gl_FragColor = vec4(uHot*a, a); }` });
    this.dust = new THREE.Points(g, m); this.dust.renderOrder = 5; this.scene.add(this.dust);
  }

  buildComposer() {
    const b = QUALITY[this.q].bloom;
    if (!b) { this.composer = null; return; }
    this.composer = new EffectComposer(this.renderer);
    this.composer.addPass(new RenderPass(this.scene, this.camera));
    this.bloom = new UnrealBloomPass(new THREE.Vector2(256, 256), 0.45, 0.4, 0.22);
    this.composer.addPass(this.bloom);
    this.composer.addPass(new OutputPass());
  }

  resize() {
    const w = Math.max(2, this.el.clientWidth), h = Math.max(2, this.el.clientHeight);
    const ratio = Math.min(window.devicePixelRatio || 1, QUALITY[this.q].ratio);
    this.renderer.setPixelRatio(ratio);
    this.renderer.setSize(w, h, false);
    this.canvas.style.width = w + "px"; this.canvas.style.height = h + "px";
    this.camera.aspect = w / h;
    this.frame();
    this.camera.updateProjectionMatrix();
    if (this.composer) {
      this.composer.setPixelRatio(ratio); this.composer.setSize(w, h);
      const bs = QUALITY[this.q].bloom; this.bloom.resolution.set(w * bs, h * bs);
    }
  }

  /* 화면 구도: 얼굴·어깨가 화면 높이의 대부분 */
  frame() {
    const s = this.cfg.size || 1;
    const fitH = 0.5 / s;     // 보이는 높이 (m)
    const dist = fitH / 2 / Math.tan(THREE.MathUtils.degToRad(this.camera.fov / 2));
    const portrait = this.camera.aspect < 0.8;
    this.camera.position.set(-(this.cfg.x || 0) * 0.3 / s, -0.07 - (this.cfg.y || 0) * 0.3 / s + (portrait ? 0.03 : 0), dist);
    this.camera.lookAt(this.camera.position.x, this.camera.position.y, 0);
  }

  setColor(hex) {
    const base = new THREE.Color(hex || "#ff2a3a");
    const hsl = {}; base.getHSL(hsl);
    this.colBase = base;
    this.uniforms.uColor.value.setHSL(hsl.h, Math.min(1, hsl.s), Math.min(0.42, hsl.l * 0.8));
    this.uniforms.uRim.value.setHSL(hsl.h, Math.min(1, hsl.s), Math.min(0.46, hsl.l * 0.9));
    this.uniforms.uHot.value.setHSL(hsl.h + 0.012, Math.min(1, hsl.s), Math.min(0.52, hsl.l + 0.02));
    this._colHSL = hsl;
  }

  setSettings(o) {
    const q = o.quality && o.quality !== this.q;
    Object.assign(this.cfg, o);
    if (o.color) this.setColor(o.color);
    if (q) { this.q = o.quality; return "reload"; }
    this.resize();
  }

  /* ---------- 서버 이벤트 ---------- */
  setState(state, emotion, intensity) {
    const prev = this.state;
    this.state = state || this.state;
    if (emotion) { this.emotion = emotion; this.intensity = intensity ?? this.intensity; }
    if (state === "listening" && prev !== "listening") { this.attention = 1; this.blinkNow(); this.gaze.tx = 0; this.gaze.ty = 0; }
    if (state !== "speaking" && this.utt && !this.utt.ended) this.utt.fade = true;
  }
  utterance(u) {
    this.utt = { ...u, t0: (u.t_start || Date.now() / 1000) + (this.cfg.latency || 0), ended: false };
    if (u.emotion) { this.emotion = u.emotion; this.intensity = u.intensity ?? this.intensity; }
  }
  utteranceEnd(m) { if (this.utt && (!m.id || m.id === this.utt.id)) { this.utt.ended = true; if (m.interrupted) this.utt.cut = true; } }
  stopSpeaking() { if (this.utt) { this.utt.ended = true; this.utt.cut = true; } }
  setLevel(out) { this.levelOut = out; }
  blinkNow() { if (this.blinkT < 0) { this.blinkT = 0; this.nextBlink = rand(2.5, 5); } }
  form() { this.revealTarget = 1; }
  dissolve() { this.revealTarget = 0; return new Promise((r) => setTimeout(r, 1350)); }

  /* ---------- 애니메이션 ---------- */
  mouthTargets(now) {
    const out = {};
    const u = this.utt;
    if (!u || u.cut) return out;
    const t = now - u.t0;
    if (t < 0 || t > (u.duration || 0) + 0.05) return out;
    const env = u.envelope || [], fps = u.fps || 50;
    const fi = t * fps, i0 = Math.floor(fi), fr = fi - i0;
    const e = env.length ? (env[Math.min(i0, env.length - 1)] || 0) * (1 - fr) + (env[Math.min(i0 + 1, env.length - 1)] || 0) * fr : this.levelOut;
    let vis = "X", w = 0;
    for (const v of u.visemes || []) { if (v.t <= t + 0.03) { vis = v.v; w = v.w; } else break; }
    const shape = VISEME[vis] || {};
    const k = clamp(0.35 + 0.9 * e, 0, 1.2);
    for (const key in shape) out[key] = shape[key] * k;
    out.jawOpen = Math.max(out.jawOpen || 0, e * 0.28);
    return out;
  }

  updateFace(dt, now, t) {
    const motion = this.cfg.motion ?? 1, exprK = (this.cfg.expr ?? 1);
    // 눈 깜빡임 (2~6초 불규칙, 가끔 두 번 연속, 감을 때 빠르고 뜰 때 조금 느리게)
    this.nextBlink -= dt;
    if (this.blinkT < 0 && this.nextBlink <= 0) {
      this.blinkT = 0;
      this.nextBlink = rand(2.2, 6.5) * (this.state === "listening" ? 1.4 : 1);
      this.dbl = Math.random() < 0.15;
    }
    if (this.blinkT >= 0) {
      this.blinkT += dt;
      const bt = this.blinkT;
      this.blink = bt < 0.07 ? Math.sin((bt / 0.07) * Math.PI / 2) : bt < 0.09 ? 1 : Math.max(0, 1 - (bt - 0.09) / 0.11);
      if (bt > 0.2) { this.blinkT = -1; this.blink = 0; if (this.dbl) { this.dbl = false; this.nextBlink = 0.14; } }
    }
    // 시선: 짧은 도약 운동 + 미세 떨림
    this.gaze.next -= dt;
    if (this.gaze.next <= 0) {
      const st = this.state;
      const amp = st === "speaking" ? 0.18 : st === "listening" ? 0.08 : st === "analyzing" ? 0.45 : 0.3;
      if (st === "analyzing" && Math.random() < 0.6) { this.gaze.tx = rand(-0.5, 0.5); this.gaze.ty = rand(0.25, 0.6); }
      else { this.gaze.tx = rand(-amp, amp); this.gaze.ty = rand(-amp * 0.6, amp * 0.6); }
      if (Math.random() < 0.45) { this.gaze.tx *= 0.2; this.gaze.ty *= 0.2; }   // 자주 정면 응시
      this.gaze.next = st === "speaking" ? rand(0.5, 1.6) : rand(0.8, 3.2);
    }
    const gs = 1 - Math.exp(-dt * 22);
    this.gaze.x += (this.gaze.tx - this.gaze.x) * gs; this.gaze.y += (this.gaze.ty - this.gaze.y) * gs;
    const gx = this.gaze.x + 0.02 * this.nGx(t * 3), gy = this.gaze.y + 0.02 * this.nGy(t * 3);
    // 표정 목표
    const target = {};
    const E = EXPRESSIONS[this.state === "analyzing" ? "thinking" : this.emotion] || EXPRESSIONS.neutral;
    const ik = clamp(0.5 + this.intensity, 0.5, 1.4) * exprK;
    for (const k in E) target[k] = E[k] * ik;
    if (this.state === "listening") for (const k in EXPRESSIONS.listening) target[k] = Math.max(target[k] || 0, EXPRESSIONS.listening[k] * exprK);
    // 입모양 (립싱크)
    const mt = this.mouthTargets(now);
    for (const k of MOUTH_KEYS) {
      const cur = this.mouth[k] || 0, tg = (mt[k] || 0) * (this.cfg.lip ?? 1);
      const rate = tg > cur ? 28 : (this.utt && this.utt.cut ? 40 : 16);       // 열릴 때 빠르게, 끊기면 즉시 닫힘
      this.mouth[k] = cur + (tg - cur) * (1 - Math.exp(-dt * rate));
    }
    // 합치기 (부드럽게)
    const all = new Set([...Object.keys(target), ...Object.keys(this.expr)]);
    for (const k of all) { const c = this.expr[k] || 0; this.expr[k] = c + ((target[k] || 0) - c) * (1 - Math.exp(-dt * 4)); }
    const W = {};
    for (const k in this.expr) W[k] = this.expr[k];
    for (const k of MOUTH_KEYS) W[k] = Math.max(W[k] || 0, 0) + (this.mouth[k] || 0);
    W.eyeBlink_L = Math.max(this.blink, (W.eyeSquint_L || 0) * 0.2); W.eyeBlink_R = Math.max(this.blink * 0.97, (W.eyeSquint_R || 0) * 0.2);
    W.eyeLookUp_L = W.eyeLookUp_R = Math.max(0, gy) * 0.9; W.eyeLookDown_L = W.eyeLookDown_R = Math.max(0, -gy) * 0.9;
    W.eyeLookOut_L = Math.max(0, gx) * 0.9; W.eyeLookIn_R = Math.max(0, gx) * 0.9;
    W.eyeLookIn_L = Math.max(0, -gx) * 0.9; W.eyeLookOut_R = Math.max(0, -gx) * 0.9;
    // 말할 때 눈썹이 말의 강세를 조금 따라감
    const spk = this.mouth.jawOpen || 0;
    W.browInnerUp_L = (W.browInnerUp_L || 0) + spk * 0.12; W.browInnerUp_R = (W.browInnerUp_R || 0) + spk * 0.12;
    if (this.freeze) Object.assign(W, this.freeze);
    for (const k in this.dict) this.infl[this.dict[k]] = clamp(W[k] || 0, 0, 1);
    this.uniforms.uSpeak.value = clamp(spk * 3, 0, 1);
    // 머리 움직임: 여러 주기 잡음 + 상태별 자세 + 말하는 강세에 따른 끄덕임
    const st = this.state;
    const amp = (st === "speaking" ? 1.0 : st === "listening" ? 0.45 : st === "analyzing" ? 0.8 : 0.65) * motion;
    let yaw = this.nYaw(t * 0.35) * 0.07 * amp + gx * 0.08;
    let pitch = this.nPitch(t * 0.3) * 0.045 * amp - gy * 0.05 + spk * 0.05 * motion;
    let roll = this.nRoll(t * 0.25) * 0.035 * amp;
    if (st === "listening") { pitch -= 0.025; roll += 0.04 * Math.sin(this.attention * 2); }
    if (st === "analyzing") { roll += 0.045; yaw += 0.04; }
    if (this.emotion === "curious") roll += 0.06;
    if (this.emotion === "alert") pitch -= 0.03;
    const hp = this.headPivot.rotation, hs = 1 - Math.exp(-dt * 5);
    hp.x += (-pitch - hp.x) * hs; hp.y += (yaw - hp.y) * hs; hp.z += (roll - hp.z) * hs;
    // 호흡
    const br = Math.sin(t * 2 * Math.PI * 0.23);
    this.chest.scale.set(1 + br * 0.006, 1 + br * 0.004, 1 + br * 0.01);
    this.root.position.y = br * 0.0025 * motion;
    this.attention = Math.max(0, this.attention - dt * 0.6);
  }

  loop() {
    if (!this.alive || document.hidden || this.manual) return;
    const maxFps = QUALITY[this.q].fps;
    const now = performance.now();
    if (this._last && now - this._last < 1000 / maxFps - 2) { requestAnimationFrame(this.loop); return; }
    this._last = now;
    const dt = Math.min(0.05, this.clock.getDelta());
    this.tick(dt, this.clock.elapsedTime, Date.now() / 1000);
    if (!this.alive) return;
    // 성능 감시: 계속 느리면 한 단계 낮춤
    this.fpsLog.push(dt); if (this.fpsLog.length > 90) this.fpsLog.shift();
    if (this.fpsLog.length === 90 && this.reveal > 0.95) {
      const avg = this.fpsLog.reduce((a, b) => a + b, 0) / 90;
      if (avg > 1 / 20 && this.q !== "low" && this.onSlow) { this.fpsLog = []; this.onSlow(this.q === "high" ? "balanced" : "low"); return; }
    }
    this.fps = 1 / (this.fpsLog.slice(-30).reduce((a, b) => a + b, 0) / Math.min(30, this.fpsLog.length));
    requestAnimationFrame(this.loop);
  }

  /* 한 프레임: dt(초), t(애니메이션 시각), now(재생 동기용 Unix 초) — 시연 영상 제작 시 직접 호출 */
  tick(dt, t, now) {
    this.uniforms.uTime.value = t;
    // 형성 약 3초, 소멸 약 1.3초 (일정한 속도로 아래→위)
    this.reveal = this.revealTarget > this.reveal ? Math.min(this.revealTarget, this.reveal + dt / 3.0) : Math.max(this.revealTarget, this.reveal - dt / 1.3);
    this.uniforms.uReveal.value = this.reveal;
    const alertOn = this.state === "alert" || this.emotion === "alert" ? 1 : 0;
    this.alert += (alertOn - this.alert) * (1 - Math.exp(-dt * 3));
    const flick = 1 + this.alert * 0.1 * Math.sin(t * 23.0) * (this._rnd(t) < 0.08 ? 1.6 : 1);
    const listenBoost = this.state === "listening" ? 0.15 : 0, think = this.state === "analyzing" ? 0.1 * Math.sin(t * 3.2) : 0;
    const breath = 0.06 * Math.sin(t * 2 * Math.PI * 0.23);
    this.uniforms.uGlow.value = (this.cfg.glow ?? 1) * (0.95 + breath + listenBoost + think + this.alert * 0.15 + this.levelOut * 0.2) * flick;
    this.uniforms.uAlert.value = this.alert;
    if (this._colHSL) {
      const h = this._colHSL;
      this.uniforms.uHot.value.setHSL(h.h + 0.012 * (1 - this.alert) - 0.008 * this.alert, Math.min(1, h.s + 0.2 * this.alert), Math.min(0.52, h.l + 0.02));
    }
    if (this.bloom) this.bloom.strength = (0.42 + this.alert * 0.18) * (this.cfg.glow ?? 1);
    if (this.utt && !this.utt.ended && this.utt.t0) {
      const e = this.utt.envelope || [], i = Math.floor((now - this.utt.t0) * (this.utt.fps || 50));
      this.levelOut = i >= 0 && i < e.length ? e[i] : 0;
    }
    this.updateFace(dt, now, t);
    try {
      if (this.composer) this.composer.render(dt); else this.renderer.render(this.scene, this.camera);
    } catch (e) { this.fail("렌더링 오류: " + e.message); }
  }

  _rnd(t) { const x = Math.sin(t * 91.7) * 43758.5; return x - Math.floor(x); }

  fail(msg) {
    this.alive = false;
    this.onFail(msg);
  }

  dispose() {
    this.alive = false;
    try { this.ro && this.ro.disconnect(); } catch (e) {}
    this.scene && this.scene.traverse((o) => { o.geometry && o.geometry.dispose(); o.material && o.material.dispose && o.material.dispose(); });
    this.renderer && this.renderer.dispose();
    this.canvas && this.canvas.remove();
  }
}

function smoothstep(a, b, x) { const t = clamp((x - a) / (b - a), 0, 1); return t * t * (3 - 2 * t); }

/* 렌더러 테스트·시연용: 지정 시각으로 시간을 고정 (자동 시험·영상 제작) */
export function attachDebug(av) {
  window.__eveAvatar = av;
  return av;
}
