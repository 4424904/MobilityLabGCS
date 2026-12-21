/* MOBILITY LAB EVE v0.4 — 창(표시 전용). 음성 입출력은 엔진이 직접 처리하고, 창은 상태·파형·대화를 보여 줍니다. */
"use strict";
const $ = (s) => document.querySelector(s);
const $$ = (s) => [...document.querySelectorAll(s)];
const STATES = {
  idle: ["대기", "STANDBY"], listening: ["듣는 중", "LISTENING"], analyzing: ["사고 중", "THINKING"],
  speaking: ["응답 중", "SPEAKING"], alert: ["경고", "ALERT"],
};
const COLORS = { idle: [143, 216, 255], listening: [83, 224, 161], analyzing: [182, 156, 255], speaking: [143, 216, 255], alert: [255, 77, 94] };
let status = null, ws = null, state = "idle", settings = null, ai = null, models = [], packs = [], hwInfo = null;
let streamEl = null, streamRid = null;
let lvIn = 0, lvOut = 0, lvAt = 0;           // 엔진이 보낸 실제 음성 크기
let actx = null, analyser = null, freq = null, timeBuf = null, winAudio = false; // 창 재생 대체 경로

/* ---------------- 상태 ---------------- */
let thinkT0 = 0, thinkTimer = null;
function setState(s) {
  if (!STATES[s]) return;
  const prev = state;
  state = s;
  document.body.dataset.state = s;
  $("#stateKo").textContent = STATES[s][0];
  $("#stateEn").textContent = STATES[s][1];
  $("#stopBtn").classList.toggle("hidden", s !== "speaking");
  // v0.12 생각이 2초 넘게 걸릴 때만 경과 시간을 작게 표시 (답이 늦는 이유를 짐작할 수 있게, 평소에는 보이지 않음)
  if (s === "analyzing" && prev !== "analyzing") {
    thinkT0 = Date.now(); clearInterval(thinkTimer);
    thinkTimer = setInterval(() => {
      const sec = Math.floor((Date.now() - thinkT0) / 1000);
      if (state === "analyzing" && sec >= 2) $("#stateEn").textContent = `THINKING · ${sec}s`;
    }, 500);
  } else if (s !== "analyzing") { clearInterval(thinkTimer); thinkTimer = null; }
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

var handle = function (m) {
  switch (m.type) {
    case "hello":
      applyStatus(m.status); (m.history || []).forEach(histItem); setState(m.status.state || "idle"); break;
    case "status": applyStatus(m.status); break;
    case "telemetry": renderTelemetry(m.data); break;
    case "alerts": renderAlerts(m.data, m.new || []); break;
    case "state": setState(m.state); break;
    case "level": lvIn = m.in; lvOut = m.out; lvAt = performance.now(); break;
    case "user": addMsg("user" + (m.source === "voice" ? " voice" : ""), m.text); $("#subtitle").textContent = ""; break;
    case "approvals": renderApprovals(m.data); break;
    case "approval_result": renderApprovals((status && status.approvals || []).filter((x) => x.id !== m.data.id)); break;
    case "reply_start":
      streamRid = m.rid; streamEl = addMsg("eve streaming", "", null, null); break;
    case "reply_delta":
      if (streamEl && m.rid === streamRid) { streamEl.firstChild ? streamEl.firstChild.textContent += m.text : streamEl.append(m.text); $("#caption").textContent = streamEl.firstChild.textContent.slice(-160); scrollLog(); }
      break;
    case "reply": {
      const d = m.data, meta = replyMeta(d);
      if (streamEl && d.rid && d.rid === streamRid) {
        streamEl.classList.remove("streaming");
        streamEl.innerHTML = esc(d.text) + meta; streamEl = null; streamRid = null;
      } else {
        const el = addMsg("eve" + (d.engine === "proactive" ? " proactive" : ""), d.text, null, d.origin);
        el.insertAdjacentHTML("beforeend", meta);
      }
      $("#caption").textContent = d.text; break;
    }
    case "interrupted": addMsg("event", "답변을 멈췄습니다 — '계속'이라고 하시면 이어서 말할게요."); break;
    case "ai": ai = m.data; models = m.models || models; packs = m.packs || packs; renderAI(); break;
    case "resources": renderResources(m.data); break;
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
    case "voice_notice":
      $("#voiceTag").innerHTML = `<span class="err">● ${esc(m.msg)}</span> · ${esc(m.why || "")}`;
      if (m.first) { addMsg("event warning", `${m.msg} — ${m.why || ""}. 설정 > 음성 출력에서 상태를 확인하세요.`); toast(m.msg, true); }
      break;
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
function replyMeta(d) {
  const tm = new Date().toTimeString().slice(0, 5), r = d.route || {};
  if (d.engine === "proactive") return `<span class="meta">능동 안내 · ${originKo(d.origin)} · ${tm}</span>`;
  if (r.where === "rules") return `<span class="meta">내장 규칙 대화 · ${originKo(d.origin)} · ${tm}</span><span class="meta fb">AI 를 쓰지 못한 이유: ${esc(r.reason || "알 수 없음")}</span>`;
  if (d.engine && d.engine.startsWith("llm:")) {
    const sp = [r.first_ms ? `첫 응답 ${(r.first_ms / 1000).toFixed(1)}초` : "", r.tok_s ? `${r.tok_s} tok/s` : ""].filter(Boolean).join(" · ");
    const fe = (r.errors || []).length ? `<span class="meta fb">먼저 시도한 ${esc(r.errors.map((e) => e.provider + ": " + e.message).join(" / "))} → 대신 답함</span>` : "";
    return `<span class="meta"><span class="rt">${esc(r.provider || "AI")}${r.model ? " · " + esc(r.model) : ""}</span>${r.where === "cloud" ? " · 외부 전송" : " · 이 PC"}${sp ? " · " + sp : ""} · ${originKo(d.origin)} · ${tm}</span>${fe}`;
  }
  return `<span class="meta">${esc(engineLabel(d.engine))} · ${originKo(d.origin)} · ${tm}</span>`;
}
function scrollLog() { const log = $("#log"); if (log.scrollHeight - log.scrollTop - log.clientHeight < 120) log.scrollTop = log.scrollHeight; }
function engineLabel(e) {
  if (e === "guard") return "안전 규칙";
  if (e === "rules") return "내장 대화";
  if (e === "proactive") return "능동 안내";
  if (e && e.startsWith("llm:")) return { "llm:local": "내장 AI", "llm:anthropic": "Claude API", "llm:openai": "OpenAI API", "llm:ollama": "Ollama" }[e] || "AI " + e.slice(4);
  return e || "";
}

/* ---------------- 상태 표시 ---------------- */
function applyStatus(s) {
  status = s; settings = s.settings;
  const mc = $("#modeChip"); mc.className = "chip " + (s.mode || "idle");
  mc.textContent = { idle: "평상시", flight: "비행 관제", emergency: "경고 상황" }[s.mode] || "평상시";
  $("#memChip").textContent = `기억 ${s.memory_count ?? 0}`;
  if (s.approvals) renderApprovals(s.approvals);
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
    ["대화", dot(s.ai && s.ai.engine.state === "ready" || s.llm.ok, s.ai && s.ai.engine.state === "starting"), aiLine(s.ai)],
    ["출력", dot(s.audio.output === "system"), s.audio.output === "system" ? "엔진 직접 재생" : "창에서 재생 (오디오 장치 모듈 없음)"],
    ["데이터", dot(true), s.telemetry.detail],
  ].map(([k, d, v]) => `<div class="eng"><span class="k">${k}</span><span class="v">${d}${v}</span></div>`).join("") +
    (s.voice_last_error ? `<div class="eng"><span class="k">최근 오류</span><span class="v" style="color:var(--caution)">${esc(s.voice_last_error)}</span></div>` : "");
  $("#sysNote").textContent = `v${s.version}`;
  if (s.ai) { ai = s.ai; renderAIChip(); }
  avatarApply();
  showBanner(s);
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
  return d;
}
function histItem(h) {
  if (h.role === "user") addMsg("user" + (h.source === "voice" ? " voice" : ""), h.text, null, null, h.t);
  else if (h.role === "eve") addMsg("eve" + (h.engine === "proactive" ? " proactive" : ""), h.text, `${h.route || engineLabel(h.engine)} · ${originKo(h.origin)}`, h.origin, h.t);
  else if (h.role === "voice") addMsg("event warning", h.text, null, null, h.t);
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
  } catch (e) {
    console.warn(e);
    // v0.15 만들어 둔 Winter 음성을 재생하지 못했으면 다른 목소리(창 내장 음성)로 대신 말하지 않음 — 원인만 표시
    if (m.audio_url) { $("#voiceTag").innerHTML = `<span class="err">● 음성 재생 실패</span> · ${esc(String(e.message || e))}`; return done(); }
  }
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
  if (AV && document.body.classList.contains("avatar-on")) { const raw = liveLevel(); lvl += (raw - lvl) * 0.3; hist.push(lvl); hist.shift(); drawWave(); requestAnimationFrame(frame); return; }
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
  drawWave(rgb);
  requestAnimationFrame(frame);
}
function drawWave(rgb) {
  // 아래 막대: 시간축 파형 (오른쪽이 최신)
  rgb = rgb || ((a) => `rgba(255,70,80,${a})`);
  const d2 = fit(wave), w = wave.width, h = wave.height, n = hist.length, bw = w / n;
  wc.clearRect(0, 0, w, h);
  for (let i = 0; i < n; i++) {
    const m = hist[i], bh = Math.max(2 * d2, m * h * 0.95);
    wc.fillStyle = rgb(0.25 + m * 0.7); wc.fillRect(i * bw + bw * 0.25, (h - bh) / 2, bw * 0.5, bh);
  }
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
  const wm = rv.warm && rv.warm.total ? ` · 길이별 예열 ${rv.warm.done}/${rv.warm.total}` : "";
  $("#voiceCard").innerHTML = `<b>현재 음성</b><br>기본 음성: ${esc((status.tts.find((x) => x.ok && x.name !== "browser") || { label: "창 내장 음성(대체)" }).label)}<br>
    <span class="hint">음색 변환: ${esc(rv.mode || "-")}${wm}${rv.rtf ? ` · 변환 속도 ×${rv.rtf} (1보다 작으면 말하는 속도보다 빠름)` : ""}</span><br>
    음색 변환: <span class="${cls}">${esc(rv.detail)}</span>${rv.last_ms ? ` · 최근 변환 ${(rv.last_ms / 1000).toFixed(1)}초` : ""}<br>
    <span class="hint">${status.voice_strict ? "항상 같은 목소리 모드 — 대화·안내·경고 모두 변환 음성. " : "음색 변환을 쓰지 않는 중 — 기본 음성으로 말합니다. "}경고 음성 사전 생성 ${status.prewarm.done}/${status.prewarm.total}, 저장된 변환 음성 ${status.prewarm.cached}개.</span>
    <table class="vstat">${[
      ["적용된 음성 모델", rv.model ? `${esc(rv.model)}${rv.model_hash ? ` <span class="hint">(지문 ${esc(rv.model_hash)})</span>` : ""}` : `<span class="bad">없음</span>`],
      ["모델 위치", rv.model_path ? `<span class="hint">${esc(rv.model_path)}${rv.index_path ? "<br>" + esc(rv.index_path) : " · 인덱스 없음"}</span>` : "-"],
      ["RVC 사용", rv.enabled ? "켜짐" : `<span class="mid">꺼짐</span>`],
      ["모델 로딩", `<span class="${cls}">${esc({ ready: "완료", loading: "불러오는 중", error: "실패", off: "꺼짐" }[st] || st)}</span>${rv.version ? ` · RVC ${esc(rv.version)} · ${rv.sr / 1000} kHz` : ""}`],
      ["실제 변환 점검", rv.verify && rv.verify.pass != null ? (rv.verify.pass ? `<span class="ok">통과</span> <span class="hint">억양 일치 ${rv.verify.f0_corr} · 음색 변화 ${rv.verify.timbre_dist} · 기준 문장 ${rv.verify.secs}초를 ${(rv.verify.ms / 1000).toFixed(1)}초에 변환</span>` : `<span class="bad">실패</span>`) : "-"],
      ["처리 장치", esc(rv.device || "-") + (rv.threads ? ` <span class="hint">· CPU 스레드 ${rv.threads}</span>` : "")],
      ["최근 음성 처리", rv.last_ms ? `${(rv.last_ms / 1000).toFixed(2)}초${rv.rtf ? ` (말 길이의 ×${rv.rtf})` : ""}` : "-"],
      ["처리 시간", (() => { const t = status.voice_timings || {}; const f = (k) => t["last_" + k] != null ? `${Math.round(t["last_" + k])}ms <span class="hint">(평균 ${Math.round(t["avg_" + k])})</span>` : "-";
        return `기본 음성 ${f("tts_ms")} · 변환 ${f("rvc_ms")} · 질문→첫 소리 ${f("question_to_audio_ms")}`; })()],
      ["이번 실행 변환", (() => { const v = status.voice_stats || {}; const w = (v.winter || 0) + (v.winter_cached || 0), b = (v.base || 0) + (v.alert_fallback || 0), f = v.rvc_fail || 0;
        return `<span class="${f || b ? "mid" : "ok"}">Winter ${w}문장</span>` + (b ? ` · 기본 음성 대체 ${b}` : "") + (f ? ` · <span class="bad">변환 실패 ${f}</span>` : ""); })()],
      ["최근 출력", status.last_voice ? `${status.last_voice.voice === "winter" ? '<span class="ok">Winter 변환</span>' : '<span class="bad">' + esc(VOICE_KO[status.last_voice.voice] || status.last_voice.voice || "-") + "</span>"} · 기본 음성 ${esc(status.last_voice.engine || "-")}` : "-"],
    ].map(([k, v]) => `<tr><th>${k}</th><td>${v}</td></tr>`).join("")}</table>
    ${rv.imported ? `<p class="hint">${esc(rv.imported)}</p>` : ""}`;
  renderAI();
  if (status.dsp) $("#dspState").textContent = `반향 감소 ${status.dsp.aec_erle_db} dB · 스피커→마이크 지연 ${status.dsp.aec_delay_ms} ms · ${status.dsp.aec_converged ? "학습됨" : "학습 전 (EVE 가 몇 문장 말하면 학습)"}`;
  if (status.llm.keys) { $("#kmOpenai").textContent = "OpenAI 키: " + status.llm.keys.openai; $("#kmAnthropic").textContent = "Claude 키: " + status.llm.keys.anthropic; }
  $("#keyStore").textContent = `키 저장 위치: ${status.llm.key_store}. 키는 화면·설정 파일·로그·오류 메시지에 남지 않고 끝 4자리만 보입니다. 환경변수(OPENAI_API_KEY, ANTHROPIC_API_KEY)가 있으면 그것을 먼저 씁니다.`;
  $$("[data-share]").forEach((el) => (el.checked = !!(settings.privacy.share || {})[el.dataset.share]));
  if (withDevices) { loadMemory(); loadPerms(); loadAI(); }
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
    ["아바타 연결", `${s.avatar_clients || 0}개 연결 · ws://127.0.0.1:${location.port}/ws/avatar (립싱크·표정 정보, docs/AVATAR_API.md)`],
    ["음성 인식 단축", `말 끝 미리 인식 재사용 ${s.stt_reused || 0}회`],
    ["최근 오류", (s.errors || []).map((e) => `${new Date(e.t * 1000).toTimeString().slice(0, 8)} ${esc(e.where)}: ${esc(e.msg)}`).join("<br>") || "없음"],
  ];
  $("#sysInfo").innerHTML = `<table>${rows.map(([k, v]) => `<tr><td>${k}</td><td>${v}</td></tr>`).join("")}</table>`;
}
function saveK(el) {
  const [a, b] = el.dataset.k.split(".");
  let v = el.type === "checkbox" ? el.checked : el.value;
  if (el.dataset.num !== undefined) v = Number(v);
  if (el.tagName === "SELECT" && el.dataset.num !== undefined) v = Number(el.value);
  if (el.dataset.list !== undefined) v = v.split(",");
  if (v === "" && /device|rvc_model/.test(b)) v = b === "rvc_model" ? "" : null;
  api("/api/settings", { [a]: { [b]: v } }).then((d) => { settings = d; if (a === "general") applyTheme(d.general.theme); renderMic(); if (a === "avatar") avatarApply(); })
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
  el.addEventListener("change", () => {
    const r = saveK(el);
    if (el.dataset.k === "perf.mode") Promise.resolve(r).then(() => setTimeout(() => { try { avatarStop(true); avatarStart(); } catch (e) { /* 화면 표시는 다음 실행 때 */ } }, 300));
  });
  if (el.type === "range") el.addEventListener("input", () => { const o = el.parentElement.querySelector("output"); if (o) o.textContent = el.value; });
});
$("#voiceTest").addEventListener("click", () => api("/api/voice/test", {}).then(() => toast("음성 시험 중…")));
$("#voiceCompare").addEventListener("click", async () => {
  const text = $("#voiceCmpText").value.trim();
  $("#voiceCmpOut").textContent = "만드는 중…";
  try {
    const r = await api("/api/voice/compare", { text });
    const play = (u) => `<button class="btn sm" data-play="${u}">재생</button>`;
    $("#voiceCmpOut").innerHTML = r.base_url ? `변환 전(기본 음성 ${esc(r.base_engine)}, ${(r.base_ms / 1000).toFixed(1)}초) ${play(r.base_url)}` +
      (r.ok ? ` · 변환 후(${esc(r.model || "")} · ${esc(r.device || "")}, ${(r.rvc_ms / 1000).toFixed(1)}초) ${play(r.rvc_url)}` : ` · <span class="bad">${esc(r.error || "")}</span>`)
      : `<span class="bad">${esc(r.error || "실패")}</span>`;
  } catch (e) { $("#voiceCmpOut").textContent = e.message; }
});
async function runDiag(play) {
  $("#diagOut").textContent = play ? "진단 중… 마이크 2초 동안 조용히 해 주세요. 곧 짧은 안내음이 나요." : "진단 중… 마이크 2초 동안 조용히 해 주세요.";
  try {
    const r = await api("/api/diagnose/voice", { play });
    const mark = { ok: "정상", warn: "주의", fail: "안 됨", skip: "확인 못 함" };
    $("#diagOut").innerHTML = r.items.map((it) => `<div><b class="${it.status === "fail" ? "bad" : ""}">${esc(it.name)} · ${mark[it.status] || it.status}</b> — ${esc(it.detail)}</div>`).join("") +
      (r.saved ? `<div class="hint">저장: ${esc(r.saved)}</div>` : "");
  } catch (e) { $("#diagOut").textContent = e.message; }
}
$("#diagRun").addEventListener("click", () => runDiag(false));
$("#diagRunSound").addEventListener("click", () => runDiag(true));
$("#voiceCmpOut").addEventListener("click", async (e) => {
  const u = e.target.dataset.play; if (!u) return;
  ensureAudio(); await actx.resume();
  const ab = await actx.decodeAudioData(await (await fetch(u)).arrayBuffer());
  const src = actx.createBufferSource(); src.buffer = ab; src.connect(actx.destination); src.start();
});
$("#rvcPathApply").addEventListener("click", async () => {
  const p = $("#rvcPath").value.trim(); if (!p) return;
  await api("/api/settings", { voice: { rvc_model: p, rvc_index: $("#rvcIndexPath").value.trim() } });
  toast("음성 모델 경로를 바꿨습니다 — 다시 불러옵니다"); setTimeout(() => fillSettings(true), 1500);
});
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


