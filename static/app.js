// Ghost Music Studio: the page. The tree of takes (left), the Ghost and its chat (right), the player (bottom).
import * as boo from "./boo.js";

const $ = (s) => document.querySelector(s);
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const fmt = (s) => { s = Math.max(0, s || 0); return `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`; };
const store = { get(k) { try { return localStorage.getItem(k); } catch (_) { return null; } }, set(k, v) { try { localStorage.setItem(k, v); } catch (_) {} } };
const RATE = 48000;

let pid = null, view = null, catalog = null, es = null, seenLines = 0, voiceOn = store.get("gms.voice") === "1";
let selected = null;  // the node the take panel shows

async function api(path, body, method) {
  const r = await fetch(path, body === undefined && !method ? {} : { method: method || "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}) });
  let data = null; try { data = await r.json(); } catch (_) {}
  if (!r.ok) throw new Error((data && data.error) || `HTTP ${r.status}`);
  return data;
}
function toast(text) { const d = document.createElement("div"); d.className = "line ghost"; d.innerHTML = `<div class="bubble warn">${esc(text)}</div>`; $("#lines").append(d); $("#lines").scrollTop = 1e9; }
function thinking(on, text) { $("#thinking").textContent = on ? (text || "Boo is thinking…") : ""; boo.setState(on ? "thinking" : "idle"); }

// ---------------------------------------------------------------- the Ghost
boo.mount($("#booHost"), { state: (s, label) => { $("#booState").textContent = label || s; } });

async function speakLine(text) {
  if (!voiceOn || !text) return;
  try {
    const r = await fetch("/api/tts", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ text: text.slice(0, 500) }) });
    if (r.ok) await boo.speak(await r.arrayBuffer());
  } catch (_) {}
}
$("#voiceBtn").onclick = () => { voiceOn = !voiceOn; store.set("gms.voice", voiceOn ? "1" : "0"); paintVoice(); boo.ensureAudio(); };
function paintVoice() { $("#voiceBtn").textContent = voiceOn ? "Voice on" : "Voice off"; $("#voiceBtn").classList.toggle("on", voiceOn); }
paintVoice();

async function act(action, payload) {
  boo.ensureAudio();
  thinking(true);
  try { await api(`/api/projects/${pid}/act`, { action, payload: payload || {} }); }
  catch (e) { toast(e.message); }
  finally { thinking(false); }
}
async function say(text) {
  if (!text.trim() || !pid) return;
  thinking(true);
  try { await api(`/api/projects/${pid}/say`, { text }); } catch (e) { toast(e.message); } finally { thinking(false); }
}
$("#sendBtn").onclick = () => { const t = $("#say").value; $("#say").value = ""; say(t); };
$("#say").addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); $("#sendBtn").click(); } });

// ---------------------------------------------------------------- the mic: hold to talk, Whisper on the server
let rec = null;
async function micDown() {
  if (rec || !pid) return;
  try {
    const ctx = boo.ensureAudio();
    const stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } });
    const src = ctx.createMediaStreamSource(stream), proc = ctx.createScriptProcessor(4096, 1, 1), chunks = [];
    proc.onaudioprocess = (e) => chunks.push(new Float32Array(e.inputBuffer.getChannelData(0)));
    src.connect(proc); proc.connect(ctx.destination);
    rec = { stream, src, proc, chunks, rate: ctx.sampleRate };
    boo.listen(stream); $("#mic").classList.add("rec");
  } catch (e) { toast("The microphone is not available here: " + e.message); }
}
async function micUp() {
  if (!rec) return;
  const r = rec; rec = null;
  r.proc.disconnect(); r.src.disconnect(); r.stream.getTracks().forEach((t) => t.stop()); boo.listen(null); $("#mic").classList.remove("rec");
  const n = r.chunks.reduce((a, c) => a + c.length, 0); if (n < r.rate * 0.3) return;
  const all = new Float32Array(n); let o = 0; for (const c of r.chunks) { all.set(c, o); o += c.length; }
  const ratio = r.rate / 16000, out = new Float32Array(Math.floor(n / ratio));
  for (let i = 0; i < out.length; i++) out[i] = all[Math.floor(i * ratio)];
  thinking(true, "listening…");
  try {
    const res = await fetch("/api/asr", { method: "POST", headers: { "Content-Type": "application/octet-stream" }, body: out.buffer });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || "no speech recognizer");
    thinking(false);
    if (data.text) await say(data.text);
  } catch (e) { thinking(false); toast(e.message); }
}
if (window.isSecureContext && navigator.mediaDevices) {
  $("#mic").addEventListener("pointerdown", (e) => { e.preventDefault(); micDown(); });
  $("#mic").addEventListener("pointerup", micUp); $("#mic").addEventListener("pointerleave", micUp);
} else {
  // plain http (not localhost): browsers keep the microphone closed, so the Talk button records a voice memo instead
  $("#mic").title = "Record a voice memo for the Ghost (the live microphone needs the https address)";
  $("#mic").addEventListener("click", () => { if (pid) $("#memo").click(); else toast("Start a song first."); });
  $("#memo").onchange = async () => {
    const f = $("#memo").files[0]; $("#memo").value = ""; if (!f) return;
    thinking(true, "listening…");
    try {
      const r = await fetch("/api/asr_file", { method: "POST", body: f }); const d = await r.json();
      if (!r.ok) throw new Error(d.error); thinking(false); if (d.text) await say(d.text);
    } catch (e) { thinking(false); toast(e.message); }
  };
}

// ---------------------------------------------------------------- the chat
function renderCard(c) {
  if (c.kind === "style") {
    const s = c.style;
    return `<div class="card"><h4>${String.fromCharCode(65 + c.index)}: ${esc(s.name)}</h4>
      <div>${esc([s.subgenre || s.genre, s.mood, s.groove && s.groove + " groove", s.energy].filter(Boolean).join(" · "))}</div>
      <div class="k">${esc(s.vocal || "")}${s.language ? " · " + esc(s.language) : ""} · ${esc(s.bpm || "free")} BPM · ${esc(s.keyscale || "free key")} · ${esc(s.duration || "free")} s</div>
      ${s.instruments ? `<div class="k">${esc(s.instruments.join(", "))}</div>` : ""}${s.why ? `<div>${esc(s.why)}</div>` : ""}
      <div class="acts"><button data-act="style:pick" data-payload='${esc(JSON.stringify({ index: c.index }))}'>Pick</button><button data-edit-style='${esc(JSON.stringify(s))}'>Edit in panel</button></div></div>`;
  }
  if (c.kind === "lyrics") return `<div class="card">${c.label ? `<div class="k">${esc(c.label)}</div>` : ""}<pre>${esc(c.text)}</pre>${c.editable ? `<div class="acts"><button data-panel="lyrics">Edit</button></div>` : ""}</div>`;
  if (c.kind === "notes") return `<div class="card"><ul>${(c.notes || []).map((n) => `<li>${esc(n)}</li>`).join("")}</ul></div>`;
  if (c.kind === "ensemble") { const i = c.instruments || {}; return `<div class="card"><div>${esc((i.picked || []).join(", ") || "free")}</div>${(i.exclude || []).length ? `<div class="k">no ${esc(i.exclude.join(", no "))}</div>` : ""}</div>`; }
  if (c.kind === "direction") { const d = c.direction; return `<div class="card"><h4>${esc(d.label)}</h4><div class="k">${esc(d.kind)}${d.bpm ? " · " + d.bpm + " BPM" : ""}${d.keyscale ? " · " + esc(d.keyscale) : ""}</div>${d.why ? `<div>${esc(d.why)}</div>` : ""}${d.chorus ? `<pre>${esc(d.chorus)}</pre>` : ""}<div class="acts"><button data-act="make:round" data-payload='${esc(JSON.stringify({ directions: [d] }))}'>Make just this</button></div></div>`; }
  if (c.kind === "upload") return `<div class="card">${uploadSummary(c.upload)}</div>`;
  return "";
}
function uploadSummary(u) {
  if (!u) return "";
  if (u.kind === "midi") return `<h4>${esc(u.name)} (MIDI)</h4><div class="k">became an ABC score: ${u.bars} bars · ${esc(u.ace_key)} · ${u.bpm} BPM · ${u.timesignature}/4 · ${u.seconds}s</div><pre>${esc(u.abc)}</pre>`;
  return `<h4>${esc(u.name)}${u.extracted_from_video ? " (sound from the video)" : ""}</h4><div class="k">${u.seconds}s · about ${esc(u.bpm_estimate || "?")} BPM · maybe ${esc(u.key_estimate || "?")} (estimates)</div><audio controls preload="none" src="/api/uploads/${u.id}/audio.mp3" style="width:100%"></audio><div class="note">${esc(u.limits || "")}</div>`;
}
function renderChat(lines) {
  const box = $("#lines");
  if (lines.length < seenLines) { box.innerHTML = ""; seenLines = 0; }
  const fresh = lines.slice(seenLines);
  for (const [i, l] of fresh.entries()) {
    const d = document.createElement("div");
    d.className = `line ${l.who}`;
    d.innerHTML = `<div class="bubble">${esc(l.text)}</div>${(l.cards || []).map(renderCard).join("")}` +
      (l.actions && l.actions.length ? `<div class="acts">${l.actions.map((a) => `<button data-act="${esc(a.action)}" data-payload='${esc(JSON.stringify(a.payload || {}))}'>${esc(a.label)}</button>`).join("")}</div>` : "");
    box.append(d);
    if (l.who === "ghost" && seenLines > 0) { boo.setEmotion(l.mood || "happy", 3500); speakLine(l.text); }
    if (l.panel && seenLines > 0 && i === fresh.length - 1) openPanel(l.panel);
  }
  // only the newest ghost line keeps its buttons live
  const all = [...box.querySelectorAll(".line.ghost")];
  all.forEach((el, i) => el.classList.toggle("old", i < all.length - 1 && !el.querySelector(".card audio")));
  seenLines = lines.length;
  box.scrollTop = 1e9;
}
document.addEventListener("click", (e) => {
  const b = e.target.closest("[data-act]");
  if (b) { e.preventDefault(); act(b.dataset.act, JSON.parse(b.dataset.payload || "{}")); return; }
  const p = e.target.closest("[data-panel]");
  if (p) { openPanel(p.dataset.panel); return; }
  const s = e.target.closest("[data-edit-style]");
  if (s) { openPanel("style", JSON.parse(s.dataset.editStyle)); return; }
  if (e.target.closest("[data-close]")) e.target.closest("dialog").close();
});

