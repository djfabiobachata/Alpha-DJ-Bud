/* Alpha DJ Bud – front end (texts come from i18n.js) */
"use strict";

const $ = (id) => document.getElementById(id);
let S = null;            // last state from server
let lastSig = "";

// Mixed In Key style Camelot colours (1..12)
const CAM_COLORS = {
  1: "#3ff2c0", 2: "#6ff57b", 3: "#a6f25a", 4: "#e5e05a", 5: "#ffb35a", 6: "#ff8a6b",
  7: "#ff6f9e", 8: "#f07fdc", 9: "#c48bff", 10: "#9aa6ff", 11: "#6fc6ff", 12: "#4fe6f0",
};
const keyNum = (k) => parseInt(k, 10);
const keyColor = (k) => (k ? CAM_COLORS[keyNum(k)] || "#888" : "#444");
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

async function api(path, body) {
  const opt = body === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
  const r = await fetch("/api/" + path, opt);
  const j = await r.json();
  if (!r.ok) throw new Error(j.error || r.statusText);
  return j;
}

function toast(msg) {
  const el = document.createElement("div");
  el.className = "toast"; el.textContent = msg;
  document.body.appendChild(el);
  setTimeout(() => el.remove(), 3200);
}

/* ---------------- Camelot wheel ---------------- */
function arc(r1, r2, a1, a2) {
  const p = (r, a) => [r * Math.cos(a), r * Math.sin(a)];
  const [x1, y1] = p(r2, a1), [x2, y2] = p(r2, a2), [x3, y3] = p(r1, a2), [x4, y4] = p(r1, a1);
  return `M${x1},${y1} A${r2},${r2} 0 0 1 ${x2},${y2} L${x3},${y3} A${r1},${r1} 0 0 0 ${x4},${y4} Z`;
}
function compatible(k) {
  const n = keyNum(k), L = k.slice(-1), o = L === "A" ? "B" : "A";
  const w = (x) => ((x - 1 + 12) % 12) + 1;
  return [n + L, n + o, w(n - 1) + L, w(n + 1) + L, w(n + 6) + L, w(n + 6) + o];
}
function drawWheel(current) {
  const ok = new Set(current ? compatible(current) : []);
  let out = "";
  for (let n = 1; n <= 12; n++) {
    const a0 = ((n - 1) * 30 - 90 - 15) * Math.PI / 180, a1 = a0 + 30 * Math.PI / 180;
    for (const [L, r1, r2] of [["B", 68, 104], ["A", 34, 68]]) {
      const code = n + L;
      const cls = !current ? "seg-ok" : code === current ? "seg-cur" : ok.has(code) ? "seg-ok" : "seg-dim";
      const mid = (a0 + a1) / 2, rm = (r1 + r2) / 2;
      out += `<path d="${arc(r1, r2, a0 + .01, a1 - .01)}" fill="${CAM_COLORS[n]}" class="${cls}"/>`;
      out += `<text x="${rm * Math.cos(mid)}" y="${rm * Math.sin(mid)}" class="${cls}">${code}</text>`;
    }
  }
  out += `<circle r="30" fill="#0b0a10" stroke="#2d2438"/>`;
  out += `<text y="0" style="fill:${current ? "#3dff8f" : "#555"};font-size:15px">${current || "--"}</text>`;
  $("wheel").innerHTML = out;
}

/* ---------------- rendering ---------------- */
const genreName = (id) => (S && S.genres.find((g) => g.id === id) || { name: id }).name;
const relName = (r) => t("rel." + r);
const reasonText = (r) => t("why." + r.code, { n: r.n });