/* ---------------- 승인 카드 ---------------- */
function renderApprovals(list) {
  if (status) status.approvals = list;
  $("#approvals").innerHTML = (list || []).map((p) => `<div class="appr"><b>승인 요청 · ${esc(p.name)}</b><p>${esc(p.summary)}</p>
    <div class="btns"><button class="btn ghost sm" data-appr="${p.id}" data-ok="0">거부</button><button class="btn sm" data-appr="${p.id}" data-ok="1">승인</button></div></div>`).join("");
}
$("#approvals").addEventListener("click", async (e) => {
  const id = e.target.dataset.appr; if (!id) return;
  await api(`/api/approvals/${id}`, { approve: e.target.dataset.ok === "1" }).catch((x) => toast(x.message, true));
  renderApprovals((status.approvals || []).filter((x) => String(x.id) !== id));
});

/* ---------------- 기억 관리 ---------------- */
let memKinds = {};
async function loadMemory() {
  const kind = $("#memKind").value, q = $("#memQ").value.trim();
  const proj = $("#memProj") ? $("#memProj").value : "";
  const cat = $("#memCat") ? $("#memCat").value : "";
  const d = await api(`/api/memory?kind=${encodeURIComponent(kind)}&q=${encodeURIComponent(q)}&project=${encodeURIComponent(proj)}&cat=${encodeURIComponent(cat)}`);
  if ($("#memCat") && $("#memCat").options.length <= 1 && d.categories) $("#memCat").innerHTML = `<option value="">모든 분류</option>` + Object.entries(d.categories).map(([k, v]) => `<option value="${k}">${v}</option>`).join("");
  memKinds = d.kinds;
  api("/api/memory/layers").then((L) => {      // v0.16 기억 구조 (단기·장기·경험·업무)
    const l = L.layers || {};
    if ($("#memLayers")) $("#memLayers").textContent = `기억 구조 — 이번 대화(단기) ${L.short_turns}턴 · 장기(사용자·선호·사실) ${l["장기"]?.count ?? 0} · 경험(일·결정·요약) ${l["경험"]?.count ?? 0} · 업무(기록·문서·반복 패턴) ${l["업무"]?.count ?? 0}`;
  }).catch(() => {});
  if ($("#memKind").options.length <= 1) $("#memKind").innerHTML = `<option value="">전체 (${d.count})</option>` + Object.entries(d.kinds).map(([k, v]) => `<option value="${k}">${v}</option>`).join("");
  $("#memList").innerHTML = d.items.length ? d.items.map((m) => `<div class="mem ${m.pinned ? "pinned" : ""}" data-id="${m.id}">
      <span class="k"><select class="mcat" data-act="cat" title="분류 바꾸기">${Object.entries(d.categories || {}).map(([k, v]) => `<option value="${k}" ${k === m.category ? "selected" : ""}>${v}</option>`).join("")}</select><br>${esc(d.kinds[m.kind] || m.kind)} · ${esc((d.tiers || {})[m.tier] || "")}${m.project ? " · " + esc(m.project) : ""}${m.ref ? `<br><span title="${esc(m.ref)}">📄 ${esc(m.ref.split(/[\\/]/).pop())}</span>` : ""}<br>${new Date(m.updated * 1000).toLocaleDateString("ko-KR")}<br><span title="출처">${esc({ user: "사용자 말함", eve: "이브 정리", auto: "대화 추출", ai: "AI 추출" }[m.source] || m.source || "")}</span></span>
      <span class="t" contenteditable="true" spellcheck="false">${esc(m.text)}</span>
      <span class="a"><button data-act="pin" title="고정">${m.pinned ? "📌" : "📍"}</button><button data-act="del" title="삭제">✕</button></span></div>`).join("")
    : `<div class="empty">저장된 기억이 없습니다. 대화 중 "기억해 줘"라고 하거나 위의 '추가'를 누르세요.</div>`;
  const PST = { open: "결과 기다림", done: "결과 들음", moved: "미뤄짐·취소", closed: "닫음" };
  if ($("#planList")) $("#planList").innerHTML = (d.plans || []).length ? d.plans.slice().reverse().map((p) => `<div class="mem"><span class="k">${PST[p.status] || p.status}<br>예정 ${new Date(p.due * 1000).toLocaleDateString("ko-KR")}</span><span class="t">${esc(p.what)}${p.outcome ? ` <b>→ ${esc(p.outcome)}</b>` : ""}</span><span class="a"></span></div>`).join("")
    : `<div class="empty">아직 기록된 계획이 없습니다</div>`;
  if ($("#initStats") && d.initiative) { const s = d.initiative; $("#initStats").textContent = `오늘 먼저 건넨 말 ${s.today}/${s.cap}회` + (Object.keys(s.score).length ? ` · 반응 점수 ${Object.entries(s.score).map(([k, v]) => `${({ plan_followup: "계획 후속", issue_recheck: "문제 재확인", topic: "가벼운 한마디", greeting: "인사" })[k] || k} ${v > 0 ? "+" : ""}${v}`).join(", ")}` : "") + (Object.keys(s.rest).length ? " · 반응이 나빠 쉬는 중: " + Object.keys(s.rest).join(", ") : ""); }
  $("#remList").innerHTML = d.reminders.length ? d.reminders.map((r) => `<div class="mem" data-rid="${r.id}"><span class="k">${new Date(r.due * 1000).toLocaleString("ko-KR", { month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit" })}</span><span class="t">${esc(r.text)}</span><span class="a"><button data-act="rdel">✕</button></span></div>`).join("")
    : `<div class="empty">예정된 알림 없음</div>`;
}
$("#memKind").addEventListener("change", loadMemory);
if ($("#memCat")) $("#memCat").addEventListener("change", loadMemory);
$("#memList").addEventListener("change", async (e) => {
  if (e.target.dataset.act !== "cat") return;
  const id = e.target.closest(".mem").dataset.id;
  await fetch(`/api/memory/${id}`, { method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ category: e.target.value }) });
  toast("분류를 바꿨습니다"); loadMemory();
});
$("#memQ").addEventListener("input", () => { clearTimeout(window._mq); window._mq = setTimeout(loadMemory, 250); });
$("#memAddBtn").addEventListener("click", async () => {
  const t = prompt("기억할 내용을 입력하세요"); if (!t) return;
  await api("/api/memory", { kind: $("#memKind").value || "note", text: t }); loadMemory();
});
$("#memClean").addEventListener("click", async () => { const r = await api("/api/memory/cleanup", {}); toast(`중복 ${r.merged}개 합침, 오래된 기억 ${r.removed}개 정리`); loadMemory(); });
$("#memList").addEventListener("click", async (e) => {
  const row = e.target.closest(".mem"); const act = e.target.dataset.act; if (!row || !act || act === "cat") return;
  const id = row.dataset.id;
  if (act === "del") { if (!confirm("이 기억을 삭제할까요?")) return; await fetch(`/api/memory/${id}`, { method: "DELETE" }); }
  if (act === "pin") await fetch(`/api/memory/${id}`, { method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ pinned: row.classList.contains("pinned") ? 0 : 1 }) });
  loadMemory();
});
$("#memList").addEventListener("focusout", async (e) => {
  if (!e.target.classList.contains("t")) return;
  const id = e.target.closest(".mem").dataset.id;
  await fetch(`/api/memory/${id}`, { method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ text: e.target.textContent.trim() }) });
  toast("기억을 수정했습니다");
});
$("#remList").addEventListener("click", async (e) => {
  const row = e.target.closest(".mem"); if (!row || e.target.dataset.act !== "rdel") return;
  await fetch(`/api/reminders/${row.dataset.rid}`, { method: "DELETE" }); loadMemory();
});
$("#memChip").addEventListener("click", () => { $("#settings").classList.remove("hidden"); fillSettings(true); $$(".tabs button").forEach((x) => x.dataset.tab === "memory" && x.click()); });

