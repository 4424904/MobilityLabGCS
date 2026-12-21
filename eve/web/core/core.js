/* MOBILITY LAB EVE v0.6 — Energy Core (Halo)
 * 가는 광섬유 고리가 실제 음성의 8개 주파수 대역에 맞춰 숨 쉬고 일렁이는 기본 인터페이스.
 * - 순수 WebGL (외부 라이브러리 없음), 그리기 호출 2회, 모든 파동 계산은 GPU 정점 셰이더에서
 * - 평상시 실버 화이트·아이스 블루, 경고 시 MOBILITY LAB 레드
 * - 다크 테마: 빛 더하기 / 라이트 테마: 어두운 선으로 그리기
 * - 화면이 가려지면 멈춤, 대기 중 30fps·움직일 때 최대 60fps, 느리면 자동으로 품질 낮춤
 */
const Q = {
  high: { fil: 24, seg: 220, ratio: 2, fps: 60 },
  balanced: { fil: 18, seg: 160, ratio: 1.25, fps: 60 },
  low: { fil: 11, seg: 110, ratio: 1, fps: 30 },
};
const VS = `
attribute float aU; attribute float aV; attribute float aId;
uniform float uT, uLv, uMic, uR, uN, uMotion, uAspect, uReveal, uPx;
uniform vec2 uOff;
uniform vec4 uS;            // listening, thinking, speaking, alert (0..1, 부드럽게 보간)
uniform float uB[8];
varying float vV, vDepth, vA, vId, vU, vVis;
float h1(float n){ return fract(sin(n * 12.9898) * 43758.5453); }
vec3 ring(float u, float id){
  float A = 6.2831853 * u;
  float j = id / max(uN - 1., 1.);
  float ph = id * 2.39996;
  float sp = 0.22 + 0.55 * uS.y + 1.3 * uS.w;                     // 흐름 속도
  float t = uT;
  // 반지름: 호흡 + 상태 + 음성 크기
  float R = uR * (0.95 + 0.10 * j) * (1. + 0.018 * sin(t * 1.05 + j) * (1. - uS.z)
           + 0.055 * uS.x - 0.085 * uS.w + 0.045 * uLv - 0.03 * uS.y + 0.03 * uMic * uS.x);
  // 8개 주파수 대역 → 고리 둘레의 파동 (정수 배음: 이음매 없음). 저음은 크고 느리게, 고음은 잘고 빠르게
  float d = 0., z = 0.;
  for (int k = 0; k < 8; k++) {
    float fk = float(k);
    float hk = 2. + floor(fk * 0.75);
    float s = sin(hk * A + t * sp * (1. + fk * .18) * (0.8 + 0.4 * h1(id + fk)) + ph + fk * 1.3);
    d += uB[k] * (0.022 - 0.0016 * fk) * s;
    z += uB[k] * (0.016 - 0.0012 * fk) * cos((hk + 1.) * A - t * sp * 0.7 + ph * 1.7 + fk);
  }
  d += 0.008 * sin(3. * A + t * .5 + ph) + 0.010 * uS.y * sin(5. * A - t * 1.6 + ph);
  d += uS.w * (0.010 * sin(9. * A + t * 6.5 + ph) + 0.006 * sin(t * 9.4));   // 경고: 잘게 떨림
  d += uMic * uS.x * 0.020 * sin(4. * A + t * 3. + ph);                       // 청취: 마이크에 반응
  R *= 1. + d * uMotion;
  vec3 p = vec3(cos(A) * R, sin(A) * R, z * uMotion * R);
  // 가닥마다 다른 축으로 기울어 천천히 세차 운동 (사고 중에는 넓게 펼쳐져 입체 구조가 됨)
  float spread = (0.05 + 0.06 * uS.z + 0.30 * uS.y + 0.02 * uS.x - 0.03 * uS.w) * uMotion;
  float ax = (h1(id * 3.1) - .5) * 2. * spread + 0.08 * spread * sin(t * (0.3 + 0.2 * h1(id)) + ph);
  float ay = (h1(id * 7.7) - .5) * 2. * spread + 0.08 * spread * cos(t * (0.25 + 0.2 * h1(id + 3.)) + ph);
  float rz = t * (0.05 + 0.35 * uS.y) * (h1(id * 5.3) - .5) * 2.;
  p.xy = mat2(cos(rz), -sin(rz), sin(rz), cos(rz)) * p.xy;
  p.yz = mat2(cos(ax), -sin(ax), sin(ax), cos(ax)) * p.yz;
  p.xz = mat2(cos(ay), -sin(ay), sin(ay), cos(ay)) * p.xz;
  // 전체 고리를 눕혀 입체감 (청취 시 사용자 쪽으로 세움)
  float tilt = 0.92 + 0.05 * sin(t * .31) - 0.32 * uS.x + 0.12 * uS.w;
  float yaw = 0.12 * sin(t * .23) * uMotion;
  p.yz = mat2(cos(tilt), -sin(tilt), sin(tilt), cos(tilt)) * p.yz;
  p.xz = mat2(cos(yaw), -sin(yaw), sin(yaw), cos(yaw)) * p.xz;
  return p;
}
vec2 proj(vec3 p){ float w = 3.0 - p.z; return p.xy * (3.0 / w); }
void main(){
  vec3 p = ring(aU, aId), p2 = ring(aU + 0.003, aId);
  vec2 s = proj(p), s2 = proj(p2);
  vec2 dir = normalize(s2 - s + 1e-6), n = vec2(-dir.y, dir.x);
  float width = uPx * (1.0 + 0.35 * clamp(p.z, -1., 1.));
  vec2 o = s + n * aV * width;
  vV = aV; vDepth = p.z; vA = aU; vId = aId; vU = aU;
  // 나타남/사라짐: 가닥마다 시차를 두고 호를 따라 그려짐
  vVis = smoothstep(0., 0.08, uReveal * 1.25 - aU * 0.9 - (aId / max(uN, 1.)) * 0.25);
  gl_Position = vec4(o.x / uAspect + uOff.x, o.y + uOff.y, 0., 1.);
}`;
const FS = `
precision highp float;
uniform float uT, uLv, uN, uDark, uGlow, uFw;
uniform vec4 uS;
uniform vec3 uC1, uC2, uRed;
varying float vV, vDepth, vA, vId, vU, vVis;
void main(){
  float core = exp(-vV * vV * 9.0);                     // 선 중심
  float soft = exp(-vV * vV * 1.6) * 0.22 * uDark;      // 아주 옅은 번짐 (다크 테마만)
  float j = vId / max(uN - 1., 1.);
  float front = 0.42 + 0.58 * smoothstep(-0.55, 0.65, vDepth);
  // 사고: 빛 조각이 고리를 따라 흐름
  float chase = 1.0 - uS.y * 0.7 * smoothstep(0.35, 0.95, sin(vA * 6.2831853 * (2. + mod(vId, 3.)) - uT * (1.6 + 0.5 * j)));
  vec3 base = mix(uC1, uC2, 0.35 + 0.45 * j * j);
  vec3 col = mix(base, uRed, uS.w);
  float lv = (0.30 + 0.75 * uLv + 0.16 * uS.x + 0.10 * uS.y + 0.30 * uS.w * (0.75 + 0.25 * sin(uT * 9.))) * uGlow;
  float a = (core + soft) * front * chase * lv * vVis * (0.55 + 0.45 * (1. - j * 0.6)) * uFw;
  if (uDark > 0.5) gl_FragColor = vec4(col * a, a);              // 빛 더하기 (미리 곱한 알파)
  else { a = min(1., a * 1.7); gl_FragColor = vec4(col * a, a); }  // 라이트: 어두운 색을 일반 합성
}`;
const VS_BG = `attribute vec2 aP; uniform vec2 uBox, uOff; varying vec2 vP;
void main(){ vec2 q = aP * uBox + uOff; vP = q; gl_Position = vec4(q, 0., 1.); }`;   // 고리 주변만 그림 (불필요한 픽셀 계산 없음)
const FS_BG = `
precision highp float;
uniform float uAspect, uLv, uDark, uGlow, uR, uT, uFw;
uniform vec4 uS; uniform vec3 uC2, uRed; uniform vec2 uOff;
varying vec2 vP;
void main(){
  vec2 p = vec2((vP.x - uOff.x) * uAspect, vP.y - uOff.y);
  float r = length(p * vec2(1., 1.9));
  // 고리 안쪽의 아주 은은한 빛 (다크) / 옅은 그림자 (라이트)
  float g = exp(-r * r / (uR * uR * 0.9)) * (0.05 + 0.16 * uLv + 0.04 * uS.x + 0.10 * uS.w) * uGlow;
  vec3 c = mix(uC2, uRed, uS.w);
  float a = g * uFw;
  gl_FragColor = vec4(c * a, a * (uDark > 0.5 ? 1. : 0.6));
}`;