function render(s) {
  S = s;
  if (s.platform && s.platform !== PLATFORM) { PLATFORM = s.platform; setLanguage(s.language || LANG); }
  if (setApp(s.software)) setLanguage(s.language || LANG);
  if (s.language && s.language !== LANG) setLanguage(s.language);
  showPicker(s);
  $("ver").textContent = "v" + s.app.version;
  const up = s.update || {};
  $("btnUpdate").hidden = !up.available;
  $("btnUpdate").textContent = up.installing ? t("upd.installing") : "⬆ v" + (up.latest || "");
  $("btnUpdate").title = t("upd.available", { v: up.latest || "" });

  // status
  const db = s.db;
  const gname = genreName(s.genre);
  $("ledDjay").className = "led " + (db.ok ? "on" : "err");
  $("ledAppName").textContent = (APP.id === "djay" ? "djay" : APP.name.split(" ")[0]).toUpperCase();
  $("ledBrain").className = "led purple" + (s.brain.transitions ? " on" : "");
  let status;
  if (s.software && !s.software.chosen) status = t("status.chooseSoftware");
  else if (!db.ok) status = "⚠ " + (db.error === "notFound" ? t("status.notFound") : (db.error || t("status.noLib")));
  else if (!s.playlistByGenre[s.genre]) status = t("status.choose", { genre: gname });
  else if (!s.current) status = t("status.lib", { n: db.tracks });
  else status = t("status.playing", { genre: gname.toUpperCase(), pool: s.poolSize, played: s.played.length });
  if (s.nowPlayingUnmatched && s.nowPlayingUnmatched.title)
    status = "⚠ " + t("np.unmatched", { title: s.nowPlayingUnmatched.title });
  $("statusLcd").textContent = status;

  // setup
  fillSelect($("selEvent"), s.events.map((e) => [e.id, t("event." + e.id)]), s.event);
  const allowed = s.event === "mista" ? s.mixedGenres : [s.event];
  $("genreSeg").innerHTML = s.genres.map((g) =>
    `<button data-g="${g.id}" class="${g.id === s.genre ? "on" : ""}${allowed.includes(g.id) ? "" : " off-night"}">${g.name.toUpperCase()}</button>`).join("");
  fillPlaylists($("selPlaylist"), s.playlists, s.playlistByGenre[s.genre] || "");
  $("poolCount").textContent = s.poolSize ? `· ${s.poolSize} ${t("setup.tracks")}` : "";

  // now playing
  const c = s.current;
  $("nowTitle").textContent = c ? c.title : "—";
  $("nowArtist").textContent = c ? (c.artist || t("now.unknownArtist")) : (db.ok ? t("now.startTrack") : t("now.notConnected"));
  $("nowKey").textContent = c && c.key ? c.key : "--";
  $("nowKey").className = "seg7 key";
  $("nowKey").style.color = c && c.key ? keyColor(c.key) : "";
  $("nowMusical").textContent = c && c.musicalKey ? c.musicalKey : "";
  $("nowBpm").textContent = c && c.bpm ? c.bpm.toFixed(1) : "---";
  $("nowBpm").classList.toggle("live", !!(c && c.bpmLive));
  $("nowBpm").title = c && c.bpmLive ? t("live.title", { orig: (c.bpmAnalyzed || 0).toFixed(1) }) : "";
  const deckTxt = c && c.deck != null ? t("now.deck") + " " + (c.deck + 1) : "";
  const origTxt = c && c.bpmLive && c.bpmAnalyzed && Math.abs(c.bpmAnalyzed - c.bpm) >= 0.05
    ? t("live.orig", { orig: c.bpmAnalyzed.toFixed(1) }) : "";
  $("nowDeck").textContent = [deckTxt, origTxt].filter(Boolean).join(" · ");
  $("nowSource").textContent = c ? (c.source === "app" ? t("now.fromDjay") : t("now.manual")) + (c.inPool ? "" : t("now.outside")) : "";
  drawWheel(c && c.key);

  renderSuggestions(s);

  // brain
  const b = s.brain;
  $("brainConf").textContent = b.confidence + "%";
  $("brainFollow").textContent = b.followedPct + "%";
  $("knobConf").style.transform = `rotate(${-135 + 2.7 * b.confidence}deg)`;
  $("knobFollow").style.transform = `rotate(${-135 + 2.7 * b.followedPct}deg)`;
  $("brainTxt").innerHTML = b.transitions
    ? t("brain.learned", { t: b.transitions, genre: esc(gname), k: b.tracksKnown, s: b.sets }) +
      (b.favouriteRelation ? "<br>" + t("brain.prefers", { rel: esc(relName(b.favouriteRelation)) }) : "")
    : t("brain.empty", { genre: esc(gname) });

  $("playedList").innerHTML = s.played.map((tr) =>
    `<li><span class="k" style="background:${keyColor(tr.key)}">${tr.key || "--"}</span>${esc(tr.title)}${tr.artist ? " · " + esc(tr.artist) : ""}</li>`).join("");
  $("playedList").scrollTop = 1e6;
}