/* ---------------- 권한 ---------------- */
const CAT = { read: "조회", manage: "관리", control: "제어" };
const POL = { allow: "허용", ask: "승인 후 실행", deny: "차단" };
async function loadPerms() {
  const d = await api("/api/permissions");
  $("#permTable").innerHTML = d.capabilities.map((c) => `<div class="perm"><div>${esc(c.name)}<small>${esc(c.id)}${c.note ? " · " + esc(c.note) : ""}</small></div>
    <span class="cat ${c.category}">${CAT[c.category]}</span>
    ${c.locked ? `<span class="lock">🔒 ${POL[c.policy]} (잠김)</span>` : `<select data-cap="${c.id}">${Object.entries(POL).map(([k, v]) => `<option value="${k}" ${k === c.policy ? "selected" : ""}>${v}</option>`).join("")}</select>`}</div>`).join("");
  const ev = { executed: "실행", denied: "차단", requested: "승인 요청", rejected: "거부", failed: "실패", policy: "정책 변경" };
  $("#auditList").innerHTML = d.audit.map((a) => `<div class="${a.event}">${new Date(a.t * 1000).toLocaleString("ko-KR")}  ${ev[a.event] || a.event}  ${esc(a.capability)}  ${esc(String(a.result || "").slice(0, 80))}</div>`).join("") || `<div class="empty">기록 없음</div>`;
}
$("#permTable").addEventListener("change", async (e) => {
  const cap = e.target.dataset.cap; if (!cap) return;
  await api("/api/permissions", { capability: cap, policy: e.target.value }).then(() => toast("권한 정책을 바꿨습니다")).catch((x) => toast(x.message, true));
  loadPerms();
});

/* ---------------- AI 키·연결 시험 ---------------- */
$$("[data-key]").forEach((b) => b.addEventListener("click", async () => {
  const p = b.dataset.key, inp = p === "openai" ? $("#keyOpenai") : $("#keyAnthropic");
  try { const r = await api("/api/llm/key", { provider: p, key: inp.value }); inp.value = ""; toast(`키 저장됨 (${r.store})`); send({ type: "status" }); }
  catch (x) { toast(x.message, true); }
}));
$$("[data-keydel]").forEach((b) => b.addEventListener("click", async () => {
  await api("/api/llm/key", { provider: b.dataset.keydel, delete: true }); toast("키를 삭제했습니다"); send({ type: "status" });
}));
$("#llmTest").addEventListener("click", async () => {
  const box = $("#llmState"); box.innerHTML = "실제 요청을 보내 응답을 기다리는 중…";
  try {
    const r = await api("/api/llm/test", {});
    box.innerHTML = r.ok
      ? `<b class="ok">● 연결됨</b> · ${esc(r.provider)} · ${esc(r.model)}<br>응답 “${esc(r.answer)}” · ${(r.ms / 1000).toFixed(1)}초${r.first_ms ? ` (첫 글자 ${(r.first_ms / 1000).toFixed(1)}초)` : ""}<br><small>키 출처: ${esc(r.key_source || "-")}</small>`
      : `<b class="bad">● 연결 안 됨 — ${esc(ERR_KO[r.code] || r.code || "오류")}</b><br>${esc(r.message || r.detail || "")}${r.hint ? `<br><span class="mid">조치: ${esc(r.hint)}</span>` : ""}${r.key_source ? `<br><small>키 출처: ${esc(r.key_source)} · 모델: ${esc(r.model || "-")}</small>` : ""}`;
  } catch (x) { box.innerHTML = `<b class="bad">시험 실패</b> ${esc(x.message)}`; }
});

/* ---------------- v0.4 AI 엔진·모델·개인정보·자원 ---------------- */
const ERR_KO = { auth: "인증 오류", permission: "권한 오류", billing: "결제·크레딧 오류", model: "모델 오류", rate_limit: "요청 한도 초과",
  overloaded: "서버 과부하", timeout: "응답 시간 초과", network: "네트워크 오류", bad_request: "요청 형식 오류", server: "서버 오류",
  empty: "빈 응답", not_ready: "준비 안 됨", unknown: "알 수 없는 오류" };
