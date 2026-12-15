/* MOBILITY LAB EVE v0.2 — 창(표시 전용). 음성 입출력은 엔진이 직접 처리하고, 창은 상태·파형·대화를 보여 줍니다. */
"use strict";
const $ = (s) => document.querySelector(s);
const $$ = (s) => [...document.querySelectorAll(s)];
const STATES = {
  idle: ["대기", "STANDBY"], listening: ["듣는 중", "LISTENING"], analyzing: ["분석 중", "ANALYZING"],
  speaking: ["응답 중", "SPEAKING"], alert: ["경고", "ALERT"],
};
const COLORS = { idle: [143, 216, 255], listening: [83, 224, 161], analyzing: [182, 156, 255], speaking: [143, 216, 255], alert: [255, 77, 94] };
let status = null, ws = null, state = "idle", settings = null;
let lvIn = 0, lvOut = 0, lvAt = 0;           // 엔진이 보낸 실제 음성 크기
let actx = null, analyser = null, freq = null, timeBuf = null, winAudio = false; // 창 재생 대체 경로

/* ---------------- 상태 ---------------- */
function setState(s) {
  if (!STATES[s]) return;
  state = s;
  document.body.dataset.state = s;
  $("#stateKo").textContent = STATES[s][0];
  $("#stateEn").textContent = STATES[s][1];
  $("#stopBtn").classList.toggle("hidden", s !== "speaking");
}
function toast(t, err) { const e = $("#toast"); e.textContent = t; e.className = "toast on" + (err ? " err" : ""); clearTimeout(e._t); e._t = setTimeout(() => (e.className = "toast"), 3500); }