export class EveCore {
  constructor(el, opts = {}) {
    this.el = el; this.opts = opts; this.q = opts.quality || "balanced"; this.cfg = Q[this.q] || Q.balanced;
    this.onFail = opts.onFail || (() => {});
    this.S = [0, 0, 0, 0]; this.tgt = [0, 0, 0, 0]; this.state = "idle"; this.alert = 0;
    this.lv = 0; this.mic = 0; this.micRaw = 0; this.levelOut = 0; this.bands = new Float32Array(8); this.utt = null;
    this.mood = { energy: 0.5, tension: 0 }; this.moodS = { energy: 0.5, tension: 0 };   // v0.9 인격 상태 (아주 작은 폭)
    this.reveal = 0; this.revealTarget = 0; this.t = 0; this.now = opts.clock || (() => Date.now() / 1000); this.fps = 0; this.fpsLog = []; this.running = false; this.light = opts.light !== false;
    this.setSettings(opts, true);
  }
  setSettings(o, init) {
    const nq = o.quality && Q[o.quality] ? o.quality : this.q;
    this.cfg2 = { glow: o.glow ?? 1, motion: o.motion ?? 1, size: o.size ?? 1, x: o.x ?? 0, y: o.y ?? 0, latency: o.latency ?? 0.06 };
    if (!init && nq !== this.q) return "reload";
    return "";
  }
  async init() {
    const c = document.createElement("canvas"); c.className = "eve-core-canvas";
    this.el.appendChild(c); this.canvas = c;
    const gl = c.getContext("webgl", { alpha: true, premultipliedAlpha: true, antialias: true, powerPreference: "low-power", preserveDrawingBuffer: !!this.opts.manual });
    if (!gl) throw new Error("WebGL 을 사용할 수 없습니다");
    this.gl = gl;
    c.addEventListener("webglcontextlost", (e) => { e.preventDefault(); if (!this.disposed) this.onFail("그래픽 장치 연결이 끊어졌습니다"); });
    const prog = (vs, fs) => {
      const p = gl.createProgram();
      for (const [t, src] of [[gl.VERTEX_SHADER, vs], [gl.FRAGMENT_SHADER, fs]]) {
        const s = gl.createShader(t); gl.shaderSource(s, src); gl.compileShader(s);
        if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw new Error("셰이더 오류: " + gl.getShaderInfoLog(s));
        gl.attachShader(p, s);
      }
      gl.linkProgram(p); if (!gl.getProgramParameter(p, gl.LINK_STATUS)) throw new Error("셰이더 연결 오류");
      return p;
    };
    this.pL = prog(VS, FS); this.pB = prog(VS_BG, FS_BG);
    // 가닥 메시: (u, v=-1|1, id) 띠
    const { fil, seg } = this.cfg; const au = [], av = [], ai = [], idx = [];
    for (let f = 0; f < fil; f++) {
      const base = au.length;
      for (let k = 0; k <= seg; k++) { au.push(k / seg, k / seg); av.push(-1, 1); ai.push(f, f); if (k < seg) { const a = base + 2 * k; idx.push(a, a + 1, a + 2, a + 1, a + 3, a + 2); } }
    }
    this.nIdx = idx.length;
    const buf = (arr, T = Float32Array, tgt = gl.ARRAY_BUFFER) => { const b = gl.createBuffer(); gl.bindBuffer(tgt, b); gl.bufferData(tgt, new T(arr), gl.STATIC_DRAW); return b; };
    this.bU = buf(au); this.bV = buf(av); this.bI = buf(ai);
    this.ext32 = gl.getExtension("OES_element_index_uint");
    this.bIdx = buf(idx, au.length > 65535 ? Uint32Array : Uint16Array, gl.ELEMENT_ARRAY_BUFFER); this.idx32 = au.length > 65535;
    this.bQ = buf([-1, -1, 1, -1, -1, 1, 1, 1]);
    this.loc = {}; for (const p of [this.pL, this.pB]) { const n = gl.getProgramParameter(p, gl.ACTIVE_UNIFORMS); for (let i = 0; i < n; i++) { const u = gl.getActiveUniform(p, i); this.loc[(p === this.pL ? "L" : "B") + u.name.replace("[0]", "")] = gl.getUniformLocation(p, u.name); } }
    this.ro = new ResizeObserver(() => this.resize()); this.ro.observe(this.el); this.resize();
    this.themeObs = new MutationObserver(() => this.readTheme()); this.themeObs.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
    this.readTheme();
    this.onVis = () => { if (!document.hidden && this.running) this.kick(); }; document.addEventListener("visibilitychange", this.onVis);
    if (this.opts.manual) { this.revealTarget = 1; return; }
    this.running = true; this.last = performance.now(); this.form(); this.kick();
  }
  readTheme() {
    this.dark = document.documentElement.dataset.theme !== "light";
    // 다크: 실버 화이트 → 아이스 블루 / 라이트: 그래파이트 → 스틸 블루
    this.c1 = this.dark ? [0.86, 0.89, 0.93] : [0.20, 0.23, 0.28];
    this.c2 = this.dark ? [0.55, 0.78, 0.98] : [0.18, 0.42, 0.66];
    this.red = this.dark ? [1.0, 0.16, 0.20] : [0.84, 0.06, 0.12];
  }
  resize() {
    const r = this.el.getBoundingClientRect(), dpr = Math.min(window.devicePixelRatio || 1, this.cfg.ratio);
    const w = Math.max(2, Math.round(r.width * dpr)), h = Math.max(2, Math.round(r.height * dpr));
    if (this.canvas.width !== w || this.canvas.height !== h) { this.canvas.width = w; this.canvas.height = h; }
    this.dpr = dpr;
  }
  kick() { if (this.raf) return; this.raf = requestAnimationFrame((t) => this.loop(t)); }
  loop(now) {
    this.raf = 0; if (!this.running) return;
    if (document.hidden) return;                                   // 가려지면 멈춤 (보이면 다시 시작)
    const active = this.state !== "idle" || this.alert || this.lv > 0.02 || Math.abs(this.reveal - this.revealTarget) > 0.001;
    const cap = Math.min(this.cfg.fps, active ? (this.light ? 30 : 60) : (this.light ? 12 : 30));   // v0.18.1 가볍게: 대기 12fps·움직일 때 30fps
    const dtm = now - this.last;
    if (dtm < 1000 / cap - 2) { this.kick(); return; }
    const dt = Math.min(0.1, dtm / 1000); this.last = now;
    this.fpsLog.push(dt); if (this.fpsLog.length > 90) this.fpsLog.shift();
    this.fps = this.fpsLog.length / this.fpsLog.reduce((a, b) => a + b, 0);
    if (this.fpsLog.length >= 90 && active && this.fps < 22 && this.q !== "low" && this.onSlow) { this.fpsLog = []; this.onSlow(this.q === "high" ? "balanced" : "low"); return; }
    try { this.tick(dt, now / 1000); this.draw(); } catch (e) { this.onFail(e.message || String(e)); return; }
    this.kick();
  }
  // 상태·음성 입력 (아바타와 같은 인터페이스)
  setState(state, emotion) {
    const s = state === "analyzing" ? "thinking" : state;
    this.state = s;
    this.alert = (s === "alert" || emotion === "alert") ? 1 : (s === "speaking" && this.alert ? this.alert : 0);
    this.kick();
  }
  utterance(u) {
    this.utt = { ...u, t0: (u.t_start || this.now()) + (this.cfg2.latency || 0), ended: false };
    if (u.emotion === "alert" || u.kind === "alert_warning") this.alert = 1;
    this.kick();
  }
  utteranceEnd(m) { if (this.utt && (!m.id || m.id === this.utt.id)) this.utt.ended = true; }
  stopSpeaking() { if (this.utt) this.utt.ended = true; this.bands.fill(0); }
  setLevel(out) { this.levelOut = out || 0; }
  /** v0.9 인격 상태 → 흐름 속도·빛 세기를 ±10% 안에서만 (경고 색·상태 애니메이션은 그대로) */
  setWorking(on) { this.working = !!on; this.kick && this.kick(); }
  setMood(m) { if (!m) return; this.mood = { energy: Math.max(0.3, Math.min(1, +m.energy || 0.5)), tension: Math.max(0, Math.min(1, +m.tension || 0)) }; this.kick && this.kick(); }
  setMic(v) { this.micRaw = v || 0; if (this.state === "listening") this.kick(); }
  form() { this.revealTarget = 1; this.kick(); }
  dissolve() { this.revealTarget = 0; this.kick(); return new Promise((r) => setTimeout(r, 900)); }
  tick(dt, nowS) {
    const km = 1 - Math.exp(-dt / 2.5);       // 인격 상태 변화는 2.5초에 걸쳐 천천히
    this.moodS.energy += (this.mood.energy - this.moodS.energy) * km; this.moodS.tension += (this.mood.tension - this.moodS.tension) * km;
    const moodSpeed = 0.9 + 0.2 * this.moodS.energy + 0.08 * this.moodS.tension;
    this.t += dt * (0.6 + 0.4 * this.cfg2.motion) * moodSpeed;
    const k = 1 - Math.exp(-dt / 0.32);
    const talking = this.utt && !this.utt.ended;
    const st = talking ? "speaking" : this.state;   // 실제 소리가 나는 동안은 응답 상태로
    // v0.10: 작업 실행 중에는 대기 상태에서도 '생각' 흐름을 약하게(0.3) — 일하고 있다는 미세한 표시
    const tg = [st === "listening" ? 1 : 0, st === "thinking" ? 1 : (this.working && st !== "speaking" ? 0.3 : 0), st === "speaking" ? 1 : 0, this.alert ? 1 : 0];
    for (let i = 0; i < 4; i++) this.S[i] += (tg[i] - this.S[i]) * (i === 3 && tg[i] > this.S[i] ? 1 - Math.exp(-dt / 0.12) : k);
    // 실제 재생 중인 음성의 대역·크기 (서버가 재생 시각과 함께 보냄)
    let L = 0; const B = new Float32Array(8);
    const u = this.utt;
    if (u && !u.ended) {
      const fps = u.fps || 50, f = Math.floor((this.now() - u.t0) * fps);
      const env = u.envelope || [];
      if (f >= 0 && f < env.length) {
        L = env[f];
        const bb = u.bands && u.bands[f];
        if (bb) for (let i = 0; i < 8; i++) B[i] = bb[i];
        else for (let i = 0; i < 8; i++) B[i] = L * (0.7 - i * 0.05);
      } else if (f >= env.length) u.ended = true;
    } else if (this.levelOut > 0.02 && this.state === "speaking") {
      L = this.levelOut; for (let i = 0; i < 8; i++) B[i] = L * (0.6 - i * 0.04);
    }
    const att = 1 - Math.exp(-dt / 0.04), rel = 1 - Math.exp(-dt / 0.16);
    this.lv += (L - this.lv) * (L > this.lv ? att : rel);
    for (let i = 0; i < 8; i++) this.bands[i] += (B[i] - this.bands[i]) * (B[i] > this.bands[i] ? att : rel);
    this.mic += (this.micRaw - this.mic) * (this.micRaw > this.mic ? att : rel);
    if (this.state !== "speaking" && this.state !== "alert" && this.alert && !(u && !u.ended)) this.alert = 0;
    this.reveal += (this.revealTarget - this.reveal) * (1 - Math.exp(-dt / (this.revealTarget > this.reveal ? 0.45 : 0.25)));
  }
  draw() {
    const gl = this.gl, W = this.canvas.width, H = this.canvas.height, l = this.loc, c = this.cfg2;
    gl.viewport(0, 0, W, H); gl.clearColor(0, 0, 0, 0); gl.clear(gl.COLOR_BUFFER_BIT);
    gl.enable(gl.BLEND);
    if (this.dark) gl.blendFunc(gl.ONE, gl.ONE); else gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
    const aspect = W / H, R = 0.64 * c.size * Math.min(1, aspect * 0.92);
    const glow = c.glow * (0.94 + 0.12 * this.moodS.energy);
    const off = [c.x * 0.6, c.y * 0.5];
    const fw = Math.min(1, this.reveal * 1.4);
    // 배경 빛
    gl.useProgram(this.pB);
    gl.uniform1f(l.BuAspect, aspect); gl.uniform1f(l.BuLv, this.lv); gl.uniform1f(l.BuDark, this.dark ? 1 : 0); gl.uniform1f(l.BuGlow, glow);
    gl.uniform1f(l.BuR, R); gl.uniform1f(l.BuT, this.t); gl.uniform1f(l.BuFw, fw); gl.uniform4fv(l.BuS, this.S);
    gl.uniform2fv(l.BuOff, off); gl.uniform2f(l.BuBox, Math.min(1, R * 1.5 / aspect), Math.min(1, R * 1.1)); gl.uniform3fv(l.BuC2, this.c2); gl.uniform3fv(l.BuRed, this.red);
    const aP = gl.getAttribLocation(this.pB, "aP"); gl.bindBuffer(gl.ARRAY_BUFFER, this.bQ); gl.enableVertexAttribArray(aP); gl.vertexAttribPointer(aP, 2, gl.FLOAT, false, 0, 0);
    gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4); gl.disableVertexAttribArray(aP);
    // 가닥
    gl.useProgram(this.pL);
    gl.uniform1f(l.LuT, this.t); gl.uniform1f(l.LuLv, this.lv); gl.uniform1f(l.LuMic, this.mic); gl.uniform1f(l.LuR, R);
    gl.uniform1f(l.LuN, this.cfg.fil); gl.uniform1f(l.LuMotion, c.motion); gl.uniform1f(l.LuAspect, aspect); gl.uniform1f(l.LuReveal, this.reveal);
    gl.uniform1f(l.LuPx, (this.dark ? 1.6 : 1.25) * this.dpr / H * 2 * (H > 700 ? 1.25 : 1));
    gl.uniform4fv(l.LuS, this.S); gl.uniform1fv(l.LuB, this.bands); gl.uniform2fv(l.LuOff, off);
    gl.uniform1f(l.LuDark, this.dark ? 1 : 0); gl.uniform1f(l.LuGlow, glow); gl.uniform1f(l.LuFw, 1);
    gl.uniform3fv(l.LuC1, this.c1); gl.uniform3fv(l.LuC2, this.c2); gl.uniform3fv(l.LuRed, this.red);
    const at = (n, b) => { const a = gl.getAttribLocation(this.pL, n); gl.bindBuffer(gl.ARRAY_BUFFER, b); gl.enableVertexAttribArray(a); gl.vertexAttribPointer(a, 1, gl.FLOAT, false, 0, 0); return a; };
    const a1 = at("aU", this.bU), a2 = at("aV", this.bV), a3 = at("aId", this.bI);
    gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, this.bIdx);
    gl.drawElements(gl.TRIANGLES, this.nIdx, this.idx32 ? gl.UNSIGNED_INT : gl.UNSIGNED_SHORT, 0);
    for (const a of [a1, a2, a3]) gl.disableVertexAttribArray(a);
  }
  // 결정적 렌더(시연·테스트용): 실제 시간 대신 dt 로 진행
  manualFrame(dt, nowS) { this.tick(dt, nowS); this.draw(); }
  dispose() {
    this.disposed = true; this.running = false; if (this.raf) cancelAnimationFrame(this.raf);
    try { this.ro.disconnect(); this.themeObs.disconnect(); document.removeEventListener("visibilitychange", this.onVis); } catch (e) {}
    try { const x = this.gl.getExtension("WEBGL_lose_context"); if (x) x.loseContext(); } catch (e) {}
    if (this.canvas) this.canvas.remove();
  }
}