const ENG_KO = { off: "꺼짐", starting: "불러오는 중", ready: "준비됨", error: "오류", no_model: "모델 없음", no_runtime: "실행 파일 없음" };
const fmtGB = (b) => (b / 2 ** 30).toFixed(2) + " GB";
function aiLine(a) {
  if (!a) return "-";
  const e = a.engine;
  let t = e.state === "ready" ? `내장 AI · ${esc(e.model_name)} · ${e.backend.toUpperCase()}` : `내장 AI ${ENG_KO[e.state] || e.state}${e.detail ? " — " + esc(e.detail) : ""}`;
  if (a.cloud && a.cloud.provider !== "none") t += `<br><small>${esc(a.cloud.label)}: ${a.cloud.ok ? "연결됨" : "안 됨"}${a.cloud.allowed ? "" : " · " + esc(a.cloud.why)}</small>`;
  t += `<br><small>모드 ${a.mode.toUpperCase()}${a.last_route && a.last_route.provider && a.last_route.provider !== "-" ? ` · 최근 답: ${esc(a.last_route.provider)}` : ""}</small>`;
  return t;
}
function renderAIChip() {
  if (!ai) return;
  const c = $("#aiChip"), e = ai.engine, lr = ai.last_route || {};
  let cls = "bad", txt = "AI 없음 · 규칙 대화";
  if (e.state === "ready") { cls = "ok"; txt = `내장 AI · ${e.model_name.replace(/\s*\(.*\)/, "")}`; }
  else if (e.state === "starting") { cls = "load"; txt = "내장 AI 불러오는 중"; }
  else if (ai.cloud.ok && ai.cloud.allowed && ai.mode !== "local") { cls = "cloud"; txt = `${ai.cloud.label}`; }
  c.className = "chip ai " + cls; c.querySelector("span").textContent = `${ai.mode.toUpperCase()} · ${txt}`;
  c.title = ai.no_ai_reason ? "AI 를 쓰지 못하는 이유: " + ai.no_ai_reason : "최근 답: " + (lr.provider || "-");
}
function renderAI() {
  renderAIChip();
  if (!ai || !settings || $("#settings").classList.contains("hidden")) return;
  const NEED_KO = { key: "① 위 '외부 AI' 칸에 Claude API 키를 넣고 저장", consent: "② '개인정보' 탭에서 외부 전송 동의를 켜고 보낼 항목 선택",
  fallback_model: "③ 끊겼을 때 쓸 작은 모델(Qwen3 1.7B, 약 1.1GB) 내려받는 중 — '모델' 탭에서 진행 확인" };
function presetShow(r) {
  const n = (r && r.need) || [];
  $("#presetState").innerHTML = n.length ? "남은 단계:<br>" + n.map((k) => esc(NEED_KO[k] || k)).join("<br>") : `<span class="ok">● 준비 완료</span>`;
}
$("#presetClaude").addEventListener("click", () => api("/api/ai/preset/cloud_claude", {}).then((r) => { presetShow(r); return api("/api/settings"); }).then((d) => { settings = d; fillSettings(false); renderAI(); avatarApply && avatarApply(); toast("Claude 두뇌 + 가볍게 설정"); }));
$("#presetLocal").addEventListener("click", () => api("/api/ai/preset/local", {}).then((r) => { presetShow(r); return api("/api/settings"); }).then((d) => { settings = d; fillSettings(false); renderAI(); toast("내장 AI 로 되돌림"); }));
$$("#aiModeSeg button").forEach((b) => b.classList.toggle("on", b.dataset.aimode === ai.mode));
  const cl = ai.cloud;
  $("#aiModeNote").innerHTML = ai.mode === "local" ? "모든 대화가 이 PC 안에서 처리됩니다." :
    (cl.provider === "none" ? `<span class="mid">외부 AI 공급자가 선택되지 않아 내장 AI 만 사용합니다.</span>` :
      !cl.allowed ? `<span class="mid">${esc(cl.label)} 를 쓰려면: ${esc(cl.why)} → '개인정보·외부 전송' 탭에서 동의하세요.</span>` :
        `${esc(cl.label)} 사용 가능 · 외부로 보내는 항목: ${Object.entries(ai.share).filter(([, v]) => v).map(([k]) => ai.scopes[k]).join(", ") || "질문 문장만"}`);
  const e = ai.engine, st = e.stats || {};
  $("#engineCard").innerHTML = `<b>${ENG_KO[e.state] || e.state}</b>${e.state === "ready" ? ` · ${esc(e.model_name)} · ${e.backend.toUpperCase()}` : ""}${e.detail && e.state !== "ready" ? `<br><span class="${e.state === "error" ? "bad" : "mid"}">${esc(e.detail)}</span>` : ""}
    <div class="kvs"><div><span>불러오기</span> ${e.load_s ? e.load_s + "초" : "-"}</div><div><span>첫 응답(평균)</span> ${st.avg_first_ms ? (st.avg_first_ms / 1000).toFixed(2) + "초" : "-"}</div>
    <div><span>생성 속도</span> ${st.avg_tok_s ? st.avg_tok_s + " tok/s" : "-"}</div><div><span>메모리</span> ${e.usage && e.usage.rss_gb ? e.usage.rss_gb + " GB" : "-"}</div>
    <div><span>실행 파일</span> ${Object.entries(e.runtimes || {}).filter(([, v]) => v).map(([k]) => k.toUpperCase()).join(" · ") || "없음"}</div><div><span>llama.cpp</span> ${esc(e.build || "")}</div></div>`;
  const sel = $("#cloudModel"), prov = settings.llm.provider;
  const cur = prov === "anthropic" ? settings.llm.anthropic_model : prov === "openai" ? settings.llm.openai_model : prov === "ollama" ? settings.llm.ollama_model : "";
  if (!sel.dataset.loaded || sel.dataset.prov !== prov) { sel.innerHTML = cur ? `<option>${esc(cur)}</option>` : `<option value="">(모델 목록을 불러오세요)</option>`; sel.dataset.prov = prov; sel.dataset.loaded = ""; }
  sel.value = cur || "";
  $("#rowOaiUrl").style.display = prov === "openai" ? "" : "none";
  $("#rowOllamaUrl").style.display = prov === "ollama" ? "" : "none";
  if (cl.provider !== "none" && !$("#llmState").dataset.touched) {
    const le = cl.last_error;
    $("#llmState").innerHTML = cl.ok ? `<b class="ok">● 서버 확인됨</b> · ${esc(cl.detail)}` :
      `<b class="bad">● 연결 안 됨${le ? " — " + esc(ERR_KO[le.code] || le.code) : ""}</b><br>${esc(cl.detail || "")}${le && le.hint ? `<br><span class="mid">조치: ${esc(le.hint)}</span>` : ""}`;
  }
  $("#privacyNote").innerHTML = settings.privacy.cloud_consent ? `<span class="mid">외부 전송 동의 켜짐.</span> 모드가 LOCAL 이면 그래도 외부로 보내지 않습니다.` : "외부 전송 동의 꺼짐 — 외부 AI 를 쓰지 않습니다.";
  renderModels();
  const pl = ai.plan || {}, fe = ai.fast;
  $("#routeCard").innerHTML = `빠른 보조 모델: ${fe && fe.model ? esc(fe.model) + " · " + esc(ENG_KO[fe.state] || fe.state) : esc((fe && (fe.off_reason || fe.detail)) || "사용 안 함")}` +
    (pl.pick ? `<br>최근 판단: 난이도 ${esc({ fast: "짧은 말", normal: "일반", deep: "판단·분석·유머" }[pl.difficulty] || pl.difficulty)} → ${esc({ main: "큰 모델", fast: "빠른 모델", cloud: "외부 AI" }[pl.pick] || pl.pick)} (${esc(pl.why || "")})` +
      `${pl.main_ms ? ` · 큰 모델 예상 첫 마디 ${(pl.main_ms / 1000).toFixed(1)}초` : ""}${pl.fast_ms ? ` · 빠른 모델 ${(pl.fast_ms / 1000).toFixed(1)}초` : ""}` : "");
  const cu = ai.cloud_usage || {};
  $("#cloudUsage").textContent = `오늘 외부 전송: ${cu.sends || 0}회 · ${(cu.chars || 0).toLocaleString()}자 (약 ${(cu.tokens_est || 0).toLocaleString()} 토큰)` +
    (cu.cost_est != null ? ` · 추정 비용 ${cu.cost_est}` : "") + (cu.daily_cap_chars ? ` · 한도 ${cu.daily_cap_chars.toLocaleString()}자${cu.over_cap ? " — 도달, 오늘은 외부 AI 를 쓰지 않음" : ""}` : "");
  const fs = $("#fastModelSel");
  if (fs && ai.installed) { fs.innerHTML = `<option value="">사용 안 함</option>` + ai.installed.map((m) => `<option value="${esc(m.id)}">${esc(m.name)}</option>`).join(""); fs.value = settings.ai.fast_model || ""; }
}
function renderModels() {
  if (!$("#modelList")) return;
  const rec = hwInfo && hwInfo.recommend ? hwInfo.recommend.model_id : null, using = ai && ai.engine.model_id;
  $("#modelList").innerHTML = models.map((m) => {
    const j = m.job, busy = j && !["취소", "오류"].includes(j.phase);
    const acts = busy ? (j.phase === "일시정지" ? `<button class="btn sm" data-m="resume" data-id="${m.id}">재개</button>` : (j.phase === "내려받는 중" ? `<button class="btn ghost sm" data-m="pause" data-id="${m.id}">일시정지</button>` : "")) + `<button class="btn ghost sm" data-m="cancel" data-id="${m.id}">취소</button>`
      : m.installed ? `${using === m.id ? "" : `<button class="btn sm" data-m="use" data-id="${m.id}">사용</button>`}<button class="btn ghost sm" data-m="verify" data-id="${m.id}">무결성 검사</button><button class="btn ghost sm" data-m="delete" data-id="${m.id}">삭제</button>${m.update ? `<button class="btn sm" data-m="download" data-id="${m.id}">업데이트</button>` : ""}`
        : `<button class="btn sm" data-m="download" data-id="${m.id}">${m.partial ? "이어받기" : "설치"} (${m.size_gb} GB)</button>`;
    return `<div class="mdl ${rec === m.id ? "rec" : ""} ${using === m.id ? "using" : ""}">
      <div><h4>${esc(m.name)}${rec === m.id ? `<em class="rec">이 PC 추천</em>` : ""}${using === m.id ? `<em class="use">사용 중</em>` : m.installed ? "<em>설치됨</em>" : ""}</h4>
      <div class="meta">${esc(m.params)} · ${esc(m.quant)} · ${m.size_gb} GB · 한국어 ${esc(m.korean)} · ${esc(m.license)}${m.commercial ? " (상업 이용 가능)" : m.commercial === false ? " (비상업)" : ""}${m.vendor ? " · " + esc(m.vendor) : ""}</div>
      <div>${esc(m.note || "")}${m.license_url ? ` <a href="${m.license_url}" target="_blank" rel="noopener">라이선스</a>` : ""}</div></div>
      <div class="acts">${acts}</div>
      ${j ? `<div class="prog"><i style="width:${j.pct}%"></i></div><div class="pt">${esc(j.phase)} · ${j.pct}% · ${fmtGB(j.done)} / ${fmtGB(j.total)}${j.speed_mb_s ? ` · ${j.speed_mb_s} MB/s` : ""}${j.eta_s ? ` · 약 ${Math.ceil(j.eta_s / 60)}분 남음` : ""}</div>${j.error ? `<div class="err">${esc(j.error)}</div>` : ""}` : ""}</div>`;
  }).join("") || `<div class="empty">모델 목록 없음</div>`;
  $("#packList").innerHTML = packs.map((p) => {
    const j = p.job;
    return `<div class="mdl"><div><h4>${esc(p.name)}${p.installed ? "<em class='use'>설치됨</em>" : ""}</h4><div class="meta">${p.size_gb} GB · ${esc(p.license)}</div><div>${esc(p.note)}${p.supported ? "" : " (이 운영체제에서는 Vulkan 가속을 사용하세요)"}</div></div>
      <div class="acts">${!p.supported ? "" : p.installed ? `<button class="btn ghost sm" data-p="delete" data-id="${p.id}">삭제</button>` : j && !["취소", "오류"].includes(j.phase) ? `<button class="btn ghost sm" data-p="cancel" data-id="${p.id}">취소</button>` : `<button class="btn sm" data-p="download" data-id="${p.id}">내려받기</button>`}</div>
      ${j ? `<div class="prog"><i style="width:${j.pct}%"></i></div><div class="pt">${esc(j.phase)} · ${j.pct}%</div>${j.error ? `<div class="err">${esc(j.error)}</div>` : ""}` : ""}</div>`;
  }).join("");
}
function renderHW() {
  if (!hwInfo) return;
  const h = hwInfo.hardware, r = hwInfo.recommend;
  const gpus = [...(h.nvidia || []).map((g) => `${g.name} · VRAM ${g.vram_total_gb} GB`), ...(h.gpus || []).map((g) => g.name + (g.vram_total_gb ? ` · ${g.vram_total_gb} GB` : ""))];
  $("#hwCard").innerHTML = `<b>이 PC 사양</b><div class="kvs"><div><span>CPU</span> ${esc(h.cpu.name)}</div><div><span>코어</span> ${h.cpu.physical} / ${h.cpu.logical}${h.cpu.avx2 === false ? " (AVX2 없음)" : ""}</div>
    <div><span>RAM</span> ${h.ram.total_gb} GB (여유 ${h.ram.available_gb})</div><div><span>GPU</span> ${esc(gpus.join(", ") || "없음 (CPU 실행)")}</div></div>
    <div style="margin-top:8px"><b>추천</b> · ${esc(r.reason)} 실행 방식: ${r.backend.toUpperCase()}</div>` +
    (hwInfo.gpu_profile && hwInfo.gpu_profile.class !== "cpu" ? `<div class="hint" style="margin-top:6px"><b>GPU ${hwInfo.gpu_profile.vram_gb} GB 권장 설정</b><br>` +
      (hwInfo.gpu_profile.warnings || []).map((w) => "⚠ " + esc(w)).concat((hwInfo.gpu_profile.items || []).map((x) => "· " + esc(x))).join("<br>") + `</div>` : "");
  $("#diskFree").textContent = ai && ai.disk_free_gb ? `남은 디스크 ${ai.disk_free_gb} GB` : "";
  renderModels();
  const pl = ai.plan || {}, fe = ai.fast;
  $("#routeCard").innerHTML = `빠른 보조 모델: ${fe && fe.model ? esc(fe.model) + " · " + esc(ENG_KO[fe.state] || fe.state) : esc((fe && (fe.off_reason || fe.detail)) || "사용 안 함")}` +
    (pl.pick ? `<br>최근 판단: 난이도 ${esc({ fast: "짧은 말", normal: "일반", deep: "판단·분석·유머" }[pl.difficulty] || pl.difficulty)} → ${esc({ main: "큰 모델", fast: "빠른 모델", cloud: "외부 AI" }[pl.pick] || pl.pick)} (${esc(pl.why || "")})` +
      `${pl.main_ms ? ` · 큰 모델 예상 첫 마디 ${(pl.main_ms / 1000).toFixed(1)}초` : ""}${pl.fast_ms ? ` · 빠른 모델 ${(pl.fast_ms / 1000).toFixed(1)}초` : ""}` : "");
  const cu = ai.cloud_usage || {};
  $("#cloudUsage").textContent = `오늘 외부 전송: ${cu.sends || 0}회 · ${(cu.chars || 0).toLocaleString()}자 (약 ${(cu.tokens_est || 0).toLocaleString()} 토큰)` +
    (cu.cost_est != null ? ` · 추정 비용 ${cu.cost_est}` : "") + (cu.daily_cap_chars ? ` · 한도 ${cu.daily_cap_chars.toLocaleString()}자${cu.over_cap ? " — 도달, 오늘은 외부 AI 를 쓰지 않음" : ""}` : "");
  const fs = $("#fastModelSel");
  if (fs && ai.installed) { fs.innerHTML = `<option value="">사용 안 함</option>` + ai.installed.map((m) => `<option value="${esc(m.id)}">${esc(m.name)}</option>`).join(""); fs.value = settings.ai.fast_model || ""; }
}
async function loadAI(refresh) {
  try {
    const d = await api("/api/ai"); ai = d; models = d.models; packs = d.packs;
    hwInfo = await api("/api/ai/hardware" + (refresh ? "?refresh=true" : ""));
    renderAI(); renderHW();
  } catch (x) { toast(x.message, true); }
}
function renderResources(r) {
  const bar = (p) => `<div class="bar"><i style="width:${Math.min(100, p || 0)}%"></i></div>`;
  const g = (r.gpu || [])[0], st = r.ai_stats || {};
  $("#resources").innerHTML = `
    <div class="m"><span>CPU</span><b>${r.cpu_pct ?? "-"}%</b>${bar(r.cpu_pct)}</div>
    <div class="m"><span>RAM</span><b>${r.ram_used_gb ?? "-"} / ${r.ram_total_gb ?? "-"} GB</b>${bar(r.ram_pct)}</div>
    <div class="m"><span>GPU${g ? " · " + esc(g.name.replace("NVIDIA GeForce ", "")) : ""}</span><b>${g ? `${g.util_pct}% · ${(g.vram_total_gb - g.vram_free_gb).toFixed(1)}/${g.vram_total_gb} GB` : "없음"}</b>${g ? bar(g.util_pct) : ""}</div>
    <div class="m"><span>EVE 전체 · 내장 AI</span><b>${r.eve_gb ?? "-"} GB · ${r.ai && r.ai.rss_gb ? r.ai.rss_gb + " GB" : "-"}</b></div>
    <div class="m"><span>첫 응답 (최근/평균)</span><b>${st.first_token_ms ? (st.first_token_ms / 1000).toFixed(2) + "초" : "-"} / ${st.avg_first_ms ? (st.avg_first_ms / 1000).toFixed(2) + "초" : "-"}</b></div>
    <div class="m"><span>생성 속도</span><b>${st.tok_s ? st.tok_s + " tok/s" : "-"}</b></div>`;
  if (r.dsp && $("#dspState")) $("#dspState").textContent = `반향 감소 ${r.dsp.aec_erle_db} dB · 지연 ${r.dsp.aec_delay_ms} ms · ${r.dsp.aec_converged ? "학습됨" : "학습 전"}${r.dsp.double_talk ? " · 사용자 음성 감지" : ""}`;
}
let bannerOff = false;
function showBanner(s) {
  if (bannerOff || !s.ai) return;
  const c = s.ai.cloud, e = s.ai.engine;
  let t = "";
  if (c.provider !== "none" && c.kind === "cloud" && !c.allowed && e.state !== "ready")
    t = `${c.label} 가 설정되어 있지만 사용되지 않습니다: ${c.why}. 내장 AI 를 설치하거나, 외부 전송에 동의하고 모드를 바꾸세요.`;
  else if (c.provider !== "none" && c.allowed && !c.ok && s.ai.mode !== "local")
    t = `${c.label} 연결 안 됨 — ${c.detail}`;
  $("#bannerText").textContent = t; $("#banner").classList.toggle("hidden", !t);
}
$("#bannerX").addEventListener("click", () => { bannerOff = true; $("#banner").classList.add("hidden"); });
$("#bannerGo").addEventListener("click", () => openTab("ai"));
function openTab(t) { $("#settings").classList.remove("hidden"); fillSettings(true); $$(".tabs button").forEach((x) => x.dataset.tab === t && x.click()); }
$("#aiChip").addEventListener("click", () => openTab("ai"));
$$("#aiModeSeg button").forEach((b) => b.addEventListener("click", () => api("/api/settings", { ai: { mode: b.dataset.aimode } }).then((d) => { settings = d; ai.mode = b.dataset.aimode; renderAI(); toast(`AI 모드: ${b.dataset.aimode.toUpperCase()}`); })));
$$("[data-eng]").forEach((b) => b.addEventListener("click", async () => {
  const a = b.dataset.eng;
  if (a === "bench") toast("속도 시험 중…");
  const r = await api(`/api/ai/engine/${a}`, {}).catch((x) => ({ ok: false, detail: x.message }));
  if (a === "bench") toast(r.ok ? `첫 응답 ${(r.first_ms / 1000).toFixed(2)}초 · ${r.tok_s || "-"} tok/s · 전체 ${(r.total_ms / 1000).toFixed(1)}초` : r.detail, !r.ok);
  loadAI();
}));
$("#modelList").addEventListener("click", async (e) => {
  const a = e.target.dataset.m, id = e.target.dataset.id; if (!a) return;
  if (a === "delete" && !confirm("이 모델 파일을 삭제할까요?")) return;
  if (a === "verify") toast("무결성 검사 중… (파일 크기에 따라 수십 초)");
  const r = await api(`/api/ai/models/${id}/${a}`, {}).catch((x) => ({ ok: false, error: x.message }));
  if (a === "verify") toast(r.message || r.error, !r.ok); else if (r.ok === false) toast(r.error, true);
  loadAI();
});
$("#packList").addEventListener("click", async (e) => {
  const a = e.target.dataset.p, id = e.target.dataset.id; if (!a) return;
  const r = await api(`/api/ai/packs/${id}/${a}`, {}).catch((x) => ({ ok: false, error: x.message }));
  if (r.ok === false) toast(r.error, true); loadAI();
});
$("#hwRefresh").addEventListener("click", () => loadAI(true));
$("#ggufAdd").addEventListener("click", async () => {
  const r = await api("/api/ai/register", { path: $("#ggufPath").value }).catch((x) => ({ ok: false, error: x.message }));
  toast(r.ok ? "모델을 등록했습니다" : r.error, !r.ok); loadAI();
});
$("#loadModels").addEventListener("click", async () => {
  const sel = $("#cloudModel"); sel.innerHTML = "<option>불러오는 중…</option>";
  const r = await api(`/api/llm/models?provider=${settings.llm.provider}`).catch((x) => ({ ok: false, message: x.message }));
  if (!r.ok) { sel.innerHTML = `<option value="">불러오기 실패</option>`; $("#llmState").dataset.touched = "1"; $("#llmState").innerHTML = `<b class="bad">● 모델 목록 실패 — ${esc(ERR_KO[r.code] || "")}</b><br>${esc(r.message || "")}${r.hint ? `<br><span class="mid">조치: ${esc(r.hint)}</span>` : ""}`; return; }
  sel.innerHTML = r.models.map((m) => `<option value="${esc(m.id)}">${esc(m.name)}${m.name !== m.id ? " (" + esc(m.id) + ")" : ""}</option>`).join("");
  sel.dataset.loaded = "1"; sel.value = r.current; if (!sel.value && r.models.length) sel.value = r.models[0].id;
  if (sel.value !== r.current) sel.dispatchEvent(new Event("change"));
  toast(`모델 ${r.models.length}개`);
});
$("#cloudModel").addEventListener("change", (e) => {
  const prov = settings.llm.provider, key = { anthropic: "anthropic_model", openai: "openai_model", ollama: "ollama_model" }[prov];
  if (key && e.target.value) api("/api/settings", { llm: { [key]: e.target.value } }).then((d) => { settings = d; toast("모델 변경: " + e.target.value); });
});
$$("[data-share]").forEach((el) => el.addEventListener("change", () => api("/api/settings", { privacy: { share: { [el.dataset.share]: el.checked } } }).then((d) => (settings = d))));