/* ---------------- 연결 ---------------- */
function connect() {
  ws = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws`);
  ws.onmessage = (e) => handle(JSON.parse(e.data));
  ws.onopen = () => { $("#bootMsg").textContent = "준비 완료"; setTimeout(() => $("#boot").classList.add("gone"), 600); };
  ws.onclose = () => { $("#sysNote").textContent = "엔진 연결 끊김 — 재연결 중"; setTimeout(connect, 1500); };
}
function send(o) { if (ws && ws.readyState === 1) ws.send(JSON.stringify(o)); }
async function api(path, body) {
  const r = await fetch(path, body === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(j.detail || j.error || r.statusText);
  return j;
}

function handle(m) {
  switch (m.type) {
    case "hello":
      applyStatus(m.status); (m.history || []).forEach(histItem); setState(m.status.state || "idle"); break;
    case "status": applyStatus(m.status); break;
    case "telemetry": renderTelemetry(m.data); break;
    case "alerts": renderAlerts(m.data, m.new || []); break;
    case "state": setState(m.state); break;
    case "level": lvIn = m.in; lvOut = m.out; lvAt = performance.now(); break;
    case "user": addMsg("user" + (m.source === "voice" ? " voice" : ""), m.text); $("#subtitle").textContent = ""; break;
    case "reply":
      addMsg("eve", m.data.text, `${engineLabel(m.data.engine)} · ${originKo(m.data.origin)}`, m.data.origin);
      $("#caption").textContent = m.data.text; break;
    case "speaking":
      if (m.text) $("#caption").textContent = m.text;
      voiceTag(m);
      break;
    case "event": addMsg("event " + (m.level || ""), m.text); break;
    case "partial": $("#subtitle").className = "subtitle"; $("#subtitle").textContent = m.text ? `“${m.text}”` : ""; break;
    case "heard":
      $("#subtitle").className = "subtitle" + (m.ignored ? " ignored" : "");
      $("#subtitle").textContent = m.ignored ? `${m.text}  (호출어 없음)` : `“${m.text}”`;
      if (m.ignored) setTimeout(() => { if ($("#subtitle").classList.contains("ignored")) $("#subtitle").textContent = ""; }, 2500);
      break;
    case "mic": if ("awake" in m && status) { status.awake = m.awake; renderMic(); } break;
    case "say":
      voiceTag(m);
      windowSpeak(m); break;
    case "stop_audio": stopWindowAudio(); break;
    case "voice_error":
      $("#voiceTag").innerHTML = `<span class="err">● 음성 출력 안 됨</span> · ${esc(m.error)}`;
      addMsg("event warning", `음성 출력 안 됨: ${m.error}`);
      break;
    case "error": toast(`${m.where}: ${m.msg}`, true); break;
  }
}
const VOICE_KO = { winter: "변환 음성", base: "기본 음성", beep: "경보음", window: "창 음성" };
function voiceTag(m) {
  const nm = status && status.rvc.model ? status.rvc.model.replace(/\.pth$/i, "") : "변환";
  const label = m.voice === "winter" ? `<b>● ${esc(nm)} 음색</b>` : `<span class="base">● ${VOICE_KO[m.voice] || "음성"}</span>`;
  $("#voiceTag").innerHTML = `${label} · ${esc(m.why || "")}`;
  // 방금 나온 이브 답변 말풍선에도 표시
  const last = [...document.querySelectorAll(".msg.eve")].pop();
  if (last && m.kind === "reply" && !last.querySelector(".vb")) {
    const b = document.createElement("span"); b.className = "vb " + (m.voice === "winter" ? "ok" : "warn");
    b.textContent = m.voice === "winter" ? `${nm} 음색` : VOICE_KO[m.voice] || "";
    last.appendChild(b);
  }
}
const originKo = (o) => (o === "SIM" ? "가상 데이터" : o === "LIVE" ? "실제 데이터" : "데이터 없음");
function engineLabel(e) {
  if (e === "guard") return "안전 규칙";
  if (e === "rules") return "내장 대화";
  if (e && e.startsWith("llm:")) return "AI " + e.slice(4);
  return e || "";
}

/* ---------------- 상태 표시 ---------------- */
function applyStatus(s) {
  status = s; settings = s.settings;
  applyTheme(settings.general.theme);
  renderMic();
  const rv = s.rvc, tts = s.tts.find((x) => x.ok && x.name !== "browser");
  const stt = s.stt.find((x) => x.ok);
  s.voice_stats = s.voice_stats || {}; ["winter","winter_cached","alert_fallback","base","beep","error"].forEach((k) => (s.voice_stats[k] = s.voice_stats[k] || 0));
  s.prewarm = s.prewarm || { done: 0, total: 0, failed: 0, cached: 0 };
  const dot = (ok, mid) => `<i class="dot ${ok ? "ok" : ""}" style="${mid ? "background:var(--caution)" : ""}"></i>`;
  const rvTxt = { ready: rv.detail, loading: rv.detail, off: "꺼짐 · " + rv.detail, error: rv.detail }[rv.state] || rv.detail;
  $("#engines").innerHTML = [
    ["음성", dot(!!tts), (tts ? tts.label : "창 내장 음성(대체)") + (s.last_tts && s.last_tts !== "-" ? ` <small>· 최근 ${s.last_tts}</small>` : "")],
    ["음색", dot(rv.state === "ready", rv.state === "loading"), rvTxt + (rv.rtf ? ` <small>· 변환 속도 ×${rv.rtf}</small>` : "") +
      (s.voice_strict ? `<br><small>항상 같은 목소리 · 경고 음성 사전 생성 ${s.prewarm.done}/${s.prewarm.total}${s.prewarm.failed ? ` (실패 ${s.prewarm.failed})` : ""} · 저장 ${s.prewarm.cached}개</small>` : "") +
      `<br><small>출력: 변환 ${s.voice_stats.winter + s.voice_stats.winter_cached} · 기본 대체 ${s.voice_stats.alert_fallback + s.voice_stats.base} · 경보음 ${s.voice_stats.beep} · 실패 ${s.voice_stats.error}</small>`],
    ["인식", dot(!!stt), stt ? stt.detail : "없음"],
    ["대화", dot(true), s.llm.ok ? `${s.llm.label}` : "내장 규칙 대화 (오프라인)"],
    ["출력", dot(s.audio.output === "system"), s.audio.output === "system" ? "엔진 직접 재생" : "창에서 재생 (오디오 장치 모듈 없음)"],
    ["데이터", dot(true), s.telemetry.detail],
  ].map(([k, d, v]) => `<div class="eng"><span class="k">${k}</span><span class="v">${d}${v}</span></div>`).join("") +
    (s.voice_last_error ? `<div class="eng"><span class="k">최근 오류</span><span class="v" style="color:var(--caution)">${esc(s.voice_last_error)}</span></div>` : "");
  $("#sysNote").textContent = `v${s.version}`;
  const scs = s.telemetry.scenarios || {};
  $("#simBox").classList.toggle("hidden", !Object.keys(scs).length);
  $("#scnList").innerHTML = Object.entries(scs).map(([k, v]) => `<button data-sc="${k}" class="${k === s.telemetry.scenario ? "on" : ""}">${v}</button>`).join("");
  $("#askInput").placeholder = `${s.settings.general.assistant_name || "이브"}에게 물어보세요 — 예) 1번 기체 배터리 어때?`;
  if (!$("#settings").classList.contains("hidden")) fillSettings(false);
}
function renderMic() {
  if (!status) return;
  const mode = settings.mic.mode, seg = $("#micSeg");
  seg.dataset.mode = mode;
  $$("#micSeg button").forEach((b) => b.classList.toggle("on", b.dataset.mode === mode));
  const ms = $("#micStatus"), a = status.audio;
  let cls = "", txt;
  if (mode === "off") txt = "마이크 꺼짐 · 텍스트 대화·경고 안내는 유지";
  else if (!a.mic_available) { cls = "err"; txt = "마이크 사용 불가 — 오디오 장치 모듈 없음"; }
  else if (a.mic_error) { cls = "err"; txt = a.mic_error; }
  else if (mode === "auto") {
    cls = "live";
    txt = settings.mic.wake_word && !status.awake ? "자동 감지 중 · ‘이브야’라고 부르세요" : "자동 감지 중 · 바로 말씀하세요";
    if (status.awake) cls += " awake";
  } else txt = "누르고 말하기 · 마이크 버튼 또는 Space";
  ms.className = "mic-status " + cls; ms.querySelector("span").textContent = txt;
  $("#micBtn").classList.toggle("disabled", mode === "off" || !a.mic_available);
}

function renderTelemetry(d) {
  const b = $("#dataBadge"), o = d.origin;
  b.className = "badge " + ({ SIM: "sim", LIVE: "live", MIXED: "mixed" }[o] || "none");
  b.textContent = { SIM: "가상 데이터 · 시험 모드", LIVE: "실제 데이터 · LIVE", MIXED: "가상+실제 혼재", NONE: "수신 데이터 없음" }[o] || o;
  $("#srcDetail").textContent = d.source_detail || "";
  if (status && d.scenario && status.telemetry.scenario !== d.scenario) {
    status.telemetry.scenario = d.scenario;
    $$("#scnList button").forEach((x) => x.classList.toggle("on", x.dataset.sc === d.scenario));
  }
  const list = $("#vehList");
  if (!d.vehicles.length) { list.innerHTML = `<div class="empty">수신 중인 기체가 없습니다</div>`; return; }
  const f = (x, n = 0) => (x === null || x === undefined ? "-" : Number(x).toFixed(n));
  list.innerHTML = d.vehicles.map((v) => {
    const lv = alertLevelFor(v.vid), bp = v.battery_pct ?? 0;
    const bc = bp <= 20 ? "var(--warn)" : bp <= 30 ? "var(--caution)" : "var(--ok)";
    const ekf = v.ekf_ok === false ? `<span style="color:var(--warn)">EKF 불량</span>` : v.ekf_ok ? "EKF 정상" : "";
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
      <div class="veh-foot"><span>HDG ${f(v.heading)}° · 홈 ${f(v.home_dist_m)}m ${ekf ? "· " + ekf : ""}</span><span class="age">${v.stale ? `수신 끊김 ${f(v.age_s)}s` : `${f(v.age_s, 1)}s`}</span></div>
    </div>`;
  }).join("");
}
let currentAlerts = [];
function alertLevelFor(vid) {
  const a = currentAlerts.filter((x) => x.vids.includes(vid));
  return a.some((x) => x.level === "warning") ? "warn" : a.some((x) => x.level === "caution") ? "caution" : "";
}
function renderAlerts(list, fresh) {
  currentAlerts = list;
  $("#alertCount").textContent = `경고·주의 ${list.filter((a) => a.level !== "info").length}`;
  const el = $("#alertList");
  if (!list.length) { el.innerHTML = `<div class="empty">활성 경고 없음</div>`; return; }
  const t = (s) => new Date(s * 1000).toTimeString().slice(0, 8);
  el.innerHTML = list.map((a) => `<div class="alert ${a.level}"><span class="t">${t(a.since)}</span><span class="lv">${a.level_ko}</span><span class="org ${a.origin}">${a.origin}</span><br>${esc(a.text)}</div>`).join("");
  fresh.filter((a) => a.level !== "info").forEach((a) => addMsg("event " + a.level, `[${a.level_ko}] ${a.text}`, null, a.origin));
}