// ---------------------------------------------------------------- the tree
const W = 210, H = 108, GX = 60, GY = 18;
function layout(v) {
  const nodes = v.nodes, pos = {}; let row = 0;
  const showHidden = store.get("gms.hidden") === "1";
  function place(id, depth) {
    const n = nodes[id];
    const kids = n.children.filter((c) => showHidden || !nodes[c].hidden);
    if (!kids.length) { pos[id] = { x: depth, y: row++ }; return pos[id].y; }
    const ys = kids.map((c) => place(c, depth + 1));
    pos[id] = { x: depth, y: (ys[0] + ys[ys.length - 1]) / 2 };
    return pos[id].y;
  }
  place(v.root, 0);
  return pos;
}
function nodeMeta(n) {
  const t = n.timings || {}, p = n.progress || {};
  if (!n.parent) return "the brief";
  if (n.status === "queued") return "waiting for the GPU…";
  if (n.status === "running") {
    if (p.audio_end) return `streaming · ${fmt(p.audio_end / RATE)} made`;
    return p.stage ? `writing the ${p.stage === "abc" ? "score" : p.stage}…${p.abc_bars ? ` (${p.abc_bars} bars)` : ""}` : "starting…";
  }
  if (n.status === "done") return `${fmt(t.audio_s)} · ${n.change === "upload" ? "your recording" : t.total_s ? `made in ${Math.round(t.total_s)} s` : "made elsewhere"}${n.plan ? ` · ${n.plan.bpm} BPM ${n.plan.keyscale}` : ""}`;
  if (n.status === "failed") return "failed: " + (n.error || "");
  return n.status;
}
function renderTree(v) {
  const pos = layout(v), box = $("#nodes"), svg = $("#edges");
  const states = v.states || {};
  let maxX = 0, maxY = 0, html = "", paths = "";
  for (const [id, p] of Object.entries(pos)) {
    const n = v.nodes[id], x = 20 + p.x * (W + GX), y = 20 + p.y * (H + GY);
    maxX = Math.max(maxX, x + W); maxY = Math.max(maxY, y + H);
    if (n.parent && pos[n.parent]) {
      const px = 20 + pos[n.parent].x * (W + GX) + W, py = 20 + pos[n.parent].y * (H + GY) + H / 2;
      const on = states[id] === "active" || states[id] === "ghost";
      paths += `<path d="M${px},${py} C${px + GX / 2},${py} ${x - GX / 2},${y + H / 2} ${x},${y + H / 2}" stroke="${on ? "#9b7bff" : states[id] === "option" ? "#5cf0ff88" : "#2a2840"}" stroke-width="${on ? 2.5 : 1.5}" fill="none"/>`;
    }
    const prog = n.status === "running" ? Math.min(100, ((n.progress || {}).audio_end || 0) / RATE / ((n.plan || {}).duration || (n.spec.style || {}).duration || 120) * 100) : n.status === "done" ? 100 : 0;
    const cls = ["node", states[id], n.parent ? "" : "root", player.node === id ? "playing" : "", cmp.a === id ? "cmpA" : "", cmp.b === id ? "cmpB" : ""].join(" ");
    html += `<div class="${cls}" data-node="${id}" style="left:${x}px;top:${y}px">
      <div class="row1">${n.cover && (n.covers || []).find((c) => c.id === n.cover) ? `<img src="/api/projects/${pid}/nodes/${id}/${(n.covers.find((c) => c.id === n.cover)).file}" alt="" style="width:22px;height:22px;border-radius:4px">` : ""}${n.letter ? `<span class="letter">${n.letter}</span>` : ""}<span class="label" title="${esc(n.label)}">${esc(n.label)}</span>${n.change && n.parent ? `<span class="chip">${esc(n.change)}</span>` : ""}</div>
      <div class="meta">${esc(nodeMeta(n))}${id === v.ghost ? ' <span class="ghostmark">· Boo is here</span>' : ""}</div>
      ${n.parent ? `<div class="bar"><i style="width:${prog}%"></i></div>` : ""}
      <div class="tools">${n.parent ? `<button data-play="${id}" ${n.status === "done" || ((n.progress || {}).audio_end) ? "" : "disabled"}>▶</button>` : ""}
        ${n.parent && states[id] !== "ghost" && n.status !== "failed" ? `<button data-pick="${id}">${n.taken ? "Go here" : "Pick"}</button>` : ""}
        ${!n.parent && states[id] !== "ghost" ? `<button data-goto="${id}">Go back</button>` : ""}
        ${n.parent ? `<button data-cmp="${id}" title="Compare A/B">A/B</button><button class="fav ${n.favourite ? "on" : ""}" data-fav="${id}" title="Favourite">★</button>` : ""}
        ${n.parent && states[id] !== "ghost" && states[id] !== "active" ? `<button data-hide="${id}" title="Hide (never deleted)">${n.hidden ? "Show" : "Hide"}</button>` : ""}
        ${n.status === "failed" ? `<button data-retry="${id}">Retry</button>` : ""}</div></div>`;
  }
  box.innerHTML = html;
  svg.innerHTML = paths;
  $("#world").style.width = maxX + 40 + "px"; $("#world").style.height = maxY + 40 + "px";
  svg.setAttribute("width", maxX + 40); svg.setAttribute("height", maxY + 40);
  if (v.ghost !== lastGhost) {  // keep Boo's take in view when it moves
    lastGhost = v.ghost;
    const el = box.querySelector(`[data-node="${v.ghost}"]`);
    if (el) $("#treePane").scrollTo({ left: Math.max(0, el.offsetLeft - 40), top: Math.max(0, el.offsetTop - $("#treePane").clientHeight / 3), behavior: "smooth" });
  }
}
let lastGhost = null;
$("#nodes").addEventListener("click", async (e) => {
  const b = e.target.closest("button");
  const card = e.target.closest(".node");
  if (!card) return;
  const id = card.dataset.node;
  if (!b) { openTake(id); return; }
  e.stopPropagation();
  if (b.dataset.play) playNode(b.dataset.play);
  else if (b.dataset.pick) { const n = view.nodes[id]; if (n.taken) act("back", { node: id }); else act("pick", { node: id }); }
  else if (b.dataset.goto) act("back", { node: id });
  else if (b.dataset.cmp) compare(id);
  else if (b.dataset.fav) api(`/api/projects/${pid}/mark`, { node: id, favourite: !view.nodes[id].favourite }).catch((x) => toast(x.message));
  else if (b.dataset.hide) api(`/api/projects/${pid}/mark`, { node: id, hidden: !view.nodes[id].hidden }).catch((x) => toast(x.message));
  else if (b.dataset.retry) act("retry", { node: id });
});

// ---------------------------------------------------------------- the player: streams a take while it is made, plays the MP3 once done
const audioA = new Audio(), audioB = new Audio();
audioA.preload = audioB.preload = "auto";
const player = { node: null, mode: null, stream: null };
const cmp = { a: null, b: null, on: "a" };
class Stream {
  constructor(nid) { this.nid = nid; this.fetched = 0; this.next = 0; this.t0 = 0; this.stopped = false; this.sources = []; this.loop(); }
  async loop() {
    const ctx = boo.ensureAudio();
    this.gain = ctx.createGain(); this.gain.connect(ctx.destination);
    this.t0 = ctx.currentTime + 0.25; this.next = this.t0;
    while (!this.stopped) {
      const n = view && view.nodes[this.nid]; if (!n) break;
      const have = (n.progress || {}).audio_end || 0;
      if (have > this.fetched) {
        try {
          const r = await fetch(`/api/projects/${pid}/nodes/${this.nid}/pcm?start=${this.fetched}&end=${Math.min(have, this.fetched + 10 * RATE)}`);
          const buf = await r.arrayBuffer();
          const f = new Float32Array(buf), frames = f.length / 2;
          if (frames > 0) {
            const ab = ctx.createBuffer(2, frames, RATE), L = ab.getChannelData(0), R = ab.getChannelData(1);
            for (let i = 0; i < frames; i++) { L[i] = f[2 * i]; R[i] = f[2 * i + 1]; }
            const s = ctx.createBufferSource(); s.buffer = ab; s.connect(this.gain);
            const at = Math.max(this.next, ctx.currentTime + 0.05); s.start(at); this.next = at + ab.duration; this.sources.push(s);
            this.fetched += frames;
            continue;
          }
        } catch (_) {}
      }
      if (n.status === "done" && this.fetched >= have) break;
      if (["failed", "stopped"].includes(n.status)) break;
      await new Promise((r) => setTimeout(r, 700));
    }
  }
  position() { const ctx = boo.ensureAudio(); return Math.max(0, ctx.currentTime - this.t0); }
  stop() { this.stopped = true; for (const s of this.sources) { try { s.stop(); } catch (_) {} } this.sources = []; }
}
function stopAll() { audioA.pause(); audioB.pause(); if (player.stream) { player.stream.stop(); player.stream = null; } }
function takeUrl(nid) { return `/api/projects/${pid}/nodes/${nid}/take.mp3`; }
function playNode(nid) {
  boo.ensureAudio(); stopAll(); closeCompare();
  const n = view.nodes[nid];
  player.node = nid;
  if (n.status === "done" && n.files && n.files.mp3) { player.mode = "file"; audioA.src = takeUrl(nid); audioA.play(); }
  else { player.mode = "stream"; player.stream = new Stream(nid); }
  $("#playBtn").disabled = false; $("#playBtn").textContent = "❚❚";
  $("#now").innerHTML = `<b>${esc(n.letter || "")} · ${esc(n.label)}</b> ${player.mode === "stream" ? "(streaming as it is made)" : ""}`;
  const dl = $("#download"); dl.hidden = !(n.files && n.files.mp3); dl.dataset.node = nid; dl.textContent = "⬇ Save video";
  renderTree(view);
}
$("#playBtn").onclick = () => {
  if (player.mode === "file") { const a = cmp.a ? (cmp.on === "a" ? audioA : audioB) : audioA; if (a.paused) { a.play(); $("#playBtn").textContent = "❚❚"; } else { a.pause(); $("#playBtn").textContent = "▶"; } }
  else if (player.stream) { player.stream.stop(); player.stream = null; $("#playBtn").textContent = "▶"; }
  else if (player.node) playNode(player.node);
};
$("#seek").addEventListener("input", () => {
  if (player.mode !== "file") return;
  const a = cmp.a && cmp.on === "b" ? audioB : audioA;
  if (a.duration) { const t = ($("#seek").value / 1000) * a.duration; audioA.currentTime = t; if (cmp.a) audioB.currentTime = Math.min(t, audioB.duration || t); }
});
setInterval(() => {
  let pos = 0, dur = 0;
  if (player.mode === "file") { const a = cmp.a && cmp.on === "b" ? audioB : audioA; pos = a.currentTime; dur = a.duration || 0; }
  else if (player.stream) { pos = player.stream.position(); const n = view && view.nodes[player.node]; dur = n ? ((n.progress || {}).audio_end || 0) / RATE : 0; }
  $("#time").textContent = `${fmt(pos)} / ${fmt(dur)}`;
  if (dur) $("#seek").value = Math.round((pos / dur) * 1000);
}, 300);