function renderSuggestions(s) {
  const list = $("nextList");
  const st = s.filterStats || {};
  $("nextInfo").textContent = s.suggestions.length ? `· ${s.suggestions.length}` : "";
  $("btnRefresh").disabled = !s.suggestions.length;
  const empty = (html) => (list.innerHTML = `<div class="empty">${html}</div>`);
  if (!s.db.ok) empty(t("next.noLib"));
  else if (!s.playlistByGenre[s.genre]) empty(t("next.choosePl", { genre: esc(genreName(s.genre)) }));
  else if (!s.current) empty(t("next.waiting"));
  else if (!s.current.key || !s.current.bpm) empty(t("next.notAnalyzed"));
  else if (!s.suggestions.length) empty(t("next.none"));
  else {
    list.innerHTML = s.suggestions.map((tr, i) => {
      const d = tr.bpmDelta, dcls = d > 0.05 ? "up" : d < -0.05 ? "down" : "";
      const ds = (d > 0 ? "+" : "") + d.toFixed(1);
      const tag = tr.bpmTag ? `<em class="bpmtag ${tr.bpmTag}">${tr.bpmTag === "up" ? "▲" : "▼"} ${esc(t("tag." + tr.bpmTag))}</em>` : "";
      const why = (tag ? tag + " " : "") + (tr.reasons && tr.reasons.length ? `<i>★ ${esc(tr.reasons.map(reasonText).join(" · "))}</i>` : "");
      return `<div class="trk${i < 3 ? " top" : ""}${tr.hasFile ? " can-drag" : " no-file"}" data-id="${tr.id}"
        ${tr.hasFile ? 'draggable="true"' : ""} title="${esc(tr.hasFile ? t("drag.hint") : t("drag.noFile"))}">
        <div class="rank">${i + 1}</div>
        <div><span class="badge" style="background:${keyColor(tr.key)}">${tr.key}</span></div>
        <div class="ti"><b title="${esc(tr.title)}">${esc(tr.title)}</b><span>${esc(tr.artist || "—")} ${why}</span></div>
        <div class="bpm">${tr.bpm.toFixed(1)}<small class="${dcls}">${ds}</small></div>
        <div class="score"><div class="meter"><i style="width:${tr.score}%"></i></div><div class="rel">${esc(relName(tr.relation))}</div></div>
        <div class="acts">
          <button class="like" title="${esc(t("next.like"))}">♥</button>
          <button class="hide" title="${esc(t("next.hide"))}">✕</button>
        </div></div>`;
    }).join("");
  }
  const ex = ["key", "bpm", "artist", "played", "noData"].filter((k) => st[k]).map((k) => t("ex." + k, { n: st[k] }));
  $("filterNote").textContent = ex.length ? t("next.excluded") + ": " + ex.join(" · ") : "";
  rowsSig = ""; setTimeout(sendDragRows, 0);
}

function fillPlaylists(sel, playlists, value) {
  const groups = [["app", APP.name], ["music", t("grp.music")], ["files", t("grp.files")]];
  const sig = LANG + JSON.stringify(playlists.map((p) => [p.id, p.name, p.count, p.depth, p.group]));
  if (sel.dataset.sig !== sig) {
    const opt = (p) => {
      const name = p.label ? t(p.label) : p.name;
      const icon = p.type === "folder" ? "📁" : "♫";
      return `<option value="${esc(p.id)}">${"\u00a0\u00a0".repeat(p.depth)}${icon} ${esc(name)} (${p.count})</option>`;
    };
    let html = `<option value="">${esc(t("setup.choose"))}</option>`;
    for (const [g, label] of groups) {
      const items = playlists.filter((p) => (p.group || "app") === g);
      if (items.length) html += `<optgroup label="${esc(label)}">${items.map(opt).join("")}</optgroup>`;
    }
    sel.innerHTML = html;
    sel.dataset.sig = sig;
  }
  if (document.activeElement !== sel) sel.value = value;
}

function fillSelect(sel, items, value) {
  const sig = JSON.stringify(items);
  if (sel.dataset.sig !== sig) {
    sel.innerHTML = items.map(([v, txt]) => `<option value="${esc(v)}">${esc(txt)}</option>`).join("");
    sel.dataset.sig = sig;
  }
  if (document.activeElement !== sel) sel.value = value;
}

