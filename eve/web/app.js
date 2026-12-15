/* MOBILITY LAB EVE — 창 로직 (외부 라이브러리 없음, 오프라인 동작) */
"use strict";
const $ = (s) => document.querySelector(s);
const STATES = {
  idle: ["대기", "STANDBY"], listening: ["듣는 중", "LISTENING"],
  analyzing: ["분석 중", "ANALYZING"], speaking: ["응답 중", "SPEAKING"],
};
const COLORS = { idle: [143, 216, 255], listening: [83, 224, 161], analyzing: [182, 156, 255], speaking: [143, 216, 255] };
let status = null, ws = null, state = "idle", started = false;
let actx = null, analyser = null, freq = null, timeBuf = null, liveSrc = null; // liveSrc: 'mic' | 'tts' | 'synth'
let synthLevel = 0;

/* ---------------- 상태 ---------------- */
function setState(s) {
  state = s;
  document.body.dataset.state = s;
  $("#stateKo").textContent = STATES[s][0];
  $("#stateEn").textContent = STATES[s][1];
}

/* ---------------- 연결 ---------------- */
function connect() {
  ws = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws`);
  ws.onmessage = (e) => handle(JSON.parse(e.data));
  ws.onclose = () => { sys("엔진 연결이 끊겼습니다. 다시 연결하는 중…"); setTimeout(connect, 1500); };
}
function send(o) { if (ws && ws.readyState === 1) ws.send(JSON.stringify(o)); }

function handle(m) {
  switch (m.type) {
    case "hello": case "status": applyStatus(m.status); break;
    case "telemetry": renderTelemetry(m.data); break;
    case "alerts": renderAlerts(m.data, m.new || []); break;
    case "reply":
      addMsg("eve", m.data.text, `${engineLabel(m.data.engine)} · ${m.data.origin === "SIM" ? "가상 데이터" : m.data.origin === "LIVE" ? "실제 데이터" : "데이터 없음"}`);
      break;
    case "say": enqueueSpeech(m); break;
    case "state": if (m.state === "analyzing") setState("analyzing"); break;
  }
}
function engineLabel(e) {
  if (e === "guard") return "안전 규칙";
  if (e === "rules") return "내장 대화";
  if (e && e.startsWith("llm:")) return "AI " + e.slice(4);
  return e || "";
}

/* ---------------- 상태 표시 ---------------- */
function applyStatus(s) {
  status = s;
  $("#ver").textContent = s.version;
  const eng = $("#engines");
  const row = (k, ok, v, extra) => `<div class="eng"><span class="k">${k}</span><span class="v"><i class="dot ${ok ? "ok" : ""}"></i>${v}${extra ? `<span class="na">${extra}</span>` : ""}</span></div>`;
  const firstOk = (list) => list.find((x) => x.ok);
  const tts = firstOk(s.tts), stt = firstOk(s.stt);
  const na = (list) => list.filter((x) => !x.ok).map((x) => `${x.label}: ${x.detail}`).join("<br>");
  eng.innerHTML =
    row("대화", true, s.llm.ok ? `${s.llm.label} · ${s.llm.detail}` : "내장 규칙 대화 (오프라인)", s.llm.provider !== "none" && !s.llm.ok ? `${s.llm.label} 사용 불가: ${s.llm.detail}` : "") +
    row("음성 합성", !!tts, tts ? tts.label : "없음", na(s.tts)) +
    row("음색 변환", s.rvc.ok, s.rvc.ok ? `RVC · ${s.rvc.detail}` : `RVC ${s.rvc.detail}`) +
    row("음성 인식", !!stt, stt ? stt.label : "없음", na(s.stt)) +
    row("텔레메트리", true, s.telemetry.detail);
  $("#llmNote").textContent = `v${s.version}`;
  const scs = s.telemetry.scenarios || {};
  const box = $("#simBox");
  box.classList.toggle("hidden", !Object.keys(scs).length);
  $("#scnList").innerHTML = Object.entries(scs).map(([k, v]) =>
    `<button data-sc="${k}" class="${k === s.telemetry.scenario ? "on" : ""}">${v}</button>`).join("");
  updateMicAvailability();
}

function renderTelemetry(d) {
  const b = $("#dataBadge");
  const o = d.origin;
  b.className = "badge " + ({ SIM: "sim", LIVE: "live", MIXED: "mixed" }[o] || "none");
  b.textContent = { SIM: "가상 데이터 · 시험 모드", LIVE: "실제 데이터 · LIVE", MIXED: "가상+실제 혼재 — 확인 필요", NONE: "수신 데이터 없음" }[o] || o;
  $("#srcDetail").textContent = d.source_detail || "";
  if (status && d.scenario && status.telemetry.scenario !== d.scenario) {
    status.telemetry.scenario = d.scenario;
    document.querySelectorAll("#scnList button").forEach((x) => x.classList.toggle("on", x.dataset.sc === d.scenario));
  }
  const list = $("#vehList");
  if (!d.vehicles.length) { list.innerHTML = `<div class="empty">수신 중인 기체가 없습니다</div>`; return; }
  const f = (x, n = 0) => (x === null || x === undefined ? "-" : Number(x).toFixed(n));
  list.innerHTML = d.vehicles.map((v) => {
    const lv = alertLevelFor(v.vid);
    const bp = v.battery_pct ?? 0;
    const bc = bp <= 20 ? "var(--warn)" : bp <= 30 ? "var(--caution)" : "var(--ok)";
    return `<div class="veh ${v.stale ? "stale" : ""} ${lv ? "has-" + lv : ""}">
      <div class="veh-h"><span class="veh-id">${v.name}</span><span class="veh-org ${v.origin}">${v.origin}</span>
        <span class="veh-arm ${v.armed ? "on" : ""}">${v.armed ? "시동" : v.armed === false ? "꺼짐" : "?"}</span>
        <span class="veh-mode">${v.mode || "-"}</span></div>
      <div class="kv">
        <div><b>${f(v.alt_m)}<small>m</small></b><span>고도</span></div>
        <div><b>${f(v.groundspeed, 1)}<small>m/s</small></b><span>대지속도</span></div>
        <div><b>${f(v.battery_pct)}<small>%</small></b><span>배터리 ${f(v.battery_v, 1)}V</span></div>
        <div><b>${v.satellites ?? "-"}<small>${v.gps_fix_name || ""}</small></b><span>GPS 위성</span></div>
        <div><b>${f(v.link_pct)}<small>%</small></b><span>통신</span></div>
        <div><b>${f(v.wind_ms, 1)}<small>m/s</small></b><span>추정 풍속</span></div>
      </div>
      <div class="bar"><i style="width:${Math.max(0, Math.min(100, bp))}%;background:${bc}"></i></div>
      <div class="veh-foot"><span>HDG ${f(v.heading)}° · 홈 ${f(v.home_dist_m)}m</span><span class="age">${v.stale ? `수신 끊김 ${f(v.age_s)}s` : `${f(v.age_s, 1)}s`}</span></div>
    </div>`;
  }).join("");
}

let currentAlerts = [];
function alertLevelFor(vid) {
  const a = currentAlerts.filter((x) => x.vids.includes(vid));
  if (a.some((x) => x.level === "warning")) return "warn";
  if (a.some((x) => x.level === "caution")) return "caution";
  return "";
}
function renderAlerts(list, fresh) {
  currentAlerts = list;
  const n = list.filter((a) => a.level !== "info").length;
  $("#alertCount").textContent = `경고·주의 ${n}`;
  const el = $("#alertList");
  if (!list.length) { el.innerHTML = `<div class="empty">활성 경고 없음</div>`; return; }
  const t = (s) => new Date(s * 1000).toTimeString().slice(0, 8);
  el.innerHTML = list.map((a) =>
    `<div class="alert ${a.level}"><span class="t">${t(a.since)}</span><span class="lv">${a.level_ko}</span><span class="org ${a.origin}">${a.origin}</span><br>${esc(a.text)}</div>`).join("");
  fresh.filter((a) => a.level !== "info").forEach((a) => addMsg("eve alertmsg", `[${a.level_ko}] ${a.text}`, a.origin === "SIM" ? "관제 판단 · 가상 데이터" : "관제 판단 · 실제 데이터"));
}

/* ---------------- 대화 기록 ---------------- */
function esc(s) { return String(s).replace(/[&<>]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;" }[c])); }
function addMsg(cls, text, meta) {
  const d = document.createElement("div");
  d.className = "msg " + cls;
  d.innerHTML = esc(text) + (meta ? `<span class="meta">${esc(meta)} · ${new Date().toTimeString().slice(0, 5)}</span>` : "");
  const log = $("#log");
  log.appendChild(d);
  while (log.children.length > 120) log.removeChild(log.firstChild);
  log.scrollTop = log.scrollHeight;
}
function sys(t) { addMsg("sys", t); }

function ask(text) {
  text = text.trim();
  if (!text) return;
  stopSpeech();
  addMsg("user", text);
  setState("analyzing");
  send({ type: "ask", text });
}

/* ---------------- 오디오 ---------------- */
function ensureAudio() {
  if (actx) return;
  actx = new (window.AudioContext || window.webkitAudioContext)();
  analyser = actx.createAnalyser();
  analyser.fftSize = 1024;
  analyser.smoothingTimeConstant = 0.78;
  freq = new Uint8Array(analyser.frequencyBinCount);
  timeBuf = new Uint8Array(analyser.fftSize);
}

/* 음성 출력 큐: 경고는 응답보다 먼저, 진행 중인 일반 응답을 끊고 재생 */
const queue = []; let playing = null;
function enqueueSpeech(m) {
  if (m.kind === "alert" && m.level === "warning") {
    if (playing && playing.m.kind !== "alert") stopSpeech();
    queue.unshift(m);
  } else queue.push(m);
  if (!playing) playNext();
}
function stopSpeech() {
  queue.length = 0;
  if (playing) { try { playing.stop(); } catch (e) {} playing = null; }
  if (window.speechSynthesis) speechSynthesis.cancel();
  if (state === "speaking") setState("idle");
}
async function playNext() {
  const m = queue.shift();
  if (!m) { playing = null; if (state === "speaking") setState("idle"); return; }
  $("#caption").textContent = m.text;
  setState("speaking");
  const done = () => { playing = null; liveSrc = null; playNext(); };
  if (m.audio_url && actx) {
    try {
      const buf = await (await fetch(m.audio_url)).arrayBuffer();
      const ab = await actx.decodeAudioData(buf);
      const src = actx.createBufferSource();
      src.buffer = ab;
      src.connect(analyser); analyser.connect(actx.destination);
      liveSrc = "tts";
      src.onended = () => { try { analyser.disconnect(actx.destination); } catch (e) {} done(); };
      playing = { m, stop: () => { src.onended = null; src.stop(); try { analyser.disconnect(actx.destination); } catch (e) {} liveSrc = null; } };
      src.start();
      return;
    } catch (e) { console.warn("오디오 재생 실패, 창 음성으로 대체", e); }
  }
  browserSpeak(m, done);
}

let koVoice = null;
function pickVoice() {
  if (!window.speechSynthesis) return null;
  const vs = speechSynthesis.getVoices().filter((v) => /^ko/i.test(v.lang));
  const pref = [/SunHi/i, /Heami/i, /Yuna/i, /Google/i, /female|여/i];
  for (const p of pref) { const v = vs.find((x) => p.test(x.name)); if (v) return v; }
  return vs[0] || null;
}
function browserSpeak(m, done) {
  if (!window.speechSynthesis) { done(); return; }
  koVoice = koVoice || pickVoice();
  const u = new SpeechSynthesisUtterance(m.speech || m.text);
  u.lang = "ko-KR"; if (koVoice) u.voice = koVoice;
  u.rate = 1.05; u.pitch = 1.08;
  liveSrc = "synth";
  u.onboundary = () => { synthLevel = 1; };
  u.onend = u.onerror = () => { liveSrc = null; done(); };
  playing = { m, stop: () => { u.onend = null; speechSynthesis.cancel(); liveSrc = null; } };
  speechSynthesis.speak(u);
}
if (window.speechSynthesis) speechSynthesis.onvoiceschanged = () => { koVoice = pickVoice(); };

/* ---------------- 마이크 ---------------- */
let micOn = false, micStream = null, micNode = null, proc = null, pcm = [], rec = null, vad = { spoke: false, quietSince: 0 };
function updateMicAvailability() {
  const btn = $("#micBtn");
  const can = status && (status.server_stt || "webkitSpeechRecognition" in window || "SpeechRecognition" in window);
  btn.classList.toggle("disabled", !can);
  btn.title = !status ? "" : status.server_stt ? "말하기 — 오프라인 음성 인식 (Space 길게 누르기 가능)"
    : can ? "말하기 — 창 음성 인식(인터넷 필요)" : "사용 가능한 음성 인식 엔진이 없습니다 (docs/VOICE.md)";
}
async function micStart() {
  if (micOn || $("#micBtn").classList.contains("disabled")) return;
  ensureAudio(); await actx.resume();
  stopSpeech();
  micOn = true; $("#micBtn").classList.add("on"); setState("listening");
  $("#caption").textContent = "말씀하세요…";
  try {
    micStream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } });
  } catch (e) { sys("마이크를 사용할 수 없습니다: " + e.message); return micStop(true); }
  micNode = actx.createMediaStreamSource(micStream);
  micNode.connect(analyser); liveSrc = "mic";
  if (status.server_stt) {
    pcm = []; vad = { spoke: false, quietSince: 0, t0: performance.now() };
    proc = actx.createScriptProcessor(4096, 1, 1);
    proc.onaudioprocess = (e) => {
      const d = e.inputBuffer.getChannelData(0); pcm.push(new Float32Array(d));
      let s = 0; for (let i = 0; i < d.length; i++) s += d[i] * d[i];
      const rms = Math.sqrt(s / d.length), now = performance.now();
      if (rms > 0.02) { vad.spoke = true; vad.quietSince = 0; } else if (vad.spoke && !vad.quietSince) vad.quietSince = now;
      if ((vad.spoke && vad.quietSince && now - vad.quietSince > 1200) || now - vad.t0 > 15000) micStop();
    };
    micNode.connect(proc); proc.connect(actx.destination);
  } else {
    const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
    rec = new SR(); rec.lang = "ko-KR"; rec.interimResults = true;
    rec.onresult = (e) => {
      const r = e.results[e.results.length - 1];
      $("#caption").textContent = r[0].transcript;
      if (r.isFinal) { const t = r[0].transcript; micStop(true); ask(t); }
    };
    rec.onerror = (e) => { sys("창 음성 인식 오류: " + e.error + (e.error === "network" ? " (인터넷 필요)" : "")); micStop(true); };
    rec.onend = () => { if (micOn) micStop(true); };
    rec.start();
  }
}
async function micStop(cancel = false) {
  if (!micOn) return;
  micOn = false; $("#micBtn").classList.remove("on");
  if (proc) { proc.disconnect(); proc.onaudioprocess = null; proc = null; }
  if (micNode) { try { micNode.disconnect(); } catch (e) {} micNode = null; }
  if (micStream) { micStream.getTracks().forEach((t) => t.stop()); micStream = null; }
  if (rec) { try { rec.stop(); } catch (e) {} rec = null; }
  liveSrc = null;
  if (cancel || !status.server_stt) { if (state === "listening") setState("idle"); return; }
  if (!vad.spoke) { setState("idle"); $("#caption").textContent = "음성이 감지되지 않았습니다."; return; }
  setState("analyzing"); $("#caption").textContent = "음성 인식 중…";
  const wav = encodeWav(pcm, actx.sampleRate, 16000);
  try {
    const r = await (await fetch("/api/stt", { method: "POST", body: wav, headers: { "Content-Type": "audio/wav" } })).json();
    if (r.ok && r.text) ask(r.text); else { setState("idle"); $("#caption").textContent = r.error || "알아듣지 못했습니다. 다시 말씀해 주세요."; }
  } catch (e) { setState("idle"); sys("음성 인식 요청 실패"); }
}
function encodeWav(chunks, inRate, outRate) {
  const len = chunks.reduce((a, c) => a + c.length, 0), all = new Float32Array(len);
  let o = 0; for (const c of chunks) { all.set(c, o); o += c.length; }
  const ratio = inRate / outRate, n = Math.floor(len / ratio), pcm16 = new Int16Array(n);
  for (let i = 0; i < n; i++) {
    const s0 = Math.floor(i * ratio), s1 = Math.min(len, Math.floor((i + 1) * ratio));
    let acc = 0; for (let j = s0; j < s1; j++) acc += all[j];
    const v = Math.max(-1, Math.min(1, acc / Math.max(1, s1 - s0))); pcm16[i] = v * 32767;
  }
  const buf = new ArrayBuffer(44 + n * 2), dv = new DataView(buf);
  const w = (p, s) => { for (let i = 0; i < s.length; i++) dv.setUint8(p + i, s.charCodeAt(i)); };
  w(0, "RIFF"); dv.setUint32(4, 36 + n * 2, true); w(8, "WAVEfmt "); dv.setUint32(16, 16, true);
  dv.setUint16(20, 1, true); dv.setUint16(22, 1, true); dv.setUint32(24, outRate, true); dv.setUint32(28, outRate * 2, true);
  dv.setUint16(32, 2, true); dv.setUint16(34, 16, true); w(36, "data"); dv.setUint32(40, n * 2, true);
  new Int16Array(buf, 44).set(pcm16);
  return new Blob([buf], { type: "audio/wav" });
}

/* ---------------- 애니메이션 ---------------- */
const core = $("#core"), cc = core.getContext("2d"), wave = $("#wave"), wc = wave.getContext("2d");
let col = [...COLORS.idle], lvl = 0, t0 = performance.now();
function fit(c) { const r = c.getBoundingClientRect(), d = devicePixelRatio || 1; if (c.width !== Math.round(r.width * d) || c.height !== Math.round(r.height * d)) { c.width = Math.round(r.width * d); c.height = Math.round(r.height * d); } return d; }
function level() {
  if (analyser && (liveSrc === "mic" || liveSrc === "tts")) {
    analyser.getByteTimeDomainData(timeBuf);
    let s = 0; for (let i = 0; i < timeBuf.length; i++) { const v = (timeBuf[i] - 128) / 128; s += v * v; }
    return Math.min(1, Math.sqrt(s / timeBuf.length) * 4.5);
  }
  if (liveSrc === "synth") { synthLevel *= 0.93; return 0.35 + 0.4 * synthLevel + 0.15 * Math.abs(Math.sin(performance.now() / 90)); }
  return 0;
}
function spectrum(n) {
  const out = new Array(n).fill(0);
  if (analyser && (liveSrc === "mic" || liveSrc === "tts")) {
    analyser.getByteFrequencyData(freq);
    for (let i = 0; i < n; i++) { const k = Math.floor(Math.pow(i / n, 1.6) * freq.length * 0.55); out[i] = freq[k] / 255; }
  } else {
    const t = performance.now() / 1000;
    for (let i = 0; i < n; i++) {
      const base = state === "idle" ? 0.05 + 0.04 * Math.sin(t * 1.3 + i * 0.35)
        : state === "analyzing" ? 0.12 + 0.12 * Math.max(0, Math.sin(t * 6 - i * 0.45))
        : 0.08 + lvl * (0.5 + 0.5 * Math.sin(t * 9 + i * 1.7) * Math.cos(t * 4.3 + i * 0.6));
      out[i] = Math.max(0, base);
    }
  }
  return out;
}
function frame(now) {
  const tgt = COLORS[state]; for (let i = 0; i < 3; i++) col[i] += (tgt[i] - col[i]) * 0.06;
  lvl += (level() - lvl) * 0.25;
  const rgb = (a) => `rgba(${col[0] | 0},${col[1] | 0},${col[2] | 0},${a})`;
  const d = fit(core), W = core.width, H = core.height, cx = W / 2, cy = H / 2, R = Math.min(W, H) * 0.36;
  const t = (now - t0) / 1000;
  cc.clearRect(0, 0, W, H);
  // 바깥 눈금 링
  cc.save(); cc.translate(cx, cy);
  cc.rotate(t * 0.05);
  for (let i = 0; i < 120; i++) {
    const a = (i / 120) * Math.PI * 2, long = i % 10 === 0;
    cc.strokeStyle = rgb(long ? 0.55 : 0.18); cc.lineWidth = d * (long ? 1.6 : 1);
    cc.beginPath(); cc.moveTo(Math.cos(a) * R * 1.18, Math.sin(a) * R * 1.18);
    cc.lineTo(Math.cos(a) * R * (long ? 1.25 : 1.215), Math.sin(a) * R * (long ? 1.25 : 1.215)); cc.stroke();
  }
  cc.restore();
  // 회전 호 (분석 중엔 빠르게 스캔)
  const sp = state === "analyzing" ? 2.4 : state === "listening" ? 0.9 : 0.35;
  for (let k = 0; k < 3; k++) {
    cc.strokeStyle = rgb(0.5 - k * 0.12); cc.lineWidth = d * (2.2 - k * 0.5);
    cc.beginPath();
    const st = t * sp * (k % 2 ? -1 : 1) + k * 2.1;
    cc.arc(cx, cy, R * (1.06 - k * 0.07), st, st + (state === "analyzing" ? 1.6 : 0.9) + k * 0.3);
    cc.stroke();
  }
  // 극좌표 파형
  const N = 160, sp2 = spectrum(64), rr = R * 0.62;
  cc.beginPath();
  for (let i = 0; i <= N; i++) {
    const a = (i / N) * Math.PI * 2, k = Math.floor((i < N / 2 ? i : N - i) / (N / 2) * 63);
    const amp = sp2[k] * R * 0.38 * (0.6 + lvl) + Math.sin(a * 6 + t * 2) * R * 0.012;
    const r = rr + amp;
    const x = cx + Math.cos(a - Math.PI / 2) * r, y = cy + Math.sin(a - Math.PI / 2) * r;
    i ? cc.lineTo(x, y) : cc.moveTo(x, y);
  }
  cc.closePath();
  cc.strokeStyle = rgb(0.9); cc.lineWidth = d * 1.6; cc.shadowColor = rgb(0.8); cc.shadowBlur = 18 * d; cc.stroke(); cc.shadowBlur = 0;
  // 안쪽 구체
  const breathe = state === "idle" ? 0.03 * Math.sin(t * 1.4) : 0;
  const ir = R * (0.5 + breathe + lvl * 0.07);
  const g = cc.createRadialGradient(cx, cy - ir * 0.3, ir * 0.1, cx, cy, ir);
  g.addColorStop(0, rgb(0.32)); g.addColorStop(0.7, rgb(0.08)); g.addColorStop(1, rgb(0));
  cc.fillStyle = g; cc.beginPath(); cc.arc(cx, cy, ir, 0, Math.PI * 2); cc.fill();
  cc.strokeStyle = rgb(0.25); cc.lineWidth = d; cc.beginPath(); cc.arc(cx, cy, R * 0.5, 0, Math.PI * 2); cc.stroke();
  // 아래 막대 파형
  const d2 = fit(wave), w = wave.width, h = wave.height, n = 72, bars = spectrum(n), bw = w / n;
  wc.clearRect(0, 0, w, h);
  for (let i = 0; i < n; i++) {
    const m = bars[(i < n / 2 ? n / 2 - 1 - i : i - n / 2) * 2 % n];
    const bh = Math.max(2 * d2, m * h * 0.9 * (0.5 + lvl));
    wc.fillStyle = rgb(0.35 + m * 0.6);
    wc.fillRect(i * bw + bw * 0.25, (h - bh) / 2, bw * 0.5, bh);
  }
  requestAnimationFrame(frame);
}

/* ---------------- 이벤트 ---------------- */
$("#askForm").addEventListener("submit", (e) => { e.preventDefault(); const i = $("#askInput"); ask(i.value); i.value = ""; });
document.querySelectorAll(".chips button").forEach((b) => b.addEventListener("click", () => ask(b.dataset.q)));
$("#scnList").addEventListener("click", async (e) => {
  const sc = e.target.dataset.sc; if (!sc) return;
  await fetch("/api/sim/scenario", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ scenario: sc }) });
  sys(`시험 시나리오 변경: ${e.target.textContent} (가상 데이터)`); send({ type: "status" });
});
$("#micBtn").addEventListener("click", () => (micOn ? micStop() : micStart()));
let spaceDown = false;
document.addEventListener("keydown", (e) => {
  if (e.code === "Space" && document.activeElement !== $("#askInput") && !spaceDown && started) { spaceDown = true; e.preventDefault(); micStart(); }
  if (e.code === "Escape") { stopSpeech(); micStop(true); }
});
document.addEventListener("keyup", (e) => { if (e.code === "Space" && spaceDown) { spaceDown = false; e.preventDefault(); micStop(); } });
$("#startBtn").addEventListener("click", async () => {
  ensureAudio(); await actx.resume(); started = true;
  $("#boot").classList.add("gone");
  send({ type: "greet" });
});
setInterval(() => { $("#clock").textContent = new Date().toTimeString().slice(0, 8); }, 500);
setInterval(() => send({ type: "status" }), 15000);
setState("idle");
connect();
requestAnimationFrame(frame);
if (new URLSearchParams(location.search).has("nosplash")) { $("#boot").classList.add("gone"); started = true; }