// A/B: two takes in sync, switch which one you hear without losing the place
function compare(nid) {
  const n = view.nodes[nid];
  if (!(n.files && n.files.mp3)) { toast("Compare needs a finished take."); return; }
  if (!cmp.a || cmp.b) { cmp.a = nid; cmp.b = null; toast(`A = take ${n.letter}. Now press A/B on another finished take.`); renderTree(view); return; }
  if (nid === cmp.a) return;
  cmp.b = nid; stopAll();
  audioA.src = takeUrl(cmp.a); audioB.src = takeUrl(cmp.b); audioB.muted = true; audioA.muted = false; cmp.on = "a";
  player.mode = "file"; player.node = cmp.a;
  Promise.all([audioA.play(), audioB.play()]).catch(() => {});
  $("#ab").classList.add("on"); paintAB(); $("#playBtn").disabled = false; $("#playBtn").textContent = "❚❚";
  renderTree(view);
}
function paintAB() {
  const a = view.nodes[cmp.a], b = view.nodes[cmp.b];
  $("#abA").classList.toggle("on", cmp.on === "a"); $("#abB").classList.toggle("on", cmp.on === "b");
  $("#now").innerHTML = `A/B: <b>A ${esc(a.letter)} · ${esc(a.label)}</b> vs <b>B ${esc(b.letter)} · ${esc(b.label)}</b> — hearing ${cmp.on.toUpperCase()}`;
}
function switchAB(which) {
  if (!cmp.b) return;
  cmp.on = which; audioA.muted = which !== "a"; audioB.muted = which !== "b";
  const from = which === "a" ? audioB : audioA, to = which === "a" ? audioA : audioB;
  if (Math.abs(to.currentTime - from.currentTime) > 0.15 && to.duration) to.currentTime = Math.min(from.currentTime, to.duration);
  paintAB();
}
function closeCompare() { if (!cmp.a) return; cmp.a = cmp.b = null; audioB.pause(); audioB.muted = false; audioA.muted = false; $("#ab").classList.remove("on"); }
$("#download").addEventListener("click", (e) => { e.preventDefault(); const nid = $("#download").dataset.node; if (nid) saveVideo(nid, "1:1", $("#download")); });
$("#abA").onclick = () => switchAB("a"); $("#abB").onclick = () => switchAB("b");
$("#abClose").onclick = () => { stopAll(); closeCompare(); renderTree(view); $("#now").textContent = "Nothing playing"; };
document.addEventListener("keydown", (e) => { if (cmp.b && !/input|textarea|select/i.test(e.target.tagName) && (e.key === "a" || e.key === "b")) switchAB(e.key); });

// auto-play: the first take of a round that starts streaming, if nothing is playing
let autoplayed = new Set();
function maybeAutoplay(v) {
  if (player.node && (player.stream || !audioA.paused)) return;
  for (const id of v.ahead || []) {
    const n = v.nodes[id];
    if (!autoplayed.has(id) && n.status === "running" && (n.progress || {}).audio_end > 0) { autoplayed.add(id); playNode(id); return; }
  }
}

// ---------------------------------------------------------------- panels
function fillSelect(sel, items, free = "free") { sel.innerHTML = `<option value="">${free}</option>` + items.map((x) => `<option>${esc(x)}</option>`).join(""); }
async function loadCatalog() {
  catalog = await api("/api/catalog");
  fillSelect($("#sGenre"), Object.keys(catalog.genres), "choose…");
  $("#sGenre").onchange = () => { $("#subList").innerHTML = (catalog.genres[$("#sGenre").value] || Object.values(catalog.genres).flat()).map((x) => `<option value="${esc(x)}">`).join(""); };
  $("#subList").innerHTML = Object.values(catalog.genres).flat().map((x) => `<option value="${esc(x)}">`).join("");
  $("#moodList").innerHTML = catalog.moods.map((x) => `<option value="${esc(x)}">`).join("");
  $("#grooveList").innerHTML = catalog.grooves.map((x) => `<option value="${esc(x)}">`).join("");
  fillSelect($("#sEnergy"), catalog.energy); fillSelect($("#sVocal"), catalog.vocals); fillSelect($("#sLang"), catalog.languages);
  fillSelect($("#sKey"), catalog.keys); fillSelect($("#sStruct"), Object.keys(catalog.structures));
  $("#ensembles").innerHTML = Object.keys(catalog.ensembles).map((k) => `<button type="button" data-ens="${esc(k)}">${esc(k)}</button>`).join("");
  $("#groups").innerHTML = Object.entries(catalog.instruments).map(([g, items]) => `<div class="group" data-group="${esc(g)}"><div class="gh"><b>${esc(g)}</b>
     <label style="margin:0"><input type="checkbox" data-gon> on</label><label style="margin:0"><input type="checkbox" data-gex> exclude</label></div>
     <div class="chips">${items.map((i) => `<button type="button" data-inst="${esc(i)}">${esc(i)}</button>`).join("")}</div></div>`).join("");
}
function styleFromPanel() {
  const v = (id) => $(id).value.trim();
  const s = { genre: v("#sGenre"), subgenre: v("#sSub"), mood: v("#sMood"), groove: v("#sGroove"), energy: v("#sEnergy"), vocal: v("#sVocal"),
    language: v("#sLang"), production: v("#sProd"), keyscale: v("#sKey") };
  if (v("#sBpm")) s.bpm = +v("#sBpm"); if (v("#sTs")) s.timesignature = +v("#sTs"); if (v("#sDur")) s.duration = +v("#sDur");
  if (!s.genre && s.subgenre) s.genre = s.subgenre;
  return s;
}
function styleToPanel(s) {
  s = s || {};
  if (s.genre && !catalog.genres[s.genre]) { $("#sGenre").insertAdjacentHTML("beforeend", `<option>${esc(s.genre)}</option>`); }
  $("#sGenre").value = s.genre || ""; $("#sSub").value = s.subgenre || ""; $("#sMood").value = s.mood || ""; $("#sGroove").value = s.groove || "";
  for (const [id, k] of [["#sEnergy", "energy"], ["#sVocal", "vocal"], ["#sLang", "language"], ["#sKey", "keyscale"]]) {
    const sel = $(id); if (s[k] && ![...sel.options].some((o) => o.value === s[k])) sel.insertAdjacentHTML("beforeend", `<option>${esc(s[k])}</option>`); sel.value = s[k] || "";
  }
  $("#sProd").value = s.production || ""; $("#sBpm").value = s.bpm || ""; $("#sTs").value = s.timesignature || ""; $("#sDur").value = s.duration || "";
}
let inst = { groups: [], picked: [], exclude: [] };
function paintInstruments() {
  for (const g of document.querySelectorAll("#groups .group")) {
    const name = g.dataset.group;
    g.querySelector("[data-gon]").checked = inst.groups.includes(name);
    g.querySelector("[data-gex]").checked = inst.exclude.includes(name);
    g.classList.toggle("excluded", inst.exclude.includes(name));
    for (const b of g.querySelectorAll("[data-inst]")) b.classList.toggle("on", inst.picked.includes(b.dataset.inst));
  }
  $("#onlyThese").checked = !!inst.only;
}
$("#groups").addEventListener("click", (e) => {
  const b = e.target.closest("[data-inst]"); if (!b) return;
  const i = b.dataset.inst, g = b.closest(".group").dataset.group;
  inst.picked = inst.picked.includes(i) ? inst.picked.filter((x) => x !== i) : [...inst.picked, i];
  if (inst.picked.includes(i) && !inst.groups.includes(g)) inst.groups.push(g);
  inst.exclude = inst.exclude.filter((x) => x !== g);
  paintInstruments();
});
$("#groups").addEventListener("change", (e) => {
  const g = e.target.closest(".group").dataset.group;
  if (e.target.matches("[data-gon]")) { inst.groups = e.target.checked ? [...new Set([...inst.groups, g])] : inst.groups.filter((x) => x !== g); if (e.target.checked) inst.exclude = inst.exclude.filter((x) => x !== g); else inst.picked = inst.picked.filter((x) => !catalog.instruments[g].includes(x)); }
  if (e.target.matches("[data-gex]")) { inst.exclude = e.target.checked ? [...new Set([...inst.exclude, g])] : inst.exclude.filter((x) => x !== g); if (e.target.checked) { inst.groups = inst.groups.filter((x) => x !== g); inst.picked = inst.picked.filter((x) => !catalog.instruments[g].includes(x)); } }
  paintInstruments();
});
$("#ensembles").addEventListener("click", (e) => { const b = e.target.closest("[data-ens]"); if (!b) return; const en = catalog.ensembles[b.dataset.ens]; inst = { groups: [...en.groups], picked: [...en.picked], exclude: [...(en.exclude || [])] }; paintInstruments(); });
$("#onlyThese").onchange = () => { inst.only = $("#onlyThese").checked; };