/* ---------------- polling ---------------- */
async function refresh(force) {
  try {
    const s = await api("state");
    const sig = s.version + "|" + s.language + "|" + JSON.stringify(s.current) + "|" + s.suggestions.map((x) => x.id + x.score).join(",");
    if (force || sig !== lastSig) { lastSig = sig; render(s); }
  } catch (e) {
    $("statusLcd").textContent = "⚠ " + t("status.down", { e: e.message });
    $("ledDjay").className = "led err";
  }
}
async function act(name, body, msg) {
  try {
    const r = await api(name, body || {});
    if (msg) toast(typeof msg === "function" ? msg(r) : msg);
  } catch (e) { toast(t("toast.error", { e: e.message })); }
  refresh(true);
}

/* ---------------- events ---------------- */
$("selEvent").onchange = (e) => act("event", { event: e.target.value });
$("genreSeg").onclick = (e) => { const g = e.target.dataset.g; if (g) act("genre", { genre: g }); };
$("selPlaylist").onchange = (e) => act("playlist", { id: e.target.value });
$("btnNewSet").onclick = () => { if (confirm(t("toast.newSetConfirm"))) act("newset", {}, t("toast.newSet")); };
$("btnEndSet").onclick = () => act("endset", {}, (r) => t("toast.endSet", { n: r.tracks }));
$("btnImport").onclick = () => act("import-history", {}, (r) => r.imported ? t("toast.imported", { n: r.imported }) : t("toast.noImport"));
$("btnRefresh").onclick = () => {
  const b = $("btnRefresh");
  b.classList.remove("spin"); void b.offsetWidth; b.classList.add("spin");
  act("refresh");
};
$("btnCompact").onclick = () => {
  const compact = !(S && S.compact);
  act("window", { compact });
  if (!(S && S.hasWindow)) { try { compact ? window.resizeTo(380, 600) : window.resizeTo(1100, 800); } catch (e) {} }
};
$("nextList").onclick = (e) => {
  const row = e.target.closest(".trk"); const b = e.target.closest("button");
  if (!row || !b) return;
  const id = row.dataset.id;
  if (b.classList.contains("like")) act("like", { id, value: 1 }, t("toast.liked"));
  else if (b.classList.contains("hide")) act("hide", { id });
};

/* ---------------- first start: which DJ software ---------------- */
let swChoice = null, swDetected = null;
async function showPicker(s) {
  const sw = s.software;
  const open = !!(sw && !sw.chosen);
  $("swPicker").hidden = !open;
  if (!open) return;
  if (swDetected === null) {
    swDetected = {};
    try { swDetected = await api("software"); } catch (e) {}
    if (!swChoice) swChoice = (sw.list.find((x) => swDetected[x.id]) || {}).id || sw.id;
  }
  $("swCards").innerHTML = sw.list.map((x) =>
    `<button class="swcard${swDetected[x.id] ? " found" : ""}${x.id === swChoice ? " on" : ""}" data-sw="${x.id}">` +
    `<b>${esc(x.name)}</b><small>${esc(swDetected[x.id] ? t("sw.found") : t("sw.notFound"))}</small></button>`).join("");
  $("btnSwStart").disabled = !swChoice;
}
$("swCards").onclick = (e) => {
  const b = e.target.closest(".swcard");
  if (!b) return;
  swChoice = b.dataset.sw;
  if (S) showPicker(S);
};
$("btnSwStart").onclick = async () => {
  if (!swChoice) return;
  const name = (S.software.list.find((x) => x.id === swChoice) || {}).name || swChoice;
  $("swPicker").hidden = true;
  await act("software", { id: swChoice }, t("sw.changed", { name }));
};