/* ---------------- 대화 기록 ---------------- */
function esc(s) { return String(s).replace(/[&<>]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;" }[c])); }
function addMsg(cls, text, meta, origin, when) {
  const d = document.createElement("div");
  d.className = "msg " + cls;
  const tm = (when ? new Date(when * 1000) : new Date()).toTimeString().slice(0, 5);
  d.innerHTML = (origin === "SIM" && cls.startsWith("event") ? `<span class="badge-sim">SIM</span>` : "") + esc(text) +
    (meta ? `<span class="meta">${esc(meta)} · ${tm}</span>` : "");
  const log = $("#log");
  const stick = log.scrollHeight - log.scrollTop - log.clientHeight < 60;
  log.appendChild(d);
  while (log.children.length > 200) log.removeChild(log.firstChild);
  if (stick) log.scrollTop = log.scrollHeight;
}
function histItem(h) {
  if (h.role === "user") addMsg("user" + (h.source === "voice" ? " voice" : ""), h.text, null, null, h.t);
  else if (h.role === "eve") addMsg("eve", h.text, `${engineLabel(h.engine)} · ${originKo(h.origin)}`, h.origin, h.t);
  else addMsg("event " + (h.level || ""), h.role === "alert" ? `[${h.level === "warning" ? "경고" : "주의"}] ${h.text}` : h.text, null, h.origin, h.t);
}
function ask(text) { text = text.trim(); if (text) send({ type: "ask", text }); }

/* ---------------- 창 재생 (엔진에 오디오 장치가 없을 때만) ---------------- */
function ensureAudio() {
  if (actx) return;
  actx = new (window.AudioContext || window.webkitAudioContext)();
  analyser = actx.createAnalyser(); analyser.fftSize = 1024; analyser.smoothingTimeConstant = 0.78;
  freq = new Uint8Array(analyser.frequencyBinCount); timeBuf = new Uint8Array(analyser.fftSize);
}
const wq = []; let wPlaying = null;
function windowSpeak(m) { if (m.kind && m.kind.startsWith("alert") && wPlaying && !wPlaying.m.kind.startsWith("alert")) stopWindowAudio(); wq.push(m); if (!wPlaying) wNext(); }
function stopWindowAudio() { wq.length = 0; if (wPlaying) { try { wPlaying.stop(); } catch (e) {} wPlaying = null; } if (window.speechSynthesis) speechSynthesis.cancel(); winAudio = false; }
async function wNext() {
  const m = wq.shift();
  if (!m) { wPlaying = null; winAudio = false; send({ type: "window_audio_end" }); return; }
  $("#caption").textContent = m.text; setState("speaking");
  const done = () => { wPlaying = null; winAudio = false; wNext(); };
  try {
    ensureAudio(); await actx.resume();
    if (m.audio_url) {
      const ab = await actx.decodeAudioData(await (await fetch(m.audio_url)).arrayBuffer());
      const src = actx.createBufferSource(); src.buffer = ab;
      const g = actx.createGain(); g.gain.value = settings ? settings.voice.volume : 0.9;
      src.connect(g); g.connect(analyser); analyser.connect(actx.destination);
      winAudio = true; src.onended = done; wPlaying = { m, stop: () => { src.onended = null; src.stop(); } }; src.start(); return;
    }
  } catch (e) { console.warn(e); }
  if (!window.speechSynthesis) return done();
  const u = new SpeechSynthesisUtterance(m.speech || m.text); u.lang = "ko-KR";
  const v = speechSynthesis.getVoices().find((x) => /^ko/i.test(x.lang)); if (v) u.voice = v;
  u.onend = u.onerror = done; wPlaying = { m, stop: () => { u.onend = null; speechSynthesis.cancel(); } };
  speechSynthesis.speak(u);
}

/* ---------------- 애니메이션: 실제 음성 크기로 움직임 ---------------- */
const core = $("#core"), cc = core.getContext("2d"), wave = $("#wave"), wc = wave.getContext("2d");
let col = [...COLORS.idle], lvl = 0, t0 = performance.now();
const hist = new Array(96).fill(0);
function fit(c) { const r = c.getBoundingClientRect(), d = devicePixelRatio || 1; if (c.width !== Math.round(r.width * d) || c.height !== Math.round(r.height * d)) { c.width = Math.round(r.width * d); c.height = Math.round(r.height * d); } return d; }
function liveLevel() {
  if (winAudio && analyser) {
    analyser.getByteTimeDomainData(timeBuf); let s = 0;
    for (let i = 0; i < timeBuf.length; i++) { const v = (timeBuf[i] - 128) / 128; s += v * v; }
    return Math.min(1, Math.sqrt(s / timeBuf.length) * 4.5);
  }
  if (performance.now() - lvAt > 400) return 0;
  return state === "speaking" ? lvOut : Math.max(lvIn, lvOut * 0.3);
}
function frame(now) {
  const tgt = COLORS[state]; for (let i = 0; i < 3; i++) col[i] += (tgt[i] - col[i]) * 0.07;
  const raw = liveLevel(); lvl += (raw - lvl) * (raw > lvl ? 0.45 : 0.12);
  hist.push(lvl); hist.shift();
  const rgb = (a) => `rgba(${col[0] | 0},${col[1] | 0},${col[2] | 0},${a})`;
  const d = fit(core), W = core.width, H = core.height, cx = W / 2, cy = H / 2, R = Math.min(W, H) * 0.36, t = (now - t0) / 1000;
  cc.clearRect(0, 0, W, H);
  cc.save(); cc.translate(cx, cy); cc.rotate(t * 0.04);
  for (let i = 0; i < 120; i++) {
    const a = (i / 120) * Math.PI * 2, long = i % 10 === 0;
    cc.strokeStyle = rgb(long ? 0.5 : 0.16); cc.lineWidth = d * (long ? 1.5 : 1);
    cc.beginPath(); cc.moveTo(Math.cos(a) * R * 1.18, Math.sin(a) * R * 1.18); cc.lineTo(Math.cos(a) * R * (long ? 1.25 : 1.215), Math.sin(a) * R * (long ? 1.25 : 1.215)); cc.stroke();
  }
  cc.restore();
  const sp = { analyzing: 2.4, listening: 0.9, alert: 1.6 }[state] || 0.3;
  for (let k = 0; k < 3; k++) {
    cc.strokeStyle = rgb(0.5 - k * 0.12); cc.lineWidth = d * (2.2 - k * 0.5); cc.beginPath();
    const st = t * sp * (k % 2 ? -1 : 1) + k * 2.1; cc.arc(cx, cy, R * (1.06 - k * 0.07), st, st + (state === "analyzing" ? 1.6 : 0.9) + k * 0.3); cc.stroke();
  }
  // 극좌표 파형 — 최근 음성 크기 이력으로 그림
  const N = 180, rr = R * 0.62; cc.beginPath();
  for (let i = 0; i <= N; i++) {
    const a = (i / N) * Math.PI * 2, k = hist[Math.floor(Math.abs(Math.sin(a * 1.5)) * (hist.length - 1))];
    const ripple = Math.sin(a * 7 + t * 3) * 0.5 + Math.sin(a * 13 - t * 5) * 0.3;
    const idle = state === "idle" ? 0.012 * Math.sin(a * 4 + t * 1.2) : state === "analyzing" ? 0.03 * Math.max(0, Math.sin(a * 3 - t * 6)) : 0;
    const r = rr * (1 + idle + k * (0.22 + 0.12 * ripple));
    const x = cx + Math.cos(a - Math.PI / 2) * r, y = cy + Math.sin(a - Math.PI / 2) * r;
    i ? cc.lineTo(x, y) : cc.moveTo(x, y);
  }
  cc.closePath(); cc.strokeStyle = rgb(0.9); cc.lineWidth = d * 1.6; cc.shadowColor = rgb(0.8); cc.shadowBlur = 18 * d; cc.stroke(); cc.shadowBlur = 0;
  const ir = R * (0.5 + (state === "idle" ? 0.025 * Math.sin(t * 1.4) : 0) + lvl * 0.08);
  const g = cc.createRadialGradient(cx, cy - ir * 0.3, ir * 0.1, cx, cy, ir);
  g.addColorStop(0, rgb(0.3)); g.addColorStop(0.7, rgb(0.07)); g.addColorStop(1, rgb(0));
  cc.fillStyle = g; cc.beginPath(); cc.arc(cx, cy, ir, 0, Math.PI * 2); cc.fill();
  // 아래 막대: 시간축 파형 (오른쪽이 최신)
  const d2 = fit(wave), w = wave.width, h = wave.height, n = hist.length, bw = w / n;
  wc.clearRect(0, 0, w, h);
  for (let i = 0; i < n; i++) {
    const m = hist[i], bh = Math.max(2 * d2, m * h * 0.95);
    wc.fillStyle = rgb(0.25 + m * 0.7); wc.fillRect(i * bw + bw * 0.25, (h - bh) / 2, bw * 0.5, bh);
  }
  requestAnimationFrame(frame);
}

/* ---------------- 설정 화면 ---------------- */
function getK(k) { const [a, b] = k.split("."); return settings[a][b]; }
async function fillSettings(withDevices = true) {
  $$("#settings [data-k]").forEach((el) => {
    if (document.activeElement === el) return;
    let v = getK(el.dataset.k);
    if (el.dataset.list !== undefined) v = (v || []).join(",");
    if (el.type === "checkbox") el.checked = !!v;
    else if (el.tagName === "SELECT" && el.id && /Dev$/.test(el.id)) return;
    else el.value = v ?? "";
    const o = el.parentElement.querySelector("output"); if (o) o.textContent = el.value;
  });
  const rv = status.rvc, st = rv.state;
  const cls = { ready: "ok", loading: "mid", error: "bad", off: "mid" }[st];
  $("#voiceCard").innerHTML = `<b>현재 음성</b><br>기본 음성: ${esc((status.tts.find((x) => x.ok && x.name !== "browser") || { label: "창 내장 음성(대체)" }).label)}<br>
    음색 변환: <span class="${cls}">${esc(rv.detail)}</span>${rv.last_ms ? ` · 최근 변환 ${(rv.last_ms / 1000).toFixed(1)}초` : ""}<br>
    <span class="hint">${status.voice_strict ? "항상 같은 목소리 모드 — 대화·안내·경고 모두 변환 음성. " : "음색 변환을 쓰지 않는 중 — 기본 음성으로 말합니다. "}경고 음성 사전 생성 ${status.prewarm.done}/${status.prewarm.total}, 저장된 변환 음성 ${status.prewarm.cached}개.</span>`;
  $("#llmState").textContent = `현재: ${status.llm.label} — ${status.llm.ok ? "연결됨" : status.llm.detail}`;
  if (withDevices) {
    try {
      const v = await api("/api/voices");
      $("#voiceDir").textContent = `보관 위치: ${v.dir} (배포본에 포함되지 않음)`;
      $("#rvcModelSel").innerHTML = `<option value="">(자동: 폴더의 첫 모델)</option>` + v.models.map((m) => `<option>${esc(m)}</option>`).join("");
      $("#rvcModelSel").value = settings.voice.rvc_model || "";
      const dv = await api("/api/devices");
      const opt = (arr) => `<option value="">시스템 기본</option>` + arr.map((x) => `<option value="${esc(x.name)}">${esc(x.name)} (${esc(x.api)})</option>`).join("");
      $("#inDev").innerHTML = opt(dv.inputs); $("#outDev").innerHTML = opt(dv.outputs);
      $("#inDev").value = settings.mic.input_device || ""; $("#outDev").value = settings.voice.output_device || "";
      if (!dv.ok) { $("#inDev").title = $("#outDev").title = dv.error; }
    } catch (e) { toast(e.message, true); }
  }
  const s = status, rows = [
    ["버전", `MOBILITY LAB EVE v${s.version}`], ["실행 시간", `${Math.round(s.uptime_s / 60)}분`],
    ["기체 제어 권한", "없음 (조회·분석·안내 전용)"], ["데이터", s.telemetry.detail],
    ["음성 출력", s.audio.output === "system" ? "엔진 직접 재생" : "창 재생(대체) — " + (s.audio.out_error || "오디오 장치 모듈 없음")],
    ["마이크", s.audio.mic_available ? (s.audio.mic_open ? "열림" : "닫힘") + (s.audio.mic_error ? " — " + s.audio.mic_error : "") : "사용 불가"],
    ["음성 엔진", s.tts.map((x) => `${x.ok ? "●" : "○"} ${x.label}: ${x.detail}`).join("<br>")],
    ["음성 인식", s.stt.map((x) => `${x.ok ? "●" : "○"} ${x.label}: ${x.detail}`).join("<br>")],
    ["음색 변환", `${rv.state} — ${esc(rv.detail)}${rv.load_ms ? ` (로딩 ${(rv.load_ms / 1000).toFixed(1)}초)` : ""}`],
    ["최근 오류", (s.errors || []).map((e) => `${new Date(e.t * 1000).toTimeString().slice(0, 8)} ${esc(e.where)}: ${esc(e.msg)}`).join("<br>") || "없음"],
  ];
  $("#sysInfo").innerHTML = `<table>${rows.map(([k, v]) => `<tr><td>${k}</td><td>${v}</td></tr>`).join("")}</table>`;
}
function saveK(el) {
  const [a, b] = el.dataset.k.split(".");
  let v = el.type === "checkbox" ? el.checked : el.value;
  if (el.dataset.num !== undefined) v = Number(v);
  if (el.dataset.list !== undefined) v = v.split(",");
  if (v === "" && /device|rvc_model/.test(b)) v = b === "rvc_model" ? "" : null;
  api("/api/settings", { [a]: { [b]: v } }).then((d) => { settings = d; if (a === "general") applyTheme(d.general.theme); renderMic(); })
    .catch((e) => toast(e.message, true));
}
function applyTheme(t) {
  const sys = window.matchMedia && window.matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark";
  document.documentElement.dataset.theme = t === "system" ? sys : t || "dark";
}

/* ---------------- 이벤트 ---------------- */
$("#askForm").addEventListener("submit", (e) => { e.preventDefault(); const i = $("#askInput"); ask(i.value); i.value = ""; });
$$(".chips button").forEach((b) => b.addEventListener("click", () => ask(b.dataset.q)));
$("#scnList").addEventListener("click", async (e) => {
  const sc = e.target.dataset.sc; if (!sc) return;
  await api("/api/sim/scenario", { scenario: sc }); addMsg("event", `시험 시나리오: ${e.target.textContent} (가상 데이터)`); send({ type: "status" });
});
$$("#micSeg button").forEach((b) => b.addEventListener("click", () => {
  const mode = b.dataset.mode;
  api("/api/settings", { mic: { mode } }).then((d) => { settings = d; renderMic(); toast({ auto: "AUTO — 마이크가 항상 켜져 음성을 감지합니다", manual: "MANUAL — 누르는 동안만 듣습니다", off: "OFF — 마이크를 끕니다" }[mode]); });
}));
let ptt = false;
async function pttStart() {
  if (ptt || !settings || settings.mic.mode === "off" || $("#micBtn").classList.contains("disabled")) return;
  ptt = true; $("#micBtn").classList.add("ptt");
  try { await api("/api/mic/manual", { action: "start" }); } catch (e) { toast(e.message, true); ptt = false; $("#micBtn").classList.remove("ptt"); }
}
async function pttStop() { if (!ptt) return; ptt = false; $("#micBtn").classList.remove("ptt"); try { await api("/api/mic/manual", { action: "stop" }); } catch (e) {} }
$("#micBtn").addEventListener("mousedown", pttStart);
$("#micBtn").addEventListener("mouseup", pttStop);
$("#micBtn").addEventListener("mouseleave", pttStop);
$("#stopBtn").addEventListener("click", () => send({ type: "stop" }));
document.addEventListener("keydown", (e) => {
  const typing = ["INPUT", "SELECT", "TEXTAREA"].includes(document.activeElement.tagName);
  if (e.code === "Space" && !typing && !e.repeat) { e.preventDefault(); pttStart(); }
  if (e.code === "Escape") { if (!$("#settings").classList.contains("hidden")) $("#settings").classList.add("hidden"); else send({ type: "stop" }); }
});
document.addEventListener("keyup", (e) => { if (e.code === "Space") pttStop(); });
$("#themeBtn").addEventListener("click", () => {
  const nt = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
  applyTheme(nt); api("/api/settings", { general: { theme: nt } }).then((d) => (settings = d));
});
$("#settingsBtn").addEventListener("click", () => { $("#settings").classList.remove("hidden"); fillSettings(true); });
$("#settings").addEventListener("click", (e) => { if (e.target.id === "settings" || e.target.dataset.close !== undefined) $("#settings").classList.add("hidden"); });
$$(".tabs button").forEach((b) => b.addEventListener("click", () => {
  $$(".tabs button").forEach((x) => x.classList.toggle("on", x === b));
  $$(".tab-pages section").forEach((p) => p.classList.toggle("on", p.dataset.page === b.dataset.tab));
}));
$$("#settings [data-k]").forEach((el) => {
  el.addEventListener("change", () => saveK(el));
  if (el.type === "range") el.addEventListener("input", () => { const o = el.parentElement.querySelector("output"); if (o) o.textContent = el.value; });
});
$("#voiceTest").addEventListener("click", () => api("/api/voice/test", {}).then(() => toast("음성 시험 중…")));
$("#cacheClear").addEventListener("click", () => api("/api/voice/cache/clear", {}).then(() => toast("음성 캐시를 비우고 경고 문구를 다시 준비합니다")));
$("#voiceFile").addEventListener("change", async (e) => {
  for (const f of e.target.files) {
    toast(`${f.name} 복사 중…`);
    const r = await fetch(`/api/voices/upload?name=${encodeURIComponent(f.name)}`, { method: "POST", body: f });
    if (!r.ok) { toast(`${f.name}: 실패`, true); continue; }
  }
  toast("음성 모델을 추가했습니다. 모델을 불러옵니다…"); e.target.value = ""; fillSettings(true);
});
setInterval(() => { const d = new Date(); $("#clock").textContent = d.toTimeString().slice(0, 8); }, 500);
setState("idle");
connect();
requestAnimationFrame(frame);