function ghostTake() { return view && view.nodes[view.ghost] && view.nodes[view.ghost].parent ? view.nodes[view.ghost] : null; }
function openPanel(name, preset) {
  if (!pid || !catalog) return;
  const b = view.brief || {}, g = ghostTake();
  if (name === "style") { styleToPanel(preset || (g ? g.spec.style : b.style)); $("#sFree").value = b.free || ""; $("#sStruct").value = b.structure || ""; $("#styleBranch").hidden = !g; $("#stylePanel").showModal(); }
  if (name === "instruments") { const src = g ? g.spec.instruments : b.instruments; inst = { groups: [...((src || {}).groups || [])], picked: [...((src || {}).picked || [])], exclude: [...((src || {}).exclude || [])], only: !!(src || {}).only }; paintInstruments(); $("#instBranch").hidden = !g; $("#instrumentsPanel").showModal(); }
  if (name === "lyrics") { $("#lyricsText").value = (g ? g.spec.lyrics : b.lyrics) || ""; countLyrics(); $("#lyricsBranch").hidden = !g; $("#lyricsSubmit").hidden = !!g && b.stage === "listening"; $("#lyricsPanel").showModal(); }
}
function countLyrics() { const t = $("#lyricsText").value; $("#lyricsCount").textContent = `${t.length} characters · ${(t.match(/^\[/gm) || []).length} sections`; }
$("#lyricsText").addEventListener("input", countLyrics);
$("#styleUse").onclick = async () => { const s = styleFromPanel(); $("#stylePanel").close(); await api(`/api/projects/${pid}/brief`, { free: $("#sFree").value, structure: $("#sStruct").value }).catch(() => {}); act("style:set", { style: s }); };
$("#styleBranch").onclick = () => { const s = styleFromPanel(); $("#stylePanel").close(); act("branch", { kind: "style", label: `Same song as ${s.subgenre || s.genre}`, ...s }); };
$("#instUse").onclick = () => { $("#instrumentsPanel").close(); act("instruments:set", { instruments: inst }); };
$("#instBranch").onclick = () => { $("#instrumentsPanel").close(); act("branch", { kind: "instruments", label: "Same song: " + (inst.picked.slice(0, 3).join(", ") || "new band"), ensemble: inst }); };
$("#lyricsSubmit").onclick = () => { const t = $("#lyricsText").value; $("#lyricsPanel").close(); act((view.brief || {}).lyrics_mode === "agent" ? "lyrics:approve" : "lyrics:submit", { lyrics: t }); };
$("#lyricsInstr").onclick = () => { $("#lyricsPanel").close(); if (ghostTake()) act("branch", { kind: "lyrics", label: "Instrumental version", instrumental: true }); else act("lyrics:instrumental"); };
$("#lyricsBranch").onclick = () => { const t = $("#lyricsText").value; $("#lyricsPanel").close(); act("branch", { kind: "lyrics", label: "Edited lyrics", lyrics: t, instrumental: false }); };