/* ---------------- 첫 실행: AI 두뇌 설치 안내 ---------------- */
async function welcome() {
  try {
    const d = await api("/api/ai");
    if (settings && settings.ai.first_run_done) return;
    if (d.models.some((m) => m.installed)) { api("/api/settings", { ai: { first_run_done: true } }); return; }
    const h = await api("/api/ai/hardware"); hwInfo = h; models = d.models;
    const m = d.models.find((x) => x.id === h.recommend.model_id) || d.models[0];
    $("#welcomeBody").innerHTML = `<p>EVE 가 인터넷 없이 스스로 대화하려면 AI 모델(두뇌)을 한 번 내려받아야 합니다. 이 PC 사양을 확인했습니다.</p>
      <div class="card">${esc(h.recommend.reason)}<br><b>${esc(m.name)}</b> · ${m.size_gb} GB · ${esc(m.license)} (상업 이용 가능)<br><small>${esc(m.note)}</small><br><small>남은 디스크 ${d.disk_free_gb} GB</small></div>
      <p class="hint">내려받는 동안에도 EVE 는 내장 규칙 대화로 계속 동작합니다. 중간에 끊겨도 이어받습니다. 다른 모델은 설정 > 모델 관리에서 고를 수 있습니다.</p>
      <div class="row-btns"><button class="btn" id="wInstall">지금 설치</button><button class="btn ghost" id="wLater">나중에</button></div>`;
    $("#welcome").classList.remove("hidden");
    $("#wInstall").onclick = async () => {
      const r = await api(`/api/ai/models/${m.id}/download`, {}); toast(r.ok ? "AI 모델 내려받기를 시작했습니다 — 설정 > 모델 관리에서 진행 상황 확인" : r.error, !r.ok);
      api("/api/settings", { ai: { first_run_done: true, local_model: m.id } }); $("#welcome").classList.add("hidden");
    };
    $("#wLater").onclick = () => { api("/api/settings", { ai: { first_run_done: true } }); $("#welcome").classList.add("hidden"); };
  } catch (x) { console.warn(x); }
}
$("[data-wclose]").addEventListener("click", () => $("#welcome").classList.add("hidden"));
setTimeout(welcome, 1500);