function renderSoftwareSettings() {
  const sw = S.software;
  fillSelect($("optSoftware"), sw.list.map((x) => [x.id, x.name]), sw.id);
  $("optSoftware").value = sw.id;
  $("optTraktorPort").value = sw.traktorPort || 8000;
  updateSoftwareHelp();
}
function updateSoftwareHelp() {
  const sw = S.software, id = $("optSoftware").value;
  const name = (sw.list.find((x) => x.id === id) || {}).name || id;
  $("swHelp").textContent = t("sw.help." + id, { port: $("optTraktorPort").value || 8000 });
  $("rowTraktorPort").hidden = id !== "traktor";
  let st = "";
  if (id === sw.id && id === "traktor" && sw.broadcast) {
    const b = sw.broadcast;
    st = b.error ? t("sw.bc.error", { port: b.port }) : b.connected ? t("sw.bc.connected") : t("sw.bc.listening", { port: b.port });
  }
  if (id === sw.id && id === "rekordbox" && sw.xml) st = t("sw.rbXml");
  $("swStatus").textContent = st;
  $("optDb").placeholder = id === sw.id ? sw.hint : "";
  $("optDb").disabled = id !== sw.id;
  $("optDb").dataset.name = name;
}
$("optSoftware").onchange = updateSoftwareHelp;
$("optTraktorPort").oninput = updateSoftwareHelp;

/* ---------------- drag a suggestion onto a deck ---------------- */
const nativeDrag = () => !!(window.pywebview && window.pywebview.api && window.pywebview.api.set_drag_rows);
// Native window: macOS does the drag. The app needs to know where each row
// is, so it can arm the drag even on the first click (window not active).
let rowsSig = "";
function sendDragRows() {
  if (!nativeDrag() || !window.pywebview.api.set_drag_rows) return;
  const rows = [...document.querySelectorAll("#nextList .trk.can-drag")].map((el) => {
    const r = el.getBoundingClientRect();
    return { id: el.dataset.id, x: Math.round(r.left), y: Math.round(r.top), w: Math.round(r.width), h: Math.round(r.height) };
  });
  const sig = JSON.stringify(rows);
  if (sig === rowsSig) return;
  rowsSig = sig;
  window.pywebview.api.set_drag_rows(rows).catch(() => { rowsSig = ""; });
}
$("nextList").addEventListener("scroll", sendDragRows);
window.addEventListener("resize", sendDragRows);
window.addEventListener("pywebviewready", () => { rowsSig = ""; sendDragRows(); });
setInterval(sendDragRows, 1000);

let dragRow = null, dragFrom = null;
$("nextList").addEventListener("mousedown", (e) => {
  const row = e.target.closest(".trk.can-drag");
  if (!row || e.button !== 0 || e.target.closest("button") || !nativeDrag()) return;
  e.preventDefault();               // no text selection: the system does the drag
  dragRow = row;
  dragFrom = { x: e.clientX, y: e.clientY };
  row.classList.add("dragging");
});
// Windows: the page starts the drag after a small move (mouse still down)
document.addEventListener("mousemove", (e) => {
  if (PLATFORM !== "win" || !dragRow || !dragFrom || !(e.buttons & 1)) return;
  if (Math.hypot(e.clientX - dragFrom.x, e.clientY - dragFrom.y) < 4) return;
  const row = dragRow;
  dragFrom = null;
  window.pywebview.api.start_drag(row.dataset.id).then((r) => {
    row.classList.remove("dragging");
    if (dragRow === row) dragRow = null;
    if (r && !r.ok && r.code === "noFile") toast(t("drag.noFile"));
    else if (r && !r.ok) toast(t("drag.notStarted") + (r.error ? " (" + r.error + ")" : ""));
  }).catch(() => {});
});
const endDrag = () => {
  const row = dragRow; dragRow = null;
  if (row) row.classList.remove("dragging");
  dragFrom = null;
  if (!nativeDrag() || PLATFORM === "win") return;   // Windows reports in start_drag
  setTimeout(async () => {
    try {
      const st = await window.pywebview.api.drag_status();
      if (!st || !st.armed) return;
      if (st.result === "rejected") toast(t("drag.rejected"));
      else if (!st.started && row) {
        const why = st.error || (!st.monitor ? (st.install_error || "monitor not installed")
                   : st.dragged_events === 0 ? "" : "");
        if (why) toast(t("drag.notStarted") + " (" + why + ")");
      }
    } catch (e) {}
  }, 400);
};
document.addEventListener("mouseup", endDrag);
window.addEventListener("focus", () => { if (dragRow) { dragRow.classList.remove("dragging"); dragRow = null; } });
$("nextList").addEventListener("dragstart", (e) => {   // browser mode fallback
  const row = e.target.closest(".trk.can-drag");
  if (!row || nativeDrag()) { e.preventDefault(); return; }
  const tr = S.suggestions.find((x) => x.id === row.dataset.id);
  if (!tr || !tr.fileUrl) { e.preventDefault(); return; }
  const path = decodeURIComponent(tr.fileUrl.replace("file://", ""));
  const name = path.split("/").pop();
  e.dataTransfer.effectAllowed = "copy";
  e.dataTransfer.setData("text/uri-list", tr.fileUrl);
  e.dataTransfer.setData("text/plain", path);
  e.dataTransfer.setData("DownloadURL", `audio/mpeg:${name}:${location.origin}/api/file?id=${encodeURIComponent(tr.id)}`);
});