// the take panel: everything about one take, its score, and branches from it
function openTake(nid) {
  const n = view.nodes[nid]; selected = nid;
  if (!n.parent) { $("#takeTitle").textContent = "The brief"; $("#takeBody").innerHTML = `<div class="card"><pre>${esc(JSON.stringify(view.brief, null, 1))}</pre></div>`; $("#takeFoot").innerHTML = ""; $("#takePanel").showModal(); return; }
  const s = n.spec || {}, t = n.timings || {};
  $("#takeTitle").textContent = `Take ${n.letter} · ${n.label}`;
  $("#takeBody").innerHTML = `
    <div class="note">${esc(n.change)}${n.why ? " · " + esc(n.why) : ""}</div>
    <div class="card"><div class="k">Status</div>${esc(nodeMeta(n))}${t.first_audio_s ? ` · first audio after ${t.first_audio_s} s` : ""}${t.realtime ? ` · ${t.realtime}× real time` : ""}${t.waited_s ? ` · waited ${t.waited_s} s for the GPU` : ""}</div>
    ${n.status === "done" ? `<div class="card" id="waveCard"><div class="k">Waveform · tap to set a point, drag to pick a region</div>
      <canvas id="wave" height="90" style="width:100%;height:90px;touch-action:none;cursor:crosshair;display:block;margin-top:4px"></canvas>
      <div class="note" id="waveSel">Nothing chosen yet.</div>
      <div class="acts"><button data-wv="redo" disabled title="ACE Music keeps everything before the point and writes the rest again">Redo from the point</button>
        <button data-wv="regvideo" disabled>Save the region as video</button><button data-wv="regmp3" disabled>Region as MP3</button></div>
      <div class="k" id="loudLine" style="margin-top:6px">Loudness: measuring…</div>
      <div class="row3" style="margin-top:4px"><div><label>Finish for downloads</label><select id="masterSel"></select></div><div class="note" id="masterWhat" style="align-self:end"></div></div>
      <div class="acts"><button data-wv="reference" title="Its loudest 40 seconds go into ACE Music's Reference slot for the next takes (a hint)">Use as sound reference</button>
        <button data-wv="extend" title="The whole take, then ACE Music carrying on (through the community latent encoder)">Extend this take +60 s</button></div></div>` : ""}
    ${n.plan ? `<div class="card"><div class="k">ACE Music's plan</div>${esc(n.plan.bpm)} BPM · ${esc(n.plan.keyscale)} · ${esc(n.plan.timesignature)} beats a bar · ${esc(n.plan.duration)} s · ${esc(n.plan.language || "")}<div>${esc(n.plan.caption || "")}</div></div>` : ""}
    <div class="card"><div class="k">Style</div>${esc(JSON.stringify(s.style || {}))}<div class="k">Instruments</div>${esc(((s.instruments || {}).picked || []).join(", ") || "free")}${((s.instruments || {}).exclude || []).length ? " · no " + esc(s.instruments.exclude.join(", no ")) : ""}
      <div class="k">Seed</div>${esc(s.seed)}${s.retake ? `<div class="k">Kept the first ${s.retake.seconds} s of its parent, new ending</div>` : ""}${s.score ? `<div class="k">Followed a given score</div>` : ""}</div>
    <div class="card"><div class="k">Lyrics</div><pre>${esc(s.instrumental ? "[Instrumental]" : s.lyrics || "")}</pre></div>
    <div class="card"><div class="k">Score (ABC)${n.abc_final ? "" : " — this take was made without one"}</div><div id="scoreView"></div>
      <textarea id="abcEdit" rows="8" style="width:100%;margin-top:6px">${esc(n.abc_final || s.score || "")}</textarea>
      <div class="note">Edit the notes and branch: ACE Music follows the edited score (melody and chords) in this take's style.</div></div>
    <div class="card" id="coverCard"><div class="k">Cover art (Ming-Image-0.2-Design)</div><div id="coverList">${coversHtml(nid)}</div>
      <div class="acts"><button data-cv="propose">Propose covers</button>${(n.covers || []).some((c) => c.status === "proposed" || c.status === "failed") ? `<button data-cv="render" class="primary">Render proposed</button><label style="display:inline;margin:0"><input type="checkbox" id="cvBanner"> + 16:9 banner</label>` : ""}</div>
      <div class="note" id="cvNote">${esc(coverNote())}</div></div>
    ${n.status === "done" ? `<div class="card" id="mvCard"><div class="k">Music video · Powered by MiniMax H3 (clips rendered by the Imagination Studio)</div>${mvHtml(nid)}
      <div class="acts"><button data-mv="propose">Propose storyboards</button></div><div class="note">${esc(mvNote())}</div></div>` : ""}
    ${s.continue ? `<div class="card"><div class="k">Continuation</div>${esc(s.continue.name)} kept (${esc((n.timings || {}).kept_s || "?")} s), then ACE Music writes ${esc(s.continue.seconds)} s more · prepared in ${esc((n.timings || {}).prepare_s || "?")} s</div>` : ""}
    ${s.reference_name ? `<div class="card"><div class="k">Sound reference</div>${esc(s.reference_name)} (its loudest 40 s in ACE Music's Reference slot; a hint)</div>` : ""}
    ${(n.request ? `<div class="card"><div class="k">Sent to ACE Music</div><pre>${esc(JSON.stringify(n.request, null, 1))}</pre></div>` : "")}`;
  const foot = [];
  if (n.status === "done") foot.push(`<button data-tp="play">▶ Play</button>`);
  if (n.status === "done") {
    const v = n.exports && n.exports["video-square-0-0"];
    foot.push(`<button data-tp="video" data-aspect="1:1" class="primary" title="Cover art + the whole song as an MP4 for Photos and X">⬇ Save video (&lt;5 MB${v ? ", " + (v.bytes / 1e6).toFixed(1) + " MB" : ""})</button><button data-tp="video" data-aspect="9:16">9:16 for stories</button>${((n.timings || {}).audio_s || 0) > 75 ? `<a class="note" href="#" data-tp="video" data-aspect="1:1" data-clip="45" style="align-self:center" title="45 s from the middle of the song, faded in and out">short clip</a>` : ""}${n.cover ? "" : `<button data-cv2="propose" title="No cover yet: the video uses a Ghost title card">Propose covers</button>`}<a class="note" href="/api/projects/${pid}/nodes/${nid}/export.mp3" download style="align-self:center">audio only (MP3${n.exports && n.exports.mp3 ? ", " + (n.exports.mp3.bytes / 1e6).toFixed(1) + " MB" : ""})</a>`);
  }
  if (n.abc_final || s.score) foot.push(`<button data-tp="midi" type="button" title="The score as a MIDI file (made in the browser by abcjs)">Score as MIDI</button>`);
  if (n.abc_final) foot.push(`<a href="/api/projects/${pid}/nodes/${nid}/score.abc" download><button type="button">Score .abc</button></a>`);
  if (n.status === "done") foot.push(`<button data-tp="score" class="primary">Branch with this score</button><button data-tp="ending">New ending (keep the start)</button><button data-tp="seed">Another performance</button>`);
  if (["queued", "running"].includes(n.status)) foot.push(`<button data-tp="stop">Stop</button>`);
  $("#takeFoot").innerHTML = foot.join("");
  $("#takePanel").showModal();
  const draw = () => { if (window.ABCJS && (n.abc_final || s.score)) { try { window.ABCJS.renderAbc("scoreView", $("#abcEdit").value, { responsive: "resize", scale: 0.8, foregroundColor: "#1b1035" }); } catch (_) {} } };
  draw(); $("#abcEdit").addEventListener("input", draw);
  if (n.status === "done") setupWave(nid);
}
// waveform, point and region (ideas from SoundBot and Remiqora): redo from a point, save a region, loudness, finishing
let wave = null, masters = null;
async function setupWave(nid) {
  const c = $("#wave"); if (!c) return;
  if (!masters) masters = await api("/api/mastering");
  $("#masterSel").innerHTML = Object.entries(masters).map(([k, v]) => `<option value="${k}">${esc(v.label)}</option>`).join("");
  $("#masterSel").value = store.get("gms.master") || "natural";
  const showWhat = () => { $("#masterWhat").textContent = masters[$("#masterSel").value].what; store.set("gms.master", $("#masterSel").value); };
  $("#masterSel").onchange = showWhat; showWhat();
  api(`/api/projects/${pid}/nodes/${nid}/loudness`, undefined).then((l) => { if ($("#loudLine")) $("#loudLine").textContent =
    `Loudness: ${l.lufs ?? "?"} LUFS integrated · true peak ${l.true_peak_dbtp ?? "?"} dBTP · range ${l.lra_lu ?? "?"} LU (EBU R128)`; }).catch(() => {});
  const p = await api(`/api/projects/${pid}/nodes/${nid}/peaks`, undefined);
  wave = { nid, seconds: p.seconds, peaks: p.peaks, a: null, b: null };
  const paint = () => {
    const w = c.clientWidth, h = 90, dpr = devicePixelRatio || 1; c.width = w * dpr; c.height = h * dpr;
    const g = c.getContext("2d"); g.scale(dpr, dpr); g.fillStyle = "#0d0e19"; g.fillRect(0, 0, w, h);
    if (wave.a !== null && wave.b !== null) { g.fillStyle = "#5cf0ff22"; const x1 = wave.a / wave.seconds * w, x2 = wave.b / wave.seconds * w; g.fillRect(Math.min(x1, x2), 0, Math.abs(x2 - x1), h); }
    g.fillStyle = "#9b7bff"; const n = wave.peaks.length;
    wave.peaks.forEach(([lo, hi], i) => { const x = i / n * w; g.fillRect(x, h / 2 - hi * h / 2, Math.max(1, w / n), Math.max(1, (hi - lo) * h / 2)); });
    if (wave.a !== null) { g.fillStyle = "#ffd27a"; g.fillRect(wave.a / wave.seconds * w - 1, 0, 2, h); }
    if (wave.b !== null) { g.fillStyle = "#ffd27a"; g.fillRect(wave.b / wave.seconds * w - 1, 0, 2, h); }
  };
  const at = (e) => Math.max(0, Math.min(wave.seconds, (e.clientX - c.getBoundingClientRect().left) / c.clientWidth * wave.seconds));
  let down = null;
  c.onpointerdown = (e) => { down = at(e); wave.a = down; wave.b = null; c.setPointerCapture(e.pointerId); paint(); };
  c.onpointermove = (e) => { if (down === null) return; const t = at(e); if (Math.abs(t - down) > wave.seconds / 100) { wave.b = t; paint(); } };
  c.onpointerup = () => { down = null; if (wave.b !== null && wave.b < wave.a) [wave.a, wave.b] = [wave.b, wave.a]; paint(); waveSel(); };
  paint(); new ResizeObserver(paint).observe(c);
}
function waveSel() {
  const region = wave.b !== null;
  $("#waveSel").textContent = region ? `Region ${fmt(wave.a)}–${fmt(wave.b)} (${(wave.b - wave.a).toFixed(1)} s)` : `Point at ${fmt(wave.a)}`;
  document.querySelector('[data-wv="redo"]').disabled = wave.a === null;
  document.querySelector('[data-wv="redo"]').textContent = `Redo from ${fmt(wave.a)} (keep the start)`;
  document.querySelector('[data-wv="regvideo"]').disabled = !region; document.querySelector('[data-wv="regmp3"]').disabled = !region;
}
document.addEventListener("click", async (e) => {
  const b = e.target.closest("[data-wv]"); if (!b || !$("#takePanel").open) return;
  const n = view.nodes[selected], k = b.dataset.wv, master = ($("#masterSel") || {}).value || "natural";
  if (k === "regvideo") { saveVideo(selected, "1:1", b, wave.a, wave.b - wave.a, 0, master); return; }
  if (k === "regmp3") { location.href = `/api/projects/${pid}/nodes/${selected}/export.mp3?master=${master}&start=${wave.a.toFixed(2)}&length=${(wave.b - wave.a).toFixed(2)}`; return; }
  $("#takePanel").close();
  if (k === "redo") {
    if (selected !== view.ghost) await api(`/api/projects/${pid}/act`, { action: n.taken ? "back" : "pick", payload: { node: selected } }).catch(() => {});
    act("branch", { kind: "ending", seconds: Math.floor(wave.a), label: `Redo from ${fmt(wave.a)}` });
  }
  if (k === "reference") api(`/api/projects/${pid}/reference`, { node: selected }).catch((x) => toast(x.message));
  if (k === "extend") api(`/api/projects/${pid}/continue`, { node: selected, seconds: 60 }).catch((x) => toast(x.message));
});
// "Save as video": an MP4 under 5 MB; on a phone the share sheet offers "Save Video" (Photos), else a download
async function saveVideo(nid, aspect, button, start = 0, length = 0, clip = 0, master = null) {
  master = master || store.get("gms.master") || "natural";
  const n = view.nodes[nid], label = button.textContent;
  button.disabled = true; button.textContent = "making the video…";
  try {
    const url = `/api/projects/${pid}/nodes/${nid}/video.mp4?aspect=${encodeURIComponent(aspect)}&start=${start}&length=${length}${clip ? "&clip=" + clip : ""}&master=${encodeURIComponent(master)}`;
    const r = await fetch(url);
    if (r.status === 409) {
      const d = await r.json();
      if (confirm(d.error + "\n\nMake a 60-second clip from the middle of the song instead?")) {
        const mid = Math.max(0, ((n.timings || {}).audio_s || 120) / 3);
        button.disabled = false; button.textContent = label; return saveVideo(nid, aspect, button, Math.round(mid), 60);
      }
      throw new Error(d.error);
    }
    if (!r.ok) throw new Error((await r.json()).error);
    const blob = await r.blob();
    const cd = r.headers.get("Content-Disposition") || "";
    const name = (cd.match(/filename\*=utf-8''([^;]+)/i) || cd.match(/filename="?([^";]+)/) || [])[1] || "ghost-music.mp4";
    const file = new File([blob], decodeURIComponent(name), { type: "video/mp4" });
    button.textContent = `${label} · ${(blob.size / 1e6).toFixed(1)} MB`;
    if (navigator.canShare && navigator.canShare({ files: [file] })) {
      try { await navigator.share({ files: [file], title: n.label }); return; } catch (_) {}
    }
    const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = file.name; document.body.append(a); a.click(); a.remove();
  } catch (e) { toast(e.message); button.textContent = label; }
  finally { button.disabled = false; }
}
let health = null;
async function refreshHealth() { try { health = await api("/api/health"); } catch (_) {} }
setInterval(refreshHealth, 15000); refreshHealth();
function coverNote() {
  const c = health && health.covers; if (!c) return "";
  if (!c.ok) return c.why + " — concepts can be proposed now, rendering comes once it is.";
  if (c.busy) return "Covers: " + (c.stage || "working…");
  return "Rendering pauses ACE Music for the batch (Ming needs about 50 GB) and starts it again after.";
}
function coversHtml(nid) {
  const n = view.nodes[nid];
  return (n.covers || []).map((c) => `<div class="card" style="display:flex;gap:10px;align-items:flex-start">
    ${c.status === "done" ? `<img src="/api/projects/${pid}/nodes/${nid}/${c.file}?v=${c.seconds || 0}" alt="${esc(c.name)}" data-full="/api/projects/${pid}/nodes/${nid}/${c.file}?v=${c.seconds || 0}" title="Tap to view full size" style="width:160px;height:160px;border-radius:8px;object-fit:cover;cursor:zoom-in;flex:none">` : `<div style="width:160px;height:160px;border-radius:8px;background:#1a1930;display:grid;place-items:center;text-align:center;flex:none" class="note${c.status === "drawing" ? " drawing" : ""}">${c.status === "drawing" ? "Ming is drawing…" : esc(c.status)}</div>`}
    <div style="flex:1"><h4>${esc(c.name)}${n.cover === c.id ? " ✓" : ""}</h4><div class="k">“${esc(c.title_text)}” · ${esc(c.palette)}</div><div>${esc(c.visual)}</div>
    ${c.seconds ? `<div class="k">rendered in ${c.seconds} s</div>` : ""}${c.error ? `<div class="warn">${esc(c.error)}</div>` : ""}
    ${c.status === "done" && n.cover !== c.id ? `<button data-cv="choose" data-id="${c.id}">Use this cover</button>` : ""}${c.banner ? ` <a href="/api/projects/${pid}/nodes/${nid}/${c.banner}" target="_blank">banner</a>` : ""}</div></div>`).join("");
}
// while the take panel is open, covers appear one by one as Ming finishes them (without redrawing the rest of the panel)
let coverSig = "";
async function liveCovers() {
  if (!$("#takePanel").open || !$("#coverList") || !view.nodes[selected]) return;
  const sig = JSON.stringify((view.nodes[selected].covers || []).map((c) => [c.id, c.status, c.seconds]));
  if (sig !== coverSig) { coverSig = sig; $("#coverList").innerHTML = coversHtml(selected); }
  await refreshHealth(); if ($("#cvNote")) $("#cvNote").textContent = coverNote();
}
setInterval(() => { if (health && health.covers && health.covers.busy) liveCovers(); }, 5000);
document.addEventListener("click", (e) => {
  const img = e.target.closest("img[data-full]"); if (!img) return;
  let d = $("#imgView");
  if (!d) { d = document.createElement("dialog"); d.id = "imgView"; d.style.cssText = "padding:0;border:0;background:transparent;max-width:96vw;max-height:96vh";
    d.innerHTML = `<img style="display:block;max-width:96vw;max-height:90vh;border-radius:10px"><div style="text-align:center;margin-top:6px"><a class="note" target="_blank">open full size</a> · <a class="note" href="#" data-close>close</a></div>`;
    d.addEventListener("click", (ev) => { if (ev.target === d || ev.target.closest("[data-close]")) { ev.preventDefault(); d.close(); } }); document.body.append(d); }
  d.querySelector("img").src = img.dataset.full; d.querySelector("a[target]").href = img.dataset.full; d.showModal();
});
function mvNote() { const m = health && health.music_video; if (m && m.ok === false && m.why) return m.why + " — storyboards can still be proposed."; return m && m.busy ? "Music video: " + (m.stage || "working…") : "Each storyboard's shots become H3 clips (about 3 min per clip on this machine), cut to the song, under 5 MB."; }
function mvHtml(nid) {
  const n = view.nodes[nid];
  return (n.videos || []).map((v) => `<div class="card"><h4>${esc(v.name)} <span class="chip">${esc(v.status)}${v.progress ? ` ${v.progress.at}/${v.progress.of}` : ""}</span></h4><div>${esc(v.concept)}</div>
    <details><summary class="note">${v.shots.length} shots of ${v.each_s} s</summary><ol>${v.shots.map((s) => `<li><span class="k">${esc(s.section)}</span> ${esc(s.prompt)} ${s.status === "done" ? "✓" : ""}</li>`).join("")}</ol></details>
    ${v.status === "done" ? `<video controls playsinline preload="none" src="/api/projects/${pid}/nodes/${nid}/${v.file}" style="width:100%;border-radius:8px"></video><div class="k">${(v.export.bytes / 1e6).toFixed(1)} MB · ${v.export.size} · made in ${Math.round(v.total_s / 60)} min</div><button data-mvsave="${v.id}" class="primary">⬇ Save music video</button>${v.export.hq_bytes ? ` <a href="/api/projects/${pid}/nodes/${nid}/video/${v.id}/music-video.mp4?hq=1" download>high quality (${(v.export.hq_bytes / 1e6).toFixed(0)} MB)</a>` : ""}` : ""}
    ${["proposed", "failed"].includes(v.status) ? `<button data-mv="render" data-id="${v.id}">Render this one</button>` : ""}${v.error ? `<div class="warn">${esc(v.error)}</div>` : ""}</div>`).join("");
}
$("#takeBody").addEventListener("click", async (e) => {
  const mvs = e.target.closest("[data-mvsave]");
  if (mvs) { const r = await fetch(`/api/projects/${pid}/nodes/${selected}/video/${mvs.dataset.mvsave}/music-video.mp4`); const blob = await r.blob();
    const file = new File([blob], "music-video.mp4", { type: "video/mp4" });
    if (navigator.canShare && navigator.canShare({ files: [file] })) { try { await navigator.share({ files: [file] }); return; } catch (_) {} }
    const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = file.name; document.body.append(a); a.click(); a.remove(); return; }
  const mb = e.target.closest("[data-mv]");
  if (mb) { mb.disabled = true; try { await api(`/api/projects/${pid}/nodes/${selected}/videos`, { do: mb.dataset.mv, id: mb.dataset.id }); await refreshHealth(); } catch (x) { toast(x.message); } openTake(selected); return; }
  const b = e.target.closest("[data-cv]"); if (!b) return;
  const body = { do: b.dataset.cv };
  if (b.dataset.cv === "render") body.banner = $("#cvBanner") && $("#cvBanner").checked;
  if (b.dataset.cv === "choose") body.id = b.dataset.id;
  b.disabled = true; $("#cvNote").textContent = b.dataset.cv === "propose" ? "Boo is sketching concepts…" : "working…";
  try { await api(`/api/projects/${pid}/nodes/${selected}/covers`, body); await refreshHealth(); } catch (x) { $("#cvNote").textContent = x.message; }
  setTimeout(() => { if ($("#takePanel").open) { $("#coverCard").innerHTML = $("#coverCard").innerHTML; openTake(selected); } }, 600);
});
$("#takeFoot").addEventListener("click", async (e) => {
  const cv = e.target.closest("[data-cv2]");
  if (cv) { cv.disabled = true; try { await api(`/api/projects/${pid}/nodes/${selected}/covers`, { do: "propose" }); openTake(selected); } catch (x) { toast(x.message); } return; }
  const b = e.target.closest("[data-tp]"); if (!b) return;
  const n = view.nodes[selected], k = b.dataset.tp;
  if (k === "play") { playNode(selected); return; }
  if (k === "video") { e.preventDefault(); saveVideo(selected, b.dataset.aspect, b, 0, 0, +(b.dataset.clip || 0)); return; }
  if (k === "midi") {
    try { const abc = $("#abcEdit").value; const data = window.ABCJS.synth.getMidiFile(abc, { midiOutputType: "encoded" });
      const a = document.createElement("a"); a.href = Array.isArray(data) ? data[0] : data; a.download = `ghost-music-${selected}.mid`; document.body.append(a); a.click(); a.remove(); }
    catch (x) { toast("Could not turn the score into MIDI: " + x.message); }
    return;
  }
  $("#takePanel").close();
  if (selected !== view.ghost && k !== "stop") { await api(`/api/projects/${pid}/act`, { action: n.taken ? "back" : "pick", payload: { node: selected } }).catch((x) => toast(x.message)); }
  if (k === "score") act("branch", { kind: "score", label: "Edited score", score: $("#abcEdit").value });
  if (k === "ending") act("branch", { kind: "ending" });
  if (k === "seed") act("branch", { kind: "seed" });
  if (k === "stop") api(`/api/projects/${pid}/stop`, { node: selected }).catch((x) => toast(x.message));
});

// ---------------------------------------------------------------- compare up to four takes (an idea from Remiqora)
const cmpN = { ids: [], audios: [], on: 0, star: null, timer: null };
window.__gmsCompare = cmpN;  // read by the end-to-end test
function cmpCandidates() {
  const done = (id) => view.nodes[id] && view.nodes[id].status === "done" && view.nodes[id].files && view.nodes[id].files.mp3
    && (store.get("gms.hidden") === "1" || !view.nodes[id].hidden);  // hidden takes stay out unless Show is on
  let ids = (view.ahead || []).filter(done);
  const g = view.nodes[view.ghost];
  if (ids.length < 2 && g && g.parent) ids = view.nodes[g.parent].children.filter(done);
  return ids.slice(-4);
}
function cmpPaint() {
  $("#cmpTiles").innerHTML = cmpN.ids.map((id, i) => { const n = view.nodes[id];
    return `<div class="cmp-tile ${i === cmpN.on ? "on" : ""}" data-ci="${i}"><button class="star ${cmpN.star === id || n.favourite ? "on" : ""}" data-cs="${id}" title="Best take">★</button>
      <div class="num">${i + 1}</div><div><b>${esc(n.letter)}</b> · ${esc(n.label)}</div><div class="note">${esc(n.change)}${n.plan ? ` · ${esc(n.plan.bpm)} BPM ${esc(n.plan.keyscale)}` : ""}</div></div>`; }).join("");
}
function cmpSwitch(i) {
  if (i < 0 || i >= cmpN.audios.length) return;
  const from = cmpN.audios[cmpN.on], to = cmpN.audios[i];
  if (to.duration) to.currentTime = Math.min(from.currentTime, to.duration - 0.05);
  cmpN.audios.forEach((a, k) => { a.muted = k !== i; });
  cmpN.on = i; cmpPaint();
}
function cmpStop() { cmpN.audios.forEach((a) => a.pause()); clearInterval(cmpN.timer); $("#cmpPlay").textContent = "▶ Play"; }
$("#cmpBtn").onclick = () => {
  if (!view) return;
  const ids = cmpCandidates();
  if (ids.length < 2) { toast("Compare needs at least two finished takes in the same round."); return; }
  stopAll(); cmpN.ids = ids; cmpN.on = 0; cmpN.star = null;
  cmpN.audios = ids.map((id) => { const a = new Audio(takeUrl(id)); a.preload = "auto"; return a; });
  cmpN.audios.forEach((a, k) => { a.muted = k !== 0; });
  $("#cmpNote").textContent = ""; cmpPaint(); $("#cmpPanel").showModal();
};
$("#cmpPlay").onclick = () => {
  if (cmpN.audios[0] && !cmpN.audios[0].paused) { cmpStop(); return; }
  const t = cmpN.audios[cmpN.on].currentTime; cmpN.audios.forEach((a) => { a.currentTime = Math.min(t, a.duration || t); a.play().catch(() => {}); });
  $("#cmpPlay").textContent = "❚❚ Pause";
  cmpN.timer = setInterval(() => { const a = cmpN.audios[cmpN.on]; if (a && a.duration) { $("#cmpSeek").value = Math.round(a.currentTime / a.duration * 1000); $("#cmpTime").textContent = `${fmt(a.currentTime)} / ${fmt(a.duration)}`;
    for (const b of cmpN.audios) if (b !== a && Math.abs(b.currentTime - a.currentTime) > 0.25 && b.duration > a.currentTime) b.currentTime = a.currentTime; } }, 400);
};
$("#cmpSeek").oninput = () => { const a = cmpN.audios[cmpN.on]; if (a.duration) { const t = $("#cmpSeek").value / 1000 * a.duration; cmpN.audios.forEach((b) => { b.currentTime = Math.min(t, b.duration || t); }); } };
$("#cmpTiles").addEventListener("click", (e) => {
  const st = e.target.closest("[data-cs]"); if (st) { cmpN.star = st.dataset.cs; api(`/api/projects/${pid}/mark`, { node: st.dataset.cs, favourite: true }).catch(() => {}); cmpPaint(); return; }
  const t = e.target.closest("[data-ci]"); if (t) cmpSwitch(+t.dataset.ci);
});
document.addEventListener("keydown", (e) => {
  if (!$("#cmpPanel").open || /input|textarea|select/i.test(e.target.tagName)) return;
  if (["1", "2", "3", "4"].includes(e.key)) { e.preventDefault(); cmpSwitch(+e.key - 1); }
  if (e.key === " ") { e.preventDefault(); $("#cmpPlay").click(); }
});
$("#cmpPanel").addEventListener("close", cmpStop);
$("#cmpKeep").onclick = async () => {
  if (!cmpN.star) { $("#cmpNote").textContent = "Star the best take first."; return; }
  let hidden = 0;
  for (const id of cmpN.ids) if (id !== cmpN.star && !view.active.includes(id)) { try { await api(`/api/projects/${pid}/mark`, { node: id, hidden: true }); hidden++; } catch (_) {} }
  $("#cmpNote").textContent = `Kept ${view.nodes[cmpN.star].letter}; ${hidden} hidden (Show brings them back).`;
};

// ---------------------------------------------------------------- name the song (an idea from Remiqora: the hook, or the Ghost's ideas)
$("#titleBtn").onclick = async () => {
  if (!pid) { toast("Start a song first."); return; }
  thinking(true, "thinking of names…");
  let d; try { d = await api(`/api/projects/${pid}/title`, { suggest: true }); } catch (e) { thinking(false); toast(e.message); return; } thinking(false);
  const choice = window.prompt(`Name the song${d.hook ? ` (its hook: “${d.hook}”)` : ""}. Ideas:\n` + d.ideas.map((t, i) => `${i + 1}. ${t}`).join("\n") + "\n\nType a number or your own title:", d.ideas[0] || "");
  if (!choice) return;
  const title = /^\d$/.test(choice.trim()) ? d.ideas[+choice.trim() - 1] : choice;
  if (title) { await api(`/api/projects/${pid}/title`, { title }); toast(`Named “${title}”.`); }
};

// ---------------------------------------------------------------- uploads (button and drag-drop)
async function upload(file) {
  if (!pid) { toast("Start a song first, then bring your files."); return; }
  if (file.size > 80 * 1024 * 1024) { toast("That file is over 80 MB."); return; }
  thinking(true, `reading ${file.name}…`);
  try {
    const r = await fetch("/api/uploads", { method: "POST", headers: { "X-Filename": encodeURIComponent(file.name), "X-Project": pid }, body: file });
    const data = await r.json(); if (!r.ok) throw new Error(data.error);
  } catch (e) { toast(e.message); } finally { thinking(false); }
}
$("#uploadBtn").onclick = () => $("#file").click();
$("#file").onchange = () => { for (const f of $("#file").files) upload(f); $("#file").value = ""; };
let dragDepth = 0;
addEventListener("dragenter", (e) => { e.preventDefault(); dragDepth++; $("#drop").classList.add("on"); });
addEventListener("dragleave", () => { if (--dragDepth <= 0) $("#drop").classList.remove("on"); });
addEventListener("dragover", (e) => e.preventDefault());
addEventListener("drop", (e) => { e.preventDefault(); dragDepth = 0; $("#drop").classList.remove("on"); for (const f of e.dataTransfer.files) upload(f); });

// ---------------------------------------------------------------- tabs: Songs, Images (Ming), Magenta, Live
let tab = "songs";
function showTab(name) {
  tab = name;
  for (const b of document.querySelectorAll("#tabs [data-tab]")) b.classList.toggle("on", b.dataset.tab === name);
  for (const [t, id] of [["songs", "#viewSongs"], ["images", "#viewImages"], ["magenta", "#viewMagenta"], ["live", "#viewLive"]]) $(id).hidden = t !== name;
  $("#songTitle").style.visibility = name === "songs" ? "visible" : "hidden";
  try { history.replaceState(null, "", name === "songs" ? (pid ? "/?song=" + pid : "/") : "/?tab=" + name + (pid ? "&song=" + pid : "")); } catch (_) {}
  if (name === "images") loadImages();
  if (name === "magenta") loadMagenta();
  if (name === "live") liveRefresh();
}
document.querySelector("#tabs").addEventListener("click", (e) => { const b = e.target.closest("[data-tab]"); if (b) showTab(b.dataset.tab); });

// ---------------------------------------------------------------- Images tab (Ming-Image)
let imgTimer = null, galleryItems = [];
async function loadImages() {
  let d; try { d = await api("/api/images"); } catch (e) { $("#imgState").textContent = e.message; return; }
  if (!$("#imgAspect").options.length) $("#imgAspect").innerHTML = d.aspects.map((a) => `<option>${esc(a)}</option>`).join("");
  galleryItems = d.items;
  const st = d.state;
  $("#imgState").textContent = !st.ok ? st.why : st.busy ? "Ming-Image: " + (st.stage || "working…") :
    "A batch pauses ACE Music while Ming draws (it needs about 50 GB), loads in about 8 min, then about 25 s per picture.";
  $("#gallery").innerHTML = galleryItems.length ? galleryItems.map((it, i) => `<div class="tile" data-i="${i}">
      ${it.url ? `<img loading="lazy" src="${esc(it.url)}" alt="">` : `<div class="wait">${it.status === "drawing" ? "Ming is drawing…" : esc(it.status)}${it.error ? "<br>" + esc(it.error) : ""}</div>`}
      <span class="badge">${it.kind === "cover" ? "cover" + (it.chosen ? " ✓" : "") : "image"}</span>
      <div class="cap">${esc(it.kind === "cover" ? `${it.song} · take ${it.take}` : it.prompt)}</div></div>`).join("") : `<p class="note">Nothing drawn yet.</p>`;
  clearTimeout(imgTimer);
  if (tab === "images" && (st.busy || galleryItems.some((x) => ["queued", "drawing"].includes(x.status)))) imgTimer = setTimeout(loadImages, 5000);
}
$("#imgForm").onsubmit = async (e) => {
  e.preventDefault();
  try { await api("/api/images", { prompt: $("#imgPrompt").value, aspect: $("#imgAspect").value, n: +$("#imgN").value }); loadImages(); }
  catch (x) { $("#imgState").textContent = x.message; }
};
$("#gallery").addEventListener("click", async (e) => {
  const t = e.target.closest(".tile"); if (!t) return;
  const it = galleryItems[+t.dataset.i]; if (!it.url) return;
  const { projects } = await api("/api/projects");
  $("#imgPanelBody").innerHTML = `<img src="${esc(it.url)}" alt="" style="max-width:100%;border-radius:8px;display:block;margin:0 auto">
    <div class="card"><div class="k">${it.kind === "cover" ? `Cover of “${esc(it.song)}”, take ${esc(it.take)}` : "Made in the Images tab"} · ${esc(it.size)}${it.seconds ? ` · drawn in ${it.seconds} s` : ""}</div><pre>${esc(it.prompt)}</pre></div>
    <div class="card"><label>Use as the cover of a take</label><div class="row3"><select id="useSong">${projects.map((p) => `<option value="${p.id}">${esc(p.title)}</option>`).join("")}</select><select id="useTake"></select><button id="useBtn" type="button">Use as cover</button></div><div class="note" id="useState"></div></div>`;
  $("#imgPanelFoot").innerHTML = `<a href="${esc(it.url)}${it.kind === "image" ? "?download=1" : ""}" download><button type="button" class="primary">Download</button></a><a href="${esc(it.url)}" target="_blank"><button type="button">Open full size</button></a>`;
  const fillTakes = async () => { const v = await api("/api/projects/" + $("#useSong").value);
    $("#useTake").innerHTML = Object.values(v.nodes).filter((n) => n.parent && n.status === "done").map((n) => `<option value="${n.id}">${esc(n.letter)} · ${esc(n.label)}</option>`).join(""); };
  $("#useSong").onchange = fillTakes; if (projects.length) await fillTakes();
  $("#useBtn").onclick = async () => {
    const src = it.kind === "image" ? { image: it.id } : { pid: it.pid, nid: it.nid, cover: it.id };
    try { await api("/api/images/use", { ...src, to_pid: $("#useSong").value, to_nid: $("#useTake").value }); $("#useState").textContent = "Done: it is that take's cover now (and in its video)."; }
    catch (x) { $("#useState").textContent = x.message; }
  };
  $("#imgPanel").showModal();
});

// ---------------------------------------------------------------- Magenta tab (jams without a song)
let jamTimer = null;
async function loadMagenta() {
  let d; try { d = await api("/api/magenta"); } catch (e) { $("#jamState").textContent = e.message; return; }
  const g = d.jam.gate, m = d.jam.measured;
  $("#jamState").textContent = !d.jam.ok ? d.jam.why : g.busy ? `Magenta is busy: ${g.owner}${g.stage ? " (" + g.stage + ")" : ""}` :
    `About ${Math.round(1 / m.rtf.mrt2_small * 10) / 10}× faster than real time once loaded (load ~15 s); one Magenta job at a time; it needs ~${Math.round(g.need_gib)} GB, so ACE may pause meanwhile.`;
  const { projects } = await api("/api/projects");
  const songs = projects.map((p) => `<option value="${p.id}">${esc(p.title)}</option>`).join("");
  $("#jamList").innerHTML = d.items.length ? d.items.map((it) => `<div class="card jam"><div style="flex:1;min-width:200px"><h4>${esc(it.label)}</h4>
      <div class="k">${esc(it.kind)} · ${it.seconds} s${it.drums && it.drums !== "free" ? " · drums " + esc(it.drums) : ""}${it.generate_s ? ` · made in ${it.generate_s} s` : ""} · ${esc(it.status)}</div>${it.error ? `<div class="warn">${esc(it.error)}</div>` : ""}</div>
      ${it.status === "done" ? `<audio controls preload="none" src="/api/magenta/${it.id}/take.mp3"></audio><a href="/api/magenta/${it.id}/take.mp3?download=1" download><button type="button">Download</button></a>
      ${projects.length ? `<select data-song="${it.id}">${songs}</select><button data-send="${it.id}" type="button">Send to song</button>` : ""}` : ""}</div>`).join("") : `<p class="note">No jams yet.</p>`;
  clearTimeout(jamTimer);
  if (tab === "magenta" && (g.busy || d.items.some((x) => ["queued", "running"].includes(x.status)))) jamTimer = setTimeout(loadMagenta, 4000);
}
$("#jamForm").onsubmit = async (e) => {
  e.preventDefault();
  try { await api("/api/magenta/jam", { prompt: $("#jamPrompt").value, seconds: +$("#jamSecs").value, drums: $("#jamDrums").value }); loadMagenta(); }
  catch (x) { $("#jamState").textContent = x.message; }
};
$("#jamList").addEventListener("click", async (e) => {
  const b = e.target.closest("[data-send]"); if (!b) return;
  const to = document.querySelector(`[data-song="${b.dataset.send}"]`).value;
  try { await api(`/api/magenta/${b.dataset.send}/send`, { pid: to }); b.textContent = "Sent ✓"; } catch (x) { toast(x.message); }
});

// ---------------------------------------------------------------- Live tab (Magenta RealTime 2, streamed; MIDI keyboard)
const live = { on: false, reader: null, next: 0, ctx: null, held: new Set(), gain: null, rec: false, low: 48 };
const KEYS = "awsedftgyhujk";  // computer keys: a = C, w = C#, ... k = the C above
function liveCtl(msg) { return api("/api/live/control", msg).catch(() => {}); }
function noteOn(n) { if (live.held.has(n)) return; live.held.add(n); paintKey(n, true); liveCtl({ type: "notes", on: [n] }); }
function noteOff(n) { if (!live.held.has(n)) return; live.held.delete(n); paintKey(n, false); liveCtl({ type: "notes", off: [n] }); }
function paintKey(n, on) { const k = document.querySelector(`#piano [data-n="${n}"]`); if (k) k.style.background = on ? "var(--cyan)" : (k.dataset.black ? "#222" : "#ddd"); }
const NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"];
function buildPiano() {
  let html = "";
  for (let n = live.low; n <= live.low + 24; n++) { const black = [1, 3, 6, 8, 10].includes(n % 12);
    html += `<div data-n="${n}" ${black ? 'data-black="1"' : ""} style="height:${black ? "62%" : "100%"};background:${black ? "#222" : "#ddd"};align-self:flex-start"></div>`; }
  $("#piano").innerHTML = html;
  $("#octLabel").textContent = `${NAMES[live.low % 12]}${Math.floor(live.low / 12) - 1}–${NAMES[live.low % 12]}${Math.floor(live.low / 12) + 1}`;
}
buildPiano();
$("#octDown").onclick = () => { if (live.low > 24) { for (const n of [...live.held]) noteOff(n); live.low -= 12; buildPiano(); } };
$("#octUp").onclick = () => { if (live.low < 84) { for (const n of [...live.held]) noteOff(n); live.low += 12; buildPiano(); } };
const ptrNote = new Map();  // several fingers at once on a touch screen
$("#piano").addEventListener("pointerdown", (e) => { const k = e.target.closest("[data-n]"); if (!k) return; e.preventDefault(); ptrNote.set(e.pointerId, +k.dataset.n); noteOn(+k.dataset.n); });
for (const ev of ["pointerup", "pointercancel", "pointerleave"]) $("#piano").addEventListener(ev, (e) => { const n = ptrNote.get(e.pointerId); if (n !== undefined) { ptrNote.delete(e.pointerId); noteOff(n); } });
addEventListener("keydown", (e) => { if (tab !== "live" || !live.on || e.repeat || /input|textarea|select/i.test(e.target.tagName)) return; const i = KEYS.indexOf(e.key); if (i >= 0) noteOn(live.low + 12 + i); });
addEventListener("keyup", (e) => { if (tab !== "live") return; const i = KEYS.indexOf(e.key); if (i >= 0) noteOff(live.low + 12 + i); });
const IOS = /iPad|iPhone|iPod/.test(navigator.userAgent) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
function midiExplain() {
  if (navigator.requestMIDIAccess) return "";
  return IOS ? "This iPad browser has no Web MIDI: Safari doesn't support it, and every browser on iPad uses Safari's engine, so a USB or Bluetooth MIDI keyboard can't reach this page in Safari or Chrome. Two ways that may work: open this page in a browser app that adds Web MIDI on iPad (\"MIDIWeb Browser\", iPadOS 17.6+, or the older \"Web MIDI Browser\"; not tested here), or use Chrome/Edge on a Mac or PC. Meanwhile play the on-screen keys (several fingers at once work) and use ◀ ▶ for octaves."
    : "This browser has no Web MIDI (Safari and Firefox don't have it); Chrome or Edge on a computer do. Play the on-screen keys or your computer keys A–K / W–U.";
}
async function liveMidi() {
  const why = midiExplain();
  $("#midiBox").textContent = why;
  if (why) { $("#midiState").textContent = "no Web MIDI here"; return; }
  try {
    const m = await navigator.requestMIDIAccess();
    const attach = () => { const ins = [...m.inputs.values()];
      $("#midiState").textContent = ins.length ? "MIDI: " + ins.map((i) => i.name).join(", ") : "no MIDI keyboard found (plug one in; it is picked up)";
      for (const i of ins) i.onmidimessage = (ev) => { const [st, n, v] = ev.data; const c = st & 0xf0; if (c === 0x90 && v > 0) noteOn(n); else if (c === 0x80 || (c === 0x90 && v === 0)) noteOff(n); }; };
    m.onstatechange = attach; attach();
  } catch (_) { $("#midiState").textContent = "MIDI access was not allowed"; }
}
async function liveRefresh() {
  liveMidi();
  $("#liveSaveTo").textContent = pid ? `saves into “${(view && view.title) || "this song"}” as a take` : "saves into the Magenta tab";
  try { const s = await api("/api/live"); if (!live.on) $("#liveState").textContent = s.running ? (s.ready ? "running (press Start to listen)" : "starting…") : (s.error || "off"); } catch (_) {}
}
async function liveStart() {
  $("#liveState").textContent = "making room and starting the engine (about 30 s)…";
  try { await api("/api/live/start", {}); } catch (e) { $("#liveState").textContent = e.message; return; }
  for (let i = 0; i < 150; i++) { const s = await api("/api/live"); if (s.ready) break; if (s.error) { $("#liveState").textContent = s.error; return; } await new Promise((r) => setTimeout(r, 1000)); }
  live.ctx = boo.ensureAudio(); live.gain = live.ctx.createGain(); live.gain.connect(live.ctx.destination); live.next = 0; live.on = true;
  liveCtl({ type: "style", text: $("#liveStyle").value }); liveCtl({ type: "drums", on: $("#liveDrums").checked });
  $("#liveState").textContent = "playing"; liveMidi();
  const r = await fetch("/api/live/stream"); live.reader = r.body.getReader(); let carry = new Uint8Array(0);
  while (live.on) {
    const { value, done } = await live.reader.read(); if (done) break;
    const buf = new Uint8Array(carry.length + value.length); buf.set(carry); buf.set(value, carry.length);
    const usable = buf.length - (buf.length % 4); carry = buf.slice(usable);
    if (!usable) continue;
    const i16 = new Int16Array(buf.buffer.slice(0, usable)), frames = i16.length / 2;
    const ab = live.ctx.createBuffer(2, frames, 48000), L = ab.getChannelData(0), R = ab.getChannelData(1);
    for (let i = 0; i < frames; i++) { L[i] = i16[2 * i] / 32768; R[i] = i16[2 * i + 1] / 32768; }
    const src = live.ctx.createBufferSource(); src.buffer = ab; src.connect(live.gain);
    const now = live.ctx.currentTime; if (live.next < now + 0.05) live.next = now + 0.25;  // a small jitter buffer (a style change can stall a chunk ~0.4 s)
    src.start(live.next); live.next += ab.duration;
  }
  if (live.on) { live.on = false; liveRefresh(); }
}
async function liveStop() { live.on = false; try { live.reader && live.reader.cancel(); } catch (_) {} await api("/api/live/stop", {}).catch(() => {}); $("#liveState").textContent = "off"; }
$("#liveBtn").onclick = () => showTab("live");
$("#liveStart").onclick = liveStart; $("#liveStop").onclick = liveStop;
$("#liveStyleSet").onclick = () => liveCtl({ type: "style", text: $("#liveStyle").value });
$("#liveStyleTake").onclick = () => { const g = ghostTake(); if (g && g.status === "done") api("/api/live/style_take", { pid, node: g.id, weight: 0.6 }).catch((e) => toast(e.message)); else toast("Open a song and pick a finished take first."); };
$("#liveDrums").onchange = () => liveCtl({ type: "drums", on: $("#liveDrums").checked });
for (const [id, label, key] of [["#liveTemp", "#tVal", "temperature"], ["#liveNotes", "#nVal", "cfg_notes"], ["#liveCfg", "#sVal", "cfg_musiccoca"]])
  $(id).oninput = () => { $(label).textContent = $(id).value; liveCtl({ type: "params", [key]: +$(id).value }); };
$("#liveRec").onclick = async () => { live.rec = !live.rec; await api("/api/live/record", { on: live.rec }); $("#liveRec").classList.toggle("on", live.rec); $("#liveRec").textContent = live.rec ? "■ Recording…" : "● Record"; };
$("#liveSave").onclick = async () => {
  try { if (live.rec) { live.rec = false; $("#liveRec").textContent = "● Record"; $("#liveRec").classList.remove("on"); }
    await api("/api/live/save", pid ? { pid } : {}); $("#liveState").textContent = pid ? "saved into the song's tree" : "saved into the Magenta tab"; }
  catch (e) { $("#liveState").textContent = e.message; }
};

// ---------------------------------------------------------------- Magenta RealTime jam (offline)
$("#jamBtn").onclick = async () => {
  if (!pid) { toast("Start a song first."); return; }
  const prompt = window.prompt("Magenta jam: a style to steer it (e.g. 'warm flute over soft bongos')", "dreamy synth arpeggios");
  if (prompt === null) return;
  const g = ghostTake(), useTake = g && g.status === "done" && confirm(`Also steer it by the sound of take ${g.letter}?`);
  try { await api(`/api/projects/${pid}/jam`, { prompt, seconds: 30, ...(useTake ? { node: g.id } : {}) }); } catch (e) { toast(e.message); }
};

// ---------------------------------------------------------------- credits
$("#creditsBtn").onclick = async () => {
  const c = await api("/api/credits");
  $("#credits").innerHTML = `<p><a href="https://acemusic.ai" target="_blank" rel="noopener"><b>ACE Music</b></a> — songs are made with ACE Music V1 Flash. ACE Music v1 Flash is licensed under the ACE Music v1 Flash Community License Agreement, Copyright © 2026 TimeDomain, Inc. All Rights Reserved.</p><ul>` +
    c.map((x) => `<li><a href="${esc(x.url)}" target="_blank" rel="noopener">${esc(x.name)}</a> — ${esc(x.by)}: ${esc(x.what)}. <span class="note">${esc(x.licence)}</span></li>`).join("") + "</ul>";
  $("#creditsPanel").showModal();
};

// ---------------------------------------------------------------- projects
function showLanding(on) { $("#landing").style.display = on ? "flex" : "none"; $("#world").style.display = on ? "none" : "block"; }
async function listProjects() {
  const { projects } = await api("/api/projects");
  $("#recent").innerHTML = projects.slice(0, 12).map((p) => `<button data-open="${p.id}">${esc(p.title)} · ${p.takes} takes</button>`).join("");
}
$("#recent").addEventListener("click", (e) => { const b = e.target.closest("[data-open]"); if (b) openProject(b.dataset.open); });
$("#ideaForm").onsubmit = async (e) => {
  e.preventDefault(); const idea = $("#idea").value.trim(); if (!idea) return;
  boo.ensureAudio();
  try { const v = await api("/api/projects", { idea }); seenLines = 0; openProject(v.id); } catch (x) { toast(x.message); }
};
$("#newBtn").onclick = () => { showTab("songs"); if (es) es.close(); pid = null; view = null; history.replaceState(null, "", "/"); $("#lines").innerHTML = ""; seenLines = 0; $("#songTitle").textContent = ""; showLanding(true); listProjects(); stopAll(); };
function openProject(id) {
  if (es) es.close();
  pid = id; seenLines = 0; $("#lines").innerHTML = ""; autoplayed = new Set();
  history.replaceState(null, "", "/?song=" + id);
  showLanding(false);
  es = new EventSource(`/api/projects/${id}/events`);
  es.onmessage = (m) => {
    const first = !view || view.id !== id;
    view = JSON.parse(m.data);
    if (first) { (view.chat || []).length && (seenLines = 0); }
    $("#songTitle").textContent = view.brief && view.brief.title ? `${view.brief.title} — ${view.idea}` : view.idea;
    const quiet = first;
    if (quiet) { renderChat(view.chat || []); } else renderChat(view.chat || []);
    renderTree(view);
    maybeAutoplay(view);
    liveCovers();
  };
  es.onerror = () => {};
}

await loadCatalog();
const q = new URLSearchParams(location.search).get("song");
if (q) openProject(q); else { showLanding(true); listProjects(); }
const qt = new URLSearchParams(location.search).get("tab");
if (qt && ["images", "magenta", "live"].includes(qt)) showTab(qt);