/* ---------------- v0.5 3D 홀로그램 아바타 ---------------- */
let AV = null, avWs = null, avFailed = "", avKey = "", avStarting = false, avMode = "";
function avOpts() {
  const a = (settings && settings.avatar) || {};
  return { color: a.color, glow: a.glow, expr: a.expr, motion: a.motion, lip: a.lip, size: a.size, x: a.x, y: a.y, latency: a.latency,
    light: !(settings && settings.perf && settings.perf.mode === "full") };
}
function autoQuality() {
  try {
    const c = document.createElement("canvas"), gl = c.getContext("webgl2") || c.getContext("webgl");
    if (!gl) return "none";
    const ext = gl.getExtension("WEBGL_debug_renderer_info");
    const r = ext ? gl.getParameter(ext.UNMASKED_RENDERER_WEBGL) : gl.getParameter(gl.RENDERER);
    window.__gpu = r;
    if (/swiftshader|llvmpipe|software|basic render|mesa offscreen/i.test(r)) return "low";
    if (/nvidia|geforce|rtx|quadro|radeon rx|radeon pro|apple m\d|arc a\d/i.test(r)) return (settings && settings.perf && settings.perf.mode === "full") ? "high" : "balanced";
    return "balanced";
  } catch (e) { return "balanced"; }
}
async function avatarApply() {
  if (!settings || !settings.avatar) return;
  if (avMode && avMode !== settings.avatar.mode) avFailed = "";      // 사용자가 표시 방식을 바꾸면 다시 시도
  avMode = settings.avatar.mode;
  const a = settings.avatar, want = (a.mode === "avatar" || a.mode === "core") && !avFailed;
  const key = JSON.stringify(a);
  if (AV && AV.kind !== a.mode) { avatarStop(true); if (want) return avatarStart(); }
  if (want && !AV && !avStarting) return avatarStart();
  if (!want && AV) return avatarStop();
  if (AV && key !== avKey) {
    avKey = key;
    const q = a.quality === "auto" ? AV.q : a.quality;
    if (AV.setSettings({ ...avOpts(), quality: q }) === "reload") { avatarStop(true); avatarStart(); }
  }
  renderAvState();
}
async function avatarStart(forceQ) {
  avStarting = true;
  const a = settings.avatar;
  let q = forceQ || (a.quality === "auto" ? autoQuality() : a.quality);
  if (q === "none") { avatarFail("이 화면에서는 3D 그래픽(WebGL)을 쓸 수 없습니다"); avStarting = false; return; }
  const isCore = a.mode === "core";
  try {
    const stage = $("#avatarStage");
    stage.classList.toggle("core-mode", isCore); document.body.classList.toggle("core-mode", isCore);
    stage.classList.remove("hidden");
    if (isCore) {
      // v0.6 에너지 코어 (기본) — 가벼운 순수 WebGL
      const mod = await import("/static/core/core.js");
      AV = new mod.EveCore(stage, { quality: q === "high" && !forceQ ? "high" : q, ...avOpts(), onFail: avatarFail });
    } else {
      const mod = await import("/static/avatar/avatar.js");
      AV = new mod.EveAvatar(stage, { quality: q, ...avOpts(), onFail: avatarFail });
    }
    AV.kind = a.mode;
    AV.onSlow = (nq) => { toast(`화면이 느려 표시 품질을 낮춥니다 (${nq === "low" ? "저사양" : "균형"})`); avatarStop(true); avatarStart(nq); };
    await AV.init();
    avKey = JSON.stringify(a);
    document.body.classList.add("avatar-on");
    $("#avFull").classList.remove("hidden");
    if (state) AV.setState(state);
    avatarSocket();
  } catch (e) {
    avatarFail(e && e.message ? e.message : String(e));
  }
  avStarting = false;
  renderAvState();
}
function avatarStop(keepWs) {
  if (AV) { try { AV.dispose(); } catch (e) {} }
  AV = null;
  document.body.classList.remove("avatar-on", "avatar-full", "core-mode");
  $("#avatarStage").classList.add("hidden"); $("#avatarStage").classList.remove("core-mode"); $("#avFull").classList.add("hidden"); $("#avOverlay").classList.add("hidden");
  if (!keepWs && avWs) { try { avWs.onclose = null; avWs.close(); } catch (e) {} avWs = null; }
}
function avatarFail(msg) {
  avFailed = msg || "알 수 없는 오류";
  avatarStop();
  toast(`그래픽 표시를 할 수 없어 기존 원형 인터페이스로 전환했습니다 — ${avFailed}`, true);
  renderAvState();
}
function renderAvState() {
  const el = $("#avState"); if (!el) return;
  el.innerHTML = AV ? `${AV.kind === "core" ? "에너지 코어" : "홀로그램 아바타"} 표시 중 · 품질 ${({ high: "고품질", balanced: "균형", low: "저사양" })[AV.q]} · 약 ${Math.round(AV.fps || 0)} fps${window.__gpu ? " · " + esc(window.__gpu) : ""}`
    : avFailed ? `<span style="color:var(--caution)">원형 인터페이스로 전환됨 — ${esc(avFailed)}</span> <button class="btn ghost sm" id="avRetry">다시 시도</button>` : "원형 인터페이스 사용 중";
  const r = $("#avRetry"); if (r) r.onclick = () => { avFailed = ""; avatarApply(); };
}
function avatarSocket() {
  if (avWs && avWs.readyState <= 1) return;
  avWs = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws/avatar`);
  avWs.onmessage = (e) => {
    if (!AV) return;
    const m = JSON.parse(e.data);
    if (m.type === "hello" || m.type === "state") AV.setState(m.state, m.emotion, m.intensity);
    else if (m.type === "utterance") AV.utterance(m);
    else if (m.type === "utterance_end") AV.utteranceEnd(m);
    else if (m.type === "level") { AV.setLevel(m.out); if (AV.setMic) AV.setMic(m.in); }
  };
  avWs.onclose = () => { if (AV) setTimeout(avatarSocket, 1500); };
}
function avatarFull(on) {
  if (!AV) return;
  document.body.classList.toggle("avatar-full", on);
  $("#avOverlay").classList.toggle("hidden", !on);
  if (on) { $("#settings").classList.add("hidden"); setTimeout(() => $("#avInput").focus(), 50); }
}
$("#avFull").addEventListener("click", () => avatarFull(true));
$("#avFull2").addEventListener("click", () => { if (!AV) { toast("먼저 '화면 중앙 표시'를 에너지 코어 또는 3D 아바타로 바꿔 주세요"); return; } avatarFull(true); });
$("#avExit").addEventListener("click", () => avatarFull(false));
$("#avReset").addEventListener("click", () => api("/api/settings", { avatar: { color: "#ff2a3a", glow: 1, expr: 1, motion: 1, lip: 1, size: 1, x: 0, y: 0, latency: 0.06, quality: "auto" } }).then((d) => { settings = d; fillSettings(false); avatarApply(); }));
$("#avAsk").addEventListener("submit", (e) => { e.preventDefault(); const i = $("#avInput"); ask(i.value); i.value = ""; });
$("#avMic").addEventListener("mousedown", pttStart); $("#avMic").addEventListener("mouseup", pttStop); $("#avMic").addEventListener("mouseleave", pttStop);
document.addEventListener("keydown", (e) => {
  const typing = ["INPUT", "SELECT", "TEXTAREA"].includes(document.activeElement.tagName);
  if (e.code === "KeyF" && !typing && AV) avatarFull(!document.body.classList.contains("avatar-full"));
  if (e.code === "Escape" && document.body.classList.contains("avatar-full")) avatarFull(false);
});
new MutationObserver(() => { $("#avCaption").textContent = $("#caption").textContent; }).observe($("#caption"), { childList: true, characterData: true, subtree: true });
// 호출·말 시작에 즉시 반응 (서버 상태보다 먼저 시선·발광)
const _origHandle = handle;
handle = function (m) {
  _origHandle(m);
  if (!AV) return;
  if (m.type === "mic" && (m.awake || m.speech)) AV.setState("listening");
  if (m.type === "stop_audio") AV.stopSpeaking();
};
// 프로그램 종료 시 홀로그램 소멸 연출 (창이 닫히기 전에 호출됨)
window.eveShutdown = async () => { if (AV) await AV.dissolve(); return true; };


/* ---------------- v0.7 학습된 대화 방식 ---------------- */
async function loadLearned() {
  const el = $("#learnedStyle"); if (!el) return;
  try {
    const d = await (await fetch("/api/persona/learned")).json();
    const bar = (v) => `${v > 0 ? "+" : ""}${v.toFixed(2)}`;
    el.innerHTML = `${esc(d.describe)}<br>답 길이 ${bar(d.state.verbosity)} · 위트 ${bar(d.state.humor)} · 말투 격식 ${bar(d.state.formality)}` +
      (d.style ? `<br>${esc(d.style.replace("[사용자 대화 습관] ", "대화 습관: "))}` : "") +
      (d.log && d.log.length ? `<br>최근 조정: ${d.log.slice(-3).map((x) => esc(x.why)).join(", ")}` : "");
  } catch (e) { el.textContent = "불러오지 못했습니다"; }
}
document.addEventListener("click", (e) => {
  const t = e.target.closest && e.target.closest("[data-tab]");
  if (t && t.dataset.tab === "persona") loadLearned();
  if (e.target.id === "learnedReset") fetch("/api/persona/learned/reset", { method: "POST" }).then(loadLearned);
});

/* ---------------- v0.8 작업 · 업무 ---------------- */
const JST = { planned: "계획", awaiting: "승인 대기", running: "진행 중", done: "완료", failed: "실패", cancelled: "취소됨",
  rejected: "실행 안 함", interrupted: "중단됨", retried: "다시 실행함", dismissed: "정리됨" };
const SST = { wait: "○", run: "◐", done: "●", fail: "✕", skip: "–" };
let jobHide = null;
function stepLine(s, showExpect) {
  return `<li class="st ${s.status}"><i>${SST[s.status] || "○"}</i><span>${esc(s.desc)}${s.action ? ` <em class="act a-${esc(s.action)}">${esc(s.action)}${s.policy === "ask" ? " · 승인" : ""}</em>` : ""}
    ${showExpect && s.expect ? `<small>예상 결과: ${esc(s.expect)}</small>` : ""}${!showExpect && s.result && s.status !== "wait" ? `<small>${esc(s.result.slice(0, 140))}</small>` : ""}</span></li>`;
}
function renderJob(j) {
  const c = $("#jobCard"); if (!c) return;
  clearTimeout(jobHide);
  if (!j) { c.classList.add("hidden"); return; }
  const pct = Math.round((j.progress || 0) * 100);
  if (j.status === "awaiting") {
    c.innerHTML = `<div class="jh"><b>작업 계획</b><span>${esc(j.title)}</span></div><ol>${j.steps.map((s) => stepLine(s, true)).join("")}</ol>
      <div class="jn">승인이 필요한 권한: ${esc((j.needs || []).join(", "))}. 파일 삭제·덮어쓰기는 하지 않습니다.</div>
      <div class="btns"><button class="btn ghost sm" data-job="${j.id}" data-ja="reject">취소</button><button class="btn sm" data-job="${j.id}" data-ja="approve">실행</button></div>`;
  } else if (j.status === "running") {
    c.innerHTML = `<div class="jh"><b>작업 중</b><span>${esc(j.title)}</span><button class="btn ghost sm" data-job="${j.id}" data-ja="cancel">중지</button></div>
      <div class="bar"><i style="width:${pct}%"></i></div><ol>${j.steps.map((s) => stepLine(s, false)).join("")}</ol>`;
  } else {
    c.innerHTML = `<div class="jh"><b>${esc(JST[j.status] || j.status)}</b><span>${esc(j.title)}</span>${j.undo ? `<button class="btn ghost sm" data-job="${j.id}" data-ja="undo">되돌리기</button>` : ""}</div>
      <div class="jn">${esc((j.result || "").slice(0, 220))}</div>`;
    jobHide = setTimeout(() => c.classList.add("hidden"), j.undo ? 30000 : 9000);
  }
  c.className = "job-card " + j.status;
  if ($("#jobList") && $("[data-page=jobs]").classList.contains("on")) loadJobs();
}
document.addEventListener("click", async (e) => {
  const b = e.target.closest && e.target.closest("[data-ja]"); if (!b) return;
  const a = b.dataset.ja, id = b.dataset.job;
  if (a === "undo" && !confirm("정리로 옮긴 파일을 원래 위치로 되돌릴까요?")) return;
  b.disabled = true;
  try {
    const r = await api(`/api/jobs/${id}/${a}`, {});
    if (a === "undo") toast(`파일 ${r.restored}개를 원래 위치로 돌려놨습니다`);
    if (a === "reject") renderJob(null);
  } catch (x) { toast(x.message, true); }
  b.disabled = false; if ($("[data-page=jobs]").classList.contains("on")) loadJobs();
});
async function loadJobs() {
  const d = await api("/api/jobs");
  $("#jobList").innerHTML = d.items.length ? d.items.map((j) => `<div class="job ${j.status}">
      <div class="jh"><b>${esc(JST[j.status] || j.status)}</b><span>${esc(j.title)}</span><small>${new Date(j.created * 1000).toLocaleString("ko-KR")}</small>
      ${j.status === "awaiting" ? `<button class="btn sm" data-job="${j.id}" data-ja="approve">실행</button><button class="btn ghost sm" data-job="${j.id}" data-ja="reject">취소</button>` : ""}
      ${j.status === "running" ? `<button class="btn ghost sm" data-job="${j.id}" data-ja="cancel">중지</button>` : ""}
      ${j.undo ? `<button class="btn ghost sm" data-job="${j.id}" data-ja="undo">되돌리기</button>` : ""}</div>
      <div class="req">“${esc(j.request)}”</div><ol>${j.steps.map((s) => stepLine(s, false)).join("")}</ol>
      ${j.result ? `<div class="jn">${esc(j.result)}</div>` : ""}</div>`).join("")
    : `<div class="empty">아직 작업 기록이 없습니다. "출장비 엑셀 찾아서 요약해줘"처럼 말해 보세요.</div>`;
}
async function loadPC() {
  const d = await api("/api/pc?window=1").catch(() => null); if (!d) return;
  const s = d.snapshot, gb = (x) => x == null ? "-" : x + " GB";
  const disks = (s.disks || []).map((k) => `${esc(k.label || k.path)} 여유 ${k.free_gb} GB (${k.free_pct}%)`).join(" · ");
  const gpu = (s.gpu || []).map((g) => `${esc(g.name)} ${g.util}% · ${g.temp}°C · 메모리 ${g.mem_used_gb}/${g.mem_total_gb} GB`).join("<br>") || `<span class="hint">${esc(d.gpu_note)}</span>`;
  $("#pcBox").innerHTML = `<b>${esc(d.describe)}</b>
    <table class="kv"><tr><td>CPU</td><td>${s.cpu}% (${s.cpu_count}스레드)</td></tr><tr><td>메모리</td><td>${gb(s.ram_used_gb)} / ${gb(s.ram_total_gb)} (${s.ram_pct}%)</td></tr>
    <tr><td>저장공간</td><td>${disks || "-"}</td></tr><tr><td>네트워크</td><td>${s.online === false ? "연결 안 됨" : s.online ? "연결됨" : "확인 중"}${s.net ? ` · ↓${(s.net.down_kbps / 1000).toFixed(2)} ↑${(s.net.up_kbps / 1000).toFixed(2)} Mbps` : ""}</td></tr>
    <tr><td>GPU</td><td>${gpu}</td></tr><tr><td>EVE 메모리</td><td>${s.eve_mem_mb} MB</td></tr>
    <tr><td>활성 창</td><td>${d.window ? esc(`${d.window.app} — ${d.window.title}`) : d.screen_policy === "allow" ? "읽을 수 없음 (Ubuntu 는 xdotool 필요)" : `권한 '${esc(POL[d.screen_policy] || d.screen_policy)}' — 권한 탭의 '현재 활성 창 제목 읽기'를 허용하면 표시`}</td></tr>
    <tr><td>주요 프로그램</td><td>${d.programs.filter((p) => p.known).map((p) => esc(p.name)).join(", ") || "-"}</td></tr>
    <tr><td>이상 징후</td><td>${d.anomalies.map((a) => esc(a.text)).join("<br>") || "없음"}</td></tr></table>`;
}
async function loadTodos() {
  const d = await api(`/api/todos?status=${$("#todoFilter").value}`);
  $("#todoList").innerHTML = d.items.length ? d.items.map((t) => `<div class="mem todo ${t.status}" data-tid="${t.id}">
      <span class="k">${t.due ? new Date(t.due * 1000).toLocaleString("ko-KR", { month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit" }) : "마감 없음"}${t.project ? "<br>" + esc(t.project) : ""}</span>
      <span class="t">${esc(t.text)}</span>
      <span class="a">${t.status === "open" ? `<button data-ta="done" title="완료">✓</button>` : `<button data-ta="open" title="되살리기">↺</button>`}<button data-ta="del" title="삭제">✕</button></span></div>`).join("")
    : `<div class="empty">${$("#todoFilter").value === "open" ? "남은 할 일이 없습니다" : "기록 없음"}</div>`;
}
$("#todoAdd").addEventListener("click", async () => { const t = $("#todoText").value.trim(); if (!t) return; await api("/api/todos", { text: t }); $("#todoText").value = ""; loadTodos(); });
$("#todoText").addEventListener("keydown", (e) => { if (e.key === "Enter") $("#todoAdd").click(); });
$("#todoFilter").addEventListener("change", loadTodos);
$("#todoList").addEventListener("click", async (e) => {
  const a = e.target.dataset.ta, row = e.target.closest(".mem"); if (!a || !row) return;
  const id = row.dataset.tid;
  if (a === "del") { if (!confirm("이 할 일을 삭제할까요?")) return; await fetch(`/api/todos/${id}`, { method: "DELETE" }); }
  else await fetch(`/api/todos/${id}`, { method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ status: a }) });
  loadTodos();
});
async function loadWork() {
  const d = await api("/api/work");
  if (document.activeElement !== $("#workRoots")) $("#workRoots").value = (settings.work.roots || []).join("\n");
  $("#workRoots").placeholder = d.roots.join("\n");
  $("#workInfo").innerHTML = `지금 허용된 폴더: ${d.roots.map(esc).join(" · ")}<br>저장 폴더: ${esc(d.output_dir)}<br>문서 요약에 쓰는 AI: ${d.doc_external ? "외부 AI (개인정보 탭에서 '업무 문서 내용' 공유를 켬 · 매번 승인)" : "내장 AI (문서가 PC 밖으로 나가지 않음)"}`;
  $("#appList").innerHTML = d.apps.map((a) => `<div class="mem" data-app="${esc(a.name)}"><span class="k">${a.builtin ? "기본" : "등록"}</span>
      <span class="t">${esc(a.name)} <small class="hint">${a.available ? esc(a.path || "") : "이 PC에서 찾지 못함"}</small></span>
      <span class="a">${a.builtin ? "" : `<button data-appdel="${esc(a.name)}">✕</button>`}</span></div>`).join("");
  loadPC(); loadTodos();
}
$("#workRoots").addEventListener("change", () => api("/api/settings", { work: { roots: $("#workRoots").value.split("\n").map((x) => x.trim()).filter(Boolean) } }).then((d) => { settings = d; loadWork(); toast("허용 폴더를 바꿨습니다"); }));
$("#appAdd").addEventListener("click", async () => {
  const name = $("#appName").value.trim(), path = $("#appPath").value.trim(); if (!name || !path) return toast("이름과 경로를 입력하세요", true);
  const apps = (settings.work.apps || []).filter((a) => a.name !== name).concat([{ name, path }]);
  settings = await api("/api/settings", { work: { apps } }); $("#appName").value = $("#appPath").value = ""; loadWork();
});
$("#appList").addEventListener("click", async (e) => {
  const n = e.target.dataset.appdel; if (!n) return;
  settings = await api("/api/settings", { work: { apps: (settings.work.apps || []).filter((a) => a.name !== n) } }); loadWork();
});
$("#pcRefresh").addEventListener("click", loadPC);
$("#jobsRefresh").addEventListener("click", loadJobs);
async function loadMemExtra() {
  const o = await api("/api/memory/overview").catch(() => null);
  if (o) {
    $("#memOverview").innerHTML = [["단기 기억 (이번 대화)", o.short_term], ["장기 기억", o.long_term], ["선호", o.preferences], ["업무 기억 (업무·문서)", o.work],
      ["남은 할 일", o.todos_open], ["작업 기록", o.jobs]].map(([k, v]) => `<div><b>${v}</b><span>${k}</span></div>`).join("") +
      `<p class="hint">학습된 대화 방식: ${esc(o.learned_style || "없음")}</p>`;
    const sel = $("#memProj"), cur = sel.value;
    sel.innerHTML = `<option value="">모든 프로젝트</option>` + o.projects.map((p) => `<option>${esc(p)}</option>`).join(""); sel.value = cur;
  }
  const b = await api("/api/memory/backups").catch(() => null);
  if (b) {
    $("#backupFolder").textContent = b.folder;
    $("#backupList").innerHTML = b.items.length ? b.items.map((x) => `<div class="mem" data-bk="${esc(x.name)}"><span class="k">${new Date(x.t * 1000).toLocaleString("ko-KR")}<br>v${esc(x.version)}</span>
      <span class="t">${esc(x.note || "백업")} · 기억 ${x.memories}개 · 할 일 ${x.todos}개 · ${(x.size / 1024).toFixed(0)} KB</span>
      <span class="a"><button data-bka="restore" title="이 백업으로 복원">복원</button></span></div>`).join("") : `<div class="empty">백업이 없습니다</div>`;
  }
}
$("#memBackup").addEventListener("click", async () => { const r = await api("/api/memory/backup", {}); toast(`백업했습니다: ${r.name}`); loadMemExtra(); });
$("#backupList").addEventListener("click", async (e) => {
  const row = e.target.closest(".mem"); if (!row || e.target.dataset.bka !== "restore") return;
  if (!confirm("이 백업으로 기억·할 일·작업 기록을 복원할까요?\n현재 상태는 복원 직전에 자동으로 백업됩니다.")) return;
  const ws = confirm("설정도 함께 복원할까요? (취소 = 기억만 복원)");
  try { const r = await api("/api/memory/restore", { name: row.dataset.bk, confirm: true, with_settings: ws }); toast(`복원했습니다 (기억 ${r.memories}개). 복원 전 상태: ${r.safety_backup}`); loadMemory(); loadMemExtra(); }
  catch (x) { toast(x.message, true); }
});
$("#memProj").addEventListener("change", loadMemory);
const ACT_ORDER = ["조회", "실행", "수정", "삭제", "외부 전송"];
const _loadPerms0 = loadPerms;
loadPerms = async function () {
  await _loadPerms0();
  const d = await api("/api/permissions");
  $("#permTable").innerHTML = ACT_ORDER.map((act) => {
    const cs = d.capabilities.filter((c) => (c.action || "조회") === act); if (!cs.length) return "";
    return `<div class="group-h">${act}</div>` + cs.map((c) => `<div class="perm"><div>${esc(c.name)}<small>${esc(c.id)}${c.note ? " · " + esc(c.note) : ""}${c.always_ask ? " · 되돌리기 어려운 작업이라 '허용'으로 바꿀 수 없음" : ""}</small></div>
      <span class="cat ${c.category}">${c.risk === "high" ? "위험 높음" : c.risk === "medium" ? "주의" : "낮음"}</span>
      ${c.locked ? `<span class="lock">🔒 ${POL[c.policy]} (잠김)</span>` : `<select data-cap="${c.id}">${Object.entries(POL).filter(([k]) => !(c.always_ask && k === "allow")).map(([k, v]) => `<option value="${k}" ${k === c.policy ? "selected" : ""}>${v}</option>`).join("")}</select>`}</div>`).join("");
  }).join("");
};
const _origHandle2 = handle;
handle = function (m) {
  _origHandle2(m);
  if (m.type === "job") renderJob(m.data);
  if (m.type === "hello") api("/api/jobs").then((d) => d.active && renderJob(d.active)).catch(() => {});
};
document.addEventListener("click", (e) => {
  const t = e.target.closest && e.target.closest("[data-tab]");
  if (!t) return;
  if (t.dataset.tab === "work") loadWork();
  if (t.dataset.tab === "jobs") loadJobs();
  if (t.dataset.tab === "memory") loadMemExtra();
  if (t.dataset.tab === "limits") loadLimits();
});

/* ---------------- v0.11 기체별 운용 기준 ---------------- */
let LIM = null;
function escQ(x) { return String(x ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c])); }
function renderLimits() {
  const box = $("#limProfiles"); if (!box || !LIM) return;
  const names = Object.keys(LIM.profiles);
  box.innerHTML = names.length ? names.map((n) => {
    const p = LIM.profiles[n];
    const rows = Object.entries(LIM.fields).map(([k, f]) =>
      `<label class="row"><span>${escQ(f.label)}${f.unit ? " (" + escQ(f.unit) + ")" : ""} <small>기본 ${f.default}</small></span>` +
      `<input data-lim="${escQ(n)}" data-f="${k}" inputmode="decimal" value="${p[k] ?? ""}" placeholder="기본값"></label>`).join("");
    return `<div class="card"><div class="group-h">${escQ(n)}<button class="btn ghost sm" data-limdel="${escQ(n)}" style="margin-left:auto">삭제</button></div>` +
      `<label class="row"><span>출처 (예: 제조사 설명서, 회사 운용 기준)</span><input data-lim="${escQ(n)}" data-f="source" value="${escQ(p.source || "")}"></label>${rows}</div>`;
  }).join("") : `<p class="hint">등록된 기준이 없습니다. 모든 기체가 기본값(${escQ(LIM.default_source)})을 씁니다.</p>`;
  const as = $("#limAssign");
  as.innerHTML = (LIM.vehicles || []).map((v) => `<label class="row"><span>${escQ(v.name)} (${v.vid}번)</span><select data-limv="${v.vid}">` +
    `<option value="">기본값</option>` + names.map((n) => `<option ${LIM.assign[String(v.vid)] === n ? "selected" : ""}>${escQ(n)}</option>`).join("") +
    `</select></label>`).join("") || `<p class="hint">연결된 기체가 없습니다. 기체가 연결되면 여기서 기준을 지정할 수 있습니다.</p>`;
}
async function loadLimits() { try { LIM = await api("/api/limits"); renderLimits(); } catch (e) { $("#limMsg").textContent = "불러오기 실패"; } }
function collectLimits() {
  document.querySelectorAll("[data-lim]").forEach((i) => {
    const p = LIM.profiles[i.dataset.lim]; if (!p) return;
    const v = i.value.trim();
    if (i.dataset.f === "source") p.source = v; else if (v === "") delete p[i.dataset.f]; else p[i.dataset.f] = v;
  });
  document.querySelectorAll("[data-limv]").forEach((s) => { if (s.value) LIM.assign[s.dataset.limv] = s.value; else delete LIM.assign[s.dataset.limv]; });
}
document.addEventListener("click", async (e) => {
  if (!LIM) return;
  if (e.target.id === "limAdd") {
    collectLimits();
    const n = $("#limNewName").value.trim(); if (!n || LIM.profiles[n]) return;
    LIM.profiles[n] = { source: "" }; $("#limNewName").value = ""; renderLimits();
  } else if (e.target.dataset && e.target.dataset.limdel) {
    collectLimits(); delete LIM.profiles[e.target.dataset.limdel]; renderLimits();
  } else if (e.target.id === "limSave") {
    collectLimits();
    try {
      await api("/api/limits", { profiles: LIM.profiles, assign: LIM.assign });
      $("#limMsg").textContent = "저장했어요."; loadLimits();
    } catch (err) { $("#limMsg").textContent = "저장 실패: " + (err.message || err); }
  }
});

/* ---------------- v0.9 인격 상태 · 배운 점 ---------------- */
const LK = { correction: "정정", failure: "실패에서", repeat: "다시 물음", procedure: "알려 주신 방식", sequence: "작업 순서" };
async function loadMind() {
  const box = $("#mindBox"); if (!box) return;
  try {
    const d = await api("/api/mind");
    const a = d.affect, r = d.relation, s = d.self;
    const top = Object.entries(a.values).filter(([k]) => k !== "warmth").map(([k, v]) => [k, v - a.base[k]]).sort((x, y) => y[1] - x[1]).slice(0, 3)
      .filter(([, dv]) => dv > 0.05).map(([k]) => a.names[k]).join(" · ") || "평온";
    const stage = { new: "알아 가는 중", familiar: "익숙한 동료", close: "오래 함께 일한 동료" }[r.stage];
    const eng = (s.engines || []).map((e) => e.model).slice(-3).join(" → ");
    box.innerHTML = `상태: <b>${esc(top)}</b> · 관계: ${esc(stage)} (친밀도 ${Math.round(r.familiarity * 100)}, ${r.days}일 대화) · 가동 ${s.state.boots}번째` +
      `<br>실적: 작업 완료 ${s.state.track.jobs_done} · 실패 ${s.state.track.jobs_failed} · 판단 ${s.state.track.judgments} · 정정받음 ${s.state.track.corrected}` +
      (eng ? `<br>거쳐 온 AI 엔진: ${esc(eng)} (엔진이 바뀌어도 기억·성격은 그대로)` : "") +
      (d.goals.length ? `<br>기억 중인 목표: ${d.goals.map(esc).join(" / ")}` : "");
    const L = await api("/api/mind/lessons");
    $("#lessonList").innerHTML = L.items.length ? L.items.map((x) => `<div class="mem ${x.active ? "" : "off"}" data-lid="${x.id}">
      <span class="k">${esc(LK[x.kind] || x.kind)}${x.count > 1 ? `<br>${x.count}번` : ""}</span><span class="t">${esc(x.text)}</span>
      <span class="a"><button data-la="toggle" title="${x.active ? "끄기" : "켜기"}">${x.active ? "⏸" : "▶"}</button><button data-la="del" title="삭제">✕</button></span></div>`).join("")
      : `<div class="empty">아직 배운 점이 없습니다. 이브의 답을 "틀렸어, …"처럼 바로잡거나 "앞으로 ○○할 때는 △△해 줘"라고 알려 주면 여기에 쌓입니다.</div>`;
  } catch (e) { box.textContent = "불러오지 못했습니다"; }
}
document.addEventListener("click", async (e) => {
  const t = e.target;
  if (t.dataset && t.dataset.la) {
    const row = t.closest(".mem"), id = row.dataset.lid;
    if (t.dataset.la === "del") await fetch(`/api/mind/lessons/${id}`, { method: "DELETE" });
    else await fetch(`/api/mind/lessons/${id}`, { method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ active: row.classList.contains("off") }) });
    loadMind();
  }
  if (t.dataset && t.dataset.mreset) {
    const label = { lessons: "배운 점을 모두 지울까요?", relation: "관계·대화 방식 학습을 초기화할까요?", affect: "인격 상태를 기준값으로 되돌릴까요?" }[t.dataset.mreset];
    if (!confirm(label)) return;
    await api("/api/mind/reset", { part: t.dataset.mreset }); toast("초기화했습니다"); loadMind(); if (typeof loadLearned === "function") loadLearned();
  }
  const tab = t.closest && t.closest("[data-tab]");
  if (tab && tab.dataset.tab === "persona") loadMind();
});
const _origHandle3 = handle;
handle = function (m) {
  _origHandle3(m);
  if (m.type === "mind" && typeof AV !== "undefined" && AV && AV.setMood) AV.setMood(m.core);
};

/* ---------------- v0.10 작업 중 코어 표시 · 방해 금지 표시 ---------------- */
const _origHandle4 = handle;
handle = function (m) {
  _origHandle4(m);
  if (m.type === "job" && typeof AV !== "undefined" && AV && AV.setWorking) AV.setWorking(m.data && m.data.status === "running");
  if (m.type === "reply" || m.type === "hello" || m.type === "status") refreshDnd();
};
async function refreshDnd() {
  try {
    const st = await api("/api/settings");
    const until = (st.proactive && st.proactive.dnd_until) || 0, chip = $("#dndChip");
    const on = until * 1000 > Date.now();
    chip.classList.toggle("hidden", !on);
    if (on) chip.textContent = "방해 금지 ~" + new Date(until * 1000).toLocaleTimeString("ko-KR", { hour: "2-digit", minute: "2-digit" });
  } catch (e) { /* 무시 */ }
}
$("#dndChip").addEventListener("click", async () => { await api("/api/settings", { proactive: { dnd_until: 0 } }); refreshDnd(); toast("방해 금지를 풀었습니다"); });
setInterval(refreshDnd, 60000); refreshDnd();