let searchTimer;
$("search").oninput = () => { clearTimeout(searchTimer); searchTimer = setTimeout(doSearch, 200); };
async function doSearch() {
  const q = $("search").value.trim();
  if (!q) { $("searchList").innerHTML = ""; return; }
  const res = await api("search?q=" + encodeURIComponent(q));
  $("searchList").innerHTML = res.length ? res.map((tr) =>
    `<div class="trk" data-id="${tr.id}" title="${esc(t("side.setCurrent"))}"><div><span class="badge" style="background:${keyColor(tr.key)}">${tr.key || "--"}</span></div>
     <div class="ti"><b>${esc(tr.title)}</b><span>${esc(tr.artist || "—")}</span></div><div class="bpm">${tr.bpm ? tr.bpm.toFixed(0) : "--"}</div></div>`).join("")
    : `<div class="empty">${t("side.noResults")}</div>`;
}
$("searchList").onclick = (e) => {
  const row = e.target.closest(".trk");
  if (row) { act("current", { id: row.dataset.id }, t("toast.manual")); $("search").value = ""; $("searchList").innerHTML = ""; }
};

/* updates */
function updInfoText(u) {
  if (!u) return "";
  let txt = t("upd.current", { v: S.app.version });
  if (u.available) txt += " · " + t("upd.available", { v: u.latest });
  else if (u.error) txt += " · " + t("upd.err." + u.error);
  else if (u.checkedAt) txt += " · " + t("upd.upToDate");
  return txt;
}
$("btnUpdate").onclick = async () => {
  const u = S.update || {};
  if (u.installing) return;
  if (!u.installedApp) { toast(t("upd.err.notInstalled")); return; }
  if (!confirm(t("upd.confirm", { v: u.latest }))) return;
  $("btnUpdate").textContent = t("upd.installing");
  try {
    const r = await api("update-install", {});
    if (r.ok) toast(t("upd.done", { v: r.version }));
    else toast(t("upd.err." + r.code) + (r.detail ? " (" + r.detail.slice(0, 120) + ")" : ""));
  } catch (e) { toast(t("upd.done", { v: u.latest })); }   // app is restarting
};
$("btnCheckUpdate").onclick = async () => {
  $("updInfo").textContent = t("upd.checking");
  try { const r = await api("update-check", {}); S.update = r; $("updInfo").textContent = updInfoText(r); refresh(true); }
  catch (e) { $("updInfo").textContent = t("upd.err.network"); }
};

/* folders on the Mac (Finder / USB) */
const num = (v, d) => { const n = parseFloat(v); return isNaN(n) ? d : n; };
function renderFolders() {
  const f = S.folders || [];
  const info = S.files || {};
  $("folderList").innerHTML = f.length ? f.map((p) =>
    `<div class="folder"><span title="${esc(p)}">📁 ${esc(p)}</span><button class="hw small rm" data-path="${esc(p)}">✕</button></div>`).join("")
    : `<div class="dbinfo">${esc(t("fold.none"))}</div>`;
  $("folderInfo").textContent = info.scanning ? t("fold.scanning") : (f.length ? t("fold.count", { n: info.tracks || 0 }) : "");
}
$("folderList").onclick = async (e) => {
  const b = e.target.closest("button.rm");
  if (!b) return;
  await act("folders", { remove: b.dataset.path });
  renderFolders();
};
$("btnAddFolder").onclick = async () => {
  let paths = [];
  if (nativeDrag() && window.pywebview.api.pick_folder) paths = await window.pywebview.api.pick_folder();
  else { const p = prompt(t("fold.prompt")); if (p) paths = [p]; }
  for (const p of paths) await act("folders", { add: p }, t("fold.added"));
  setTimeout(() => { refresh(true).then(renderFolders); }, 300);
};

$("btnMusicRetry").onclick = () => act("music-retry", {}, t("set.musicRetrying"));

/* settings */
$("btnSettings").onclick = () => {
  const o = S.options;
  $("optLang").value = LANG;
  $("optAutoUpdate").checked = S.autoUpdateCheck !== false;
  $("updInfo").textContent = updInfoText(S.update);
  const tg = Object.assign({ bachata: 4, salsa: 6, zouk: 10 }, o.bpmToleranceByGenre || {});
  $("optTolB").value = tg.bachata; $("optTolS").value = tg.salsa; $("optTolZ").value = tg.zouk;
  renderFolders();
  $("optArtist").value = o.artistWindow; $("optLimit").value = o.limit;
  $("optVariety").value = String(o.variety ?? 50);
  $("optTritone").checked = o.includeTritone; $("optHalf").checked = o.halfDouble; $("optReplays").checked = o.avoidReplays;
  $("optDedupe").checked = o.dedupeSongs !== false;
  $("optComments").checked = S.keyFromComments; $("optAutoGenre").checked = S.autoGenre;
  $("optLiveBpm").checked = S.liveBpm !== false;
  const ls = S.liveStatus || {};
  $("liveInfo").textContent = S.liveBpm === false ? "" : ls.ok ? t("live.ok") + " · " + ls.bpm.toFixed(1) + " BPM"
    : ls.error ? t("live.err." + ls.error)
    : ls.info ? t("live.info", { title: ls.title || "", info: t("live.why." + (ls.info === "title not found" ? "noTitle" : "noBpm")) }) : "";
  $("optDb").value = (S.software && S.software.path) || "";
  renderSoftwareSettings();
  $("dbInfo").textContent = (S.db.path ? t("set.inUse", { path: S.db.path, n: S.db.tracks }) : t("set.noDb")) +
    "\n" + (S.music && S.music.ok ? t("set.music", { n: S.music.tracks })
                                  : t("set.musicErr") + (S.music && S.music.error ? "\n→ " + S.music.error : ""));
  $("btnMusicRetry").hidden = !!(S.music && S.music.ok);
  $("settings").hidden = false;
};
// live preview of the language inside the dialog
$("optLang").onchange = (e) => setLanguage(e.target.value);
$("btnCloseSettings").onclick = () => { $("settings").hidden = true; if (S) setLanguage(S.language); render(S); };
$("btnSaveSettings").onclick = () => {
  const body = {
    language: $("optLang").value,
    options: {
      bpmToleranceByGenre: { bachata: num($("optTolB").value, 4), salsa: num($("optTolS").value, 6), zouk: num($("optTolZ").value, 10) },
      artistWindow: parseInt($("optArtist").value, 10) || 0,
      limit: parseInt($("optLimit").value, 10) || 15, includeTritone: $("optTritone").checked,
      halfDouble: $("optHalf").checked, avoidReplays: $("optReplays").checked, dedupeSongs: $("optDedupe").checked,
      variety: parseInt($("optVariety").value, 10),
    },
    keyFromComments: $("optComments").checked, autoGenre: $("optAutoGenre").checked,
    liveBpm: $("optLiveBpm").checked,
    autoUpdateCheck: $("optAutoUpdate").checked,
  };
  const newSw = $("optSoftware").value;
  if (newSw === S.software.id) {
    if ($("optDb").value.trim() !== (S.software.path || "")) body.dbPath = $("optDb").value.trim();
    if (newSw === "traktor") body.traktorPort = parseInt($("optTraktorPort").value, 10) || 8000;
  }
  $("settings").hidden = true;
  setLanguage(body.language);
  act("options", body, t("toast.saved")).then(() => {
    if (newSw === S.software.id) return;
    const name = $("optDb").dataset.name || newSw;
    if (!confirm(t("sw.changeConfirm", { name }))) return;
    toast(t("sw.restarting", { name }));
    act("software", { id: newSw });
  });
};

setLanguage("en");
refresh(true);
setInterval(refresh, 1500);
