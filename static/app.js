"use strict";
// Home Reels front end. No frameworks, no network beyond 127.0.0.1.

const $ = (s, el = document) => el.querySelector(s);
const main = $("#main");
const q = $("#q");
const ROW_LIMIT = 40;
const GRID_PAGE = 240;

const state = {
  folders: [], videos: [], byId: new Map(), mpv: true, ffmpeg: true, scanning: false,
  shown: [],          // videos currently on screen, in order (what Shuffle / Enter use)
  gridLimit: GRID_PAGE,
  heroId: null, dice: new Map(),
};

// ---------------------------------------------------------------- helpers
function el(tag, attrs = {}, ...kids) {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v == null || v === false) continue;
    if (k === "class") n.className = v;
    else if (k === "text") n.textContent = v;
    else if (k.startsWith("on")) n.addEventListener(k.slice(2), v);
    else n.setAttribute(k, v === true ? "" : v);
  }
  for (const c of kids.flat()) if (c != null) n.append(c.nodeType ? c : document.createTextNode(c));
  return n;
}
const svg = (inner) => { const t = document.createElement("template");
  t.innerHTML = `<svg viewBox="0 0 24 24" aria-hidden="true">${inner}</svg>`; return t.content.firstChild; };
const ICON_FOLDER = '<path d="M3 6.5A1.5 1.5 0 0 1 4.5 5H9l2 2h8.5A1.5 1.5 0 0 1 21 8.5v9a1.5 1.5 0 0 1-1.5 1.5h-15A1.5 1.5 0 0 1 3 17.5z" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round"/>';
const ICON_PLAY = '<path d="M7 4.5v15l13-7.5z" fill="currentColor"/>';
const ICON_SHUFFLE = '<path d="M3 7h3c4 0 6 10 10 10h5M3 17h3c1.6 0 2.8-1.6 3.9-3.6M14 9.6C15 8.2 16 7 17.5 7H21M18 4l3 3-3 3M18 14l3 3-3 3" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>';

function fmtDur(s) {
  if (!s) return "";
  s = Math.round(s);
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), sec = s % 60;
  return h ? `${h}:${String(m).padStart(2, "0")}:${String(sec).padStart(2, "0")}` : `${m}:${String(sec).padStart(2, "0")}`;
}
function fmtSize(b) {
  const u = ["B", "KB", "MB", "GB", "TB"]; let i = 0;
  while (b >= 1024 && i < u.length - 1) { b /= 1024; i++; }
  return `${b.toFixed(b < 10 && i ? 1 : 0)} ${u[i]}`;
}
function fmtDate(t) { return new Date(t * 1000).toLocaleDateString(undefined, { year: "numeric", month: "short", day: "numeric" }); }

let toastTimer;
function toast(msg, err = false) {
  const t = $("#toast");
  t.textContent = msg; t.classList.toggle("err", err); t.classList.add("show");
  clearTimeout(toastTimer); toastTimer = setTimeout(() => t.classList.remove("show"), err ? 4500 : 1800);
}

async function api(path, body) {
  const opts = body === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
  const r = await fetch(path, opts);
  if (r.status === 403 && !sessionStorage.getItem("hs-reloaded")) {
    // Home Reels was restarted, so this page's key is stale: reload once to get a new one.
    sessionStorage.setItem("hs-reloaded", "1");
    location.reload();
    await new Promise(() => {});
  }
  if (r.ok) sessionStorage.removeItem("hs-reloaded");
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(data.error || `HTTP ${r.status}`);
  return data;
}

// Highlight every search term inside text, safely (no innerHTML).
function highlight(text, terms) {
  if (!terms.length) return [text];
  const low = text.toLowerCase(), marks = new Array(text.length).fill(false);
  for (const t of terms) { let i = low.indexOf(t); while (i !== -1) { for (let k = i; k < i + t.length; k++) marks[k] = true; i = low.indexOf(t, i + 1); } }
  const out = []; let buf = "", on = false;
  for (let i = 0; i <= text.length; i++) {
    const m = i < text.length && marks[i];
    if (i === text.length || m !== on) { if (buf) out.push(on ? el("mark", { text: buf }) : buf); buf = ""; on = m; }
    if (i < text.length) buf += text[i];
  }
  return out;
}

// ---------------------------------------------------------------- search
// Same idea as `find -ipath "*term*"`: case-insensitive substring on the
// path inside the library folder. Several words must all match, any order.
// That path leaves out the library folder's own name, so a video directly inside it
// is also found by that name, but only in full: otherwise "home" would match
// everything in "Home Videos".
function words(s) { return s.toLowerCase().split(/\s+/).filter(Boolean); }
function terms() { return words(q.value); }
function matches(v, ts) { return ts.every((t) => v._hay.includes(t)) || ts.join(" ") === v._folder; }

// ---------------------------------------------------------------- cards
function card(v, ts, list = [v]) {
  const img = el("img", { alt: "", loading: "lazy", decoding: "async", draggable: "false" });
  img.addEventListener("load", () => img.classList.add("loaded"));
  img.addEventListener("error", () => img.remove());
  if (state.ffmpeg) img.src = `/thumb/${v.id}.jpg`;
  const prog = v.pos > 0 && v.duration && !v.watched
    ? progBar(v.pos / v.duration) : null;
  const thumb = el("div", { class: "thumb" },
    el("div", { class: "ph", text: v.ext }), img,
    el("span", { class: "ext", text: v.ext }),
    v.watched ? el("span", { class: "seen", title: "Watched (W to toggle)", text: "✓" }) : null,
    v.duration ? el("span", { class: "dur", text: fmtDur(v.duration) }) : null,
    prog,
    el("div", { class: "play" }, el("i")));
  const rel = v.rel.includes("/") ? v.rel.slice(0, v.rel.lastIndexOf("/")) : v.root.split("/").pop();
  const c = el("div", { class: "card", role: "button", tabindex: "0", "data-id": v.id, title: v.path },
    thumb,
    el("button", { class: "reveal", title: `Show in ${state.platform === "darwin" ? "Finder" : "its folder"} (R)`, tabindex: "-1",
      onclick: (e) => { e.stopPropagation(); revealId(v.id); } }, svg(ICON_FOLDER)),
    el("div", { class: "title" }, highlight(v.name, ts)),
    el("div", { class: "sub" }, highlight(rel, ts)));
  c.addEventListener("click", () => playFrom(v.id, list));
  c.addEventListener("focus", () => select(c, false));
  thumb.addEventListener("mouseenter", () => previewer.start(thumb, v.id, v.pos > 15 && !v.watched ? v.pos / v.duration : 0.2));
  thumb.addEventListener("mouseleave", () => previewer.stop());
  return c;
}

function addRow(r) { if (r) main.append(r); }  // empty rows are left out

function progBar(f) {
  const i = el("i"); i.style.width = `${Math.min(100, f * 100).toFixed(1)}%`;
  return el("div", { class: "prog" }, i);
}

function row(title, vids, ts, onSee) {
  if (!vids.length) return null;
  return el("section", { class: "row" },
    el("div", { class: "row-head" }, el("h2", { text: title }),
      onSee ? el("button", { class: "see", text: `See all ${vids.length} ›`, onclick: onSee }) : null),
    el("div", { class: "strip" }, vids.slice(0, ROW_LIMIT).map((v) => card(v, ts, vids))));
}

// ---------------------------------------------------------------- render
function render() {
  const ts = terms();
  previewer.stop(); heroPreview.stop(); heroFull.detach();
  main.replaceChildren();
  $("#count").textContent = "";

  if (!state.folders.length) return renderEmpty();

  const notices = [];
  if (!state.ffmpeg) notices.push(`ffmpeg isn't installed, so there are no posters and only mp4/mov/webm files can play. In Terminal: ${state.install} ffmpeg`);
  for (const n of notices) main.append(el("div", { class: "notice", text: n }));

  if (ts.length) return renderResults(ts);

  const vids = state.videos;
  state.shown = vids;
  if (!vids.length) {
    main.append(el("div", { class: "noresults", text: state.scanning ? "Scanning your folders…" : "No videos found in your library folders yet." }));
    return;
  }

  // Hero: a random pick each visit, so forgotten things resurface.
  if (!state.heroId || !state.byId.has(state.heroId)) state.heroId = vids[Math.floor(Math.random() * vids.length)].id;
  const h = state.byId.get(state.heroId);
  const heroBg = el("div", { class: "hero-bg" });
  if (state.ffmpeg) heroBg.style.setProperty("--poster", `url(/thumb/${h.id}.jpg)`);
  const hero = el("section", { class: "hero" }, el("div", { class: "hero-stage" }, heroBg,
    el("div", { class: "hero-body" },
      el("div", { class: "hero-kicker", text: "From your library · " + h.group }),
      el("h1", { text: h.name }),
      el("div", { class: "meta", text: [fmtDur(h.duration), h.ext.toUpperCase(), fmtSize(h.size), fmtDate(h.mtime)].filter(Boolean).join("  ·  ") }),
      el("div", { class: "row-btns" },
        el("button", { class: "btn light big", onclick: () => { if (heroFull.on) playTop(h.id); else playFrom(h.id, vids); } }, svg(ICON_PLAY), "Play"),
        el("button", { class: "btn big", onclick: () => play(vids.map((v) => v.id), true) }, svg(ICON_SHUFFLE), `Shuffle all ${vids.length}`),
        el("button", { class: "btn ghost big", title: "Another pick", onclick: () => { const full = heroFull.on; state.heroId = null; render(); if (full) heroFull.open(true); } }, "↻")))));
  main.append(hero);
  heroFull.attach(hero, h.id);
  if (!player.open) heroPreview.start(heroBg, h.id, 0.1);

  const recent = [...vids].sort((a, b) => b.mtime - a.mtime);
  const cont = vids.filter((v) => v.pos > 0 && !v.watched).sort((a, b) => b.last - a.last);
  addRow(row("Continue watching", cont, ts));
  addRow(row("Recently added", recent, ts));

  const groups = new Map();
  for (const v of vids) { const k = v.group; if (!groups.has(k)) groups.set(k, []); groups.get(k).push(v); }
  const names = [...groups.keys()].sort((a, b) => a.localeCompare(b, undefined, { sensitivity: "base", numeric: true }));
  for (const g of names) addRow(row(g, groups.get(g), ts, () => setQuery(g)));

  // Shuffled once per visit, so the row is still the same when you come back to it.
  for (const v of vids) if (!state.dice.has(v.id)) state.dice.set(v.id, Math.random());
  const rediscover = [...vids].sort((a, b) => state.dice.get(a.id) - state.dice.get(b.id));
  addRow(row("Rediscover", rediscover, ts));
}

function renderResults(ts) {
  const res = state.videos.filter((v) => matches(v, ts));
  state.shown = res;
  $("#count").textContent = String(res.length);
  if (!res.length) {
    main.append(el("div", { class: "noresults", text: `Nothing matches “${q.value.trim()}”.` }));
    return;
  }
  main.append(el("div", { class: "grid-head" },
    el("h2", { text: `${res.length} result${res.length === 1 ? "" : "s"}` }),
    el("div", { class: "spacer" }),
    el("button", { class: "btn light", onclick: () => play(res.map((v) => v.id), false) }, svg(ICON_PLAY), "Play all"),
    el("button", { class: "btn", onclick: () => play(res.map((v) => v.id), true) }, svg(ICON_SHUFFLE), "Shuffle")));
  const grid = el("div", { class: "grid" }, res.slice(0, state.gridLimit).map((v) => card(v, ts, res)));
  main.append(grid);
  if (res.length > state.gridLimit) {
    main.append(el("button", { class: "btn more", text: `Show ${Math.min(GRID_PAGE, res.length - state.gridLimit)} more`,
      onclick: () => { state.gridLimit += GRID_PAGE; render(); } }));
  }
  const first = $(".card", grid); if (first) select(first, false);
}

function renderEmpty() {
  main.append(el("div", { class: "empty" },
    el("div", { class: "big-icon" }, svg(ICON_FOLDER)),
    el("h1", { text: "Add your video folders" }),
    el("p", { text: "Point Home Reels at one or more folders, like your Home Videos folder. Everything stays on this computer: nothing is uploaded and nothing leaves 127.0.0.1." }),
    el("button", { class: "btn primary big", onclick: () => openLibrary() }, "Add a folder…")));
}

// ---------------------------------------------------------------- actions
function play(ids, shuffle = false) {
  if (!ids.length) return;
  ids = [...ids];
  if (shuffle) for (let i = ids.length - 1; i > 0; i--) { const j = Math.floor(Math.random() * (i + 1)); [ids[i], ids[j]] = [ids[j], ids[i]]; }
  quiet();
  trail.open(ids[0]);
  player.play(ids, 0);
  if (shuffle) toast(`Shuffling ${ids.length}`);
}
// Start at one title and carry on through the list it was shown in: all the
// search results, or the row it was picked from.
function playFrom(id, list) {
  quiet();
  trail.open(id);
  player.play(list.map((v) => v.id), Math.max(0, list.findIndex((v) => v.id === id)));
}
// The top video, in full screen, carried over from the page. t: from this moment,
// or from where it was left.
function playTop(id, t = null) {
  const vids = state.videos;
  previewer.stop();
  trail.open(id);
  player.glide.enter(t != null);
  player.play(vids.map((v) => v.id), vids.findIndex((v) => v.id === id), { start: t, full: true });
}
// Whatever was playing on the page stops when the player opens.
function quiet() { previewer.stop(); heroPreview.stop(); heroFull.reset(); }
// The player is about to glide back to the page: bring it up to date, and find where
// this video is on it. That's the top video if it's the one, or else its poster.
async function landing(id, t) {
  const view = pageView();
  await load();
  restoreView(view);
  const { hero, bg } = heroFull, r = hero && hero.getBoundingClientRect();
  if (hero && heroFull.id === id && r.bottom > r.height / 2) {
    heroPreview.start(bg, id, 0, t);
    const ready = (async () => {
      while (heroPreview.target === bg && heroPreview.time == null) await sleep(20);
      // Hidden behind the player until it lands, so there's time to line it up.
      const { v, engine } = heroPreview, now = player.v.currentTime + 0.08;
      if (Math.abs(v.currentTime - now) > 0.1 && (engine.mode === "direct" || engine.inBuffer(now))) {
        const there = waitEvent(v, "seeked");
        v.currentTime = now;
        await there;
      }
    })();
    return { rect: r, radius: 0, ready };
  }
  const c = cardInSight(id);
  if (!c) return null;
  select(c, true, false);
  return { rect: $(".thumb", c).getBoundingClientRect(), radius: 8, ready: null };
}
async function toggleWatched(id) {
  const v = state.byId.get(id); if (!v) return;
  await api("/api/mark", { id, watched: !v.watched });
  toast(v.watched ? "Marked unwatched" : "Marked watched");
  await refresh(id);
}
async function refresh(selectId) {
  const view = pageView();
  await load();
  restoreView(view);
  if (!selectId) return;
  const c = cardInSight(selectId) || cardsInSight()[0];
  if (c) select(c, true, false);
}
// The same title can be in several rows. Take the one in sight, so the page stays put.
function cardInSight(id) { return cardsInSight().find((c) => c.dataset.id === id); }
function cardsInSight() {
  return [...document.querySelectorAll(".card")].filter((c) => {
    const r = c.getBoundingClientRect();
    return r.top >= 0 && r.left >= 0 && r.bottom <= innerHeight && r.right <= innerWidth;
  });
}
// Where the page and each row are scrolled to, to put them back after a redraw.
function pageView() {
  const rows = [...document.querySelectorAll(".row")].map((r) => [$("h2", r).textContent, $(".strip", r).scrollLeft]);
  return { y: window.scrollY, rows: new Map(rows), grid: state.gridLimit };
}
function restoreView(view) {
  for (const r of document.querySelectorAll(".row")) $(".strip", r).scrollLeft = view.rows.get($("h2", r).textContent) || 0;
  window.scrollTo(0, view.y);
}
async function revealId(id) { try { await api("/api/reveal", { id }); } catch (e) { toast(e.message, true); } }

function setQuery(s) { q.value = s; onSearch(); q.focus(); window.scrollTo(0, 0); }
let searchRaf;
function onSearch() {
  trail.searched(q.value);
  state.gridLimit = GRID_PAGE;
  cancelAnimationFrame(searchRaf);
  searchRaf = requestAnimationFrame(render);
}

// ---------------------------------------------------------------- selection & keys
let selected = null;
function select(c, focus = true, scroll = true) {
  if (selected) selected.classList.remove("sel");
  selected = c;
  if (!c) return;
  c.classList.add("sel");
  if (focus) c.focus({ preventScroll: true });
  if (scroll) c.scrollIntoView({ block: "nearest", inline: "nearest", behavior: "smooth" });
}
function move(dir) {
  const cards = [...document.querySelectorAll(".card")];
  if (!cards.length) return;
  if (!selected || !document.body.contains(selected)) return select(cards[0]);
  const a = selected.getBoundingClientRect(), ax = a.left + a.width / 2, ay = a.top + a.height / 2;
  let best = null, bestScore = Infinity;
  for (const c of cards) {
    if (c === selected) continue;
    const b = c.getBoundingClientRect(), bx = b.left + b.width / 2, by = b.top + b.height / 2;
    const dx = bx - ax, dy = by - ay;
    const ok = { left: dx < -5 && Math.abs(dy) < a.height / 2, right: dx > 5 && Math.abs(dy) < a.height / 2,
                 up: dy < -10, down: dy > 10 }[dir];
    if (!ok) continue;
    const score = dir === "left" || dir === "right" ? Math.abs(dx) : Math.abs(dy) * 4 + Math.abs(dx);
    if (score < bestScore) { bestScore = score; best = c; }
  }
  if (best) select(best);
}

function showKeys() {
  $("#keysDlg").showModal();
  if (player.open) $("#keysPlaying").scrollIntoView(); else $("#keysDlg").scrollTop = 0;
}
document.addEventListener("keydown", (e) => {
  if (document.querySelector("dialog[open]")) {
    if (e.key === "?" && $("#keysDlg").open) { e.preventDefault(); $("#keysDlg").close(); }
    return;
  }
  if (player.open) { player.key(e); return; }
  if (heroFull.key(e)) return;
  const inSearch = document.activeElement === q;
  const typing = inSearch || (document.activeElement && document.activeElement.tagName === "INPUT");
  if (e.key === "/" && !typing) { e.preventDefault(); q.focus(); q.select(); return; }
  if (e.key === "?" && !typing) { e.preventDefault(); showKeys(); return; }
  if (e.key === "Escape") { if (q.value) { setQuery(""); } else { q.blur(); } return; }
  if (e.key === "Enter") {
    e.preventDefault();
    if (e.shiftKey) return play(state.shown.map((v) => v.id), true);
    const c = selected && document.body.contains(selected) ? selected : $(".card");
    if (c) c.click();
    return;
  }
  const arrows = { ArrowLeft: "left", ArrowRight: "right", ArrowUp: "up", ArrowDown: "down" };
  if (arrows[e.key]) {
    if (inSearch && (e.key === "ArrowLeft" || e.key === "ArrowRight")) return; // let the caret move
    e.preventDefault(); if (inSearch) q.blur(); move(arrows[e.key]); return;
  }
  if (!typing && (e.key === "r" || e.key === "R") && selected && !e.metaKey && !e.ctrlKey) { revealId(selected.dataset.id); return; }
  if (!typing && (e.key === "w" || e.key === "W") && selected && !e.metaKey && !e.ctrlKey) { toggleWatched(selected.dataset.id); return; }
  // Start typing anywhere to search.
  if (!typing && e.key.length === 1 && !e.metaKey && !e.ctrlKey && !e.altKey) { q.focus(); }
});
q.addEventListener("input", onSearch);
$("#brand").addEventListener("click", () => { state.heroId = null; setQuery(""); q.blur(); });
$("#shuffleBtn").addEventListener("click", () => play(state.shown.map((v) => v.id), true));
$("#keysBtn").addEventListener("click", () => showKeys());

// ---------------------------------------------------------------- library dialog
function renderFolders() {
  const ul = $("#folderList");
  ul.replaceChildren();
  if (!state.folders.length) { ul.append(el("li", { class: "none", text: "No folders yet" })); return; }
  const counts = new Map();
  for (const v of state.videos) counts.set(v.root, (counts.get(v.root) || 0) + 1);
  for (const f of state.folders) {
    const n = counts.get(f) || 0;
    ul.append(el("li", {},
      el("span", { class: "path", title: f, text: "\u200E" + f + "\u200E" }),
      el("span", { class: "n", text: `${n} video${n === 1 ? "" : "s"}` }),
      el("button", { class: "btn ghost icon", title: "Remove from library (files are not touched)", text: "✕",
        onclick: async () => { await api("/api/folders/remove", { path: f }); await load(); renderFolders(); } })));
  }
}
function openLibrary() {
  renderFolders();
  const d = $("#libraryDlg"); if (!d.open) d.showModal();
  history.replaceState(null, "", location.pathname + location.search + "#library");
}
$("#libraryDlg").addEventListener("close", () => history.replaceState(null, "", location.pathname + location.search));
$("#libraryBtn").addEventListener("click", openLibrary);
async function addFolder(path) {
  try {
    const r = await api("/api/folders/add", path ? { path } : {});
    if (r.cancelled) return;
    $("#folderPath").value = "";
    await load(); renderFolders();
    toast("Folder added");
  } catch (e) { toast(e.message, true); }
}
$("#pickFolder").addEventListener("click", () => addFolder(""));
$("#addPath").addEventListener("click", () => { const p = $("#folderPath").value.trim(); if (p) addFolder(p); });
$("#folderPath").addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); $("#addPath").click(); } });
$("#rescan").addEventListener("click", async () => { const r = await api("/api/rescan", {}); await load(); renderFolders(); toast(`${r.count} videos`); });
async function turnOff() {
  stopped = true;
  previewer.stop(); heroPreview.stop(); player.close();
  if ($("#libraryDlg").open) $("#libraryDlg").close();
  await api("/api/quit", {}).catch(() => {});
  showStopped("Home Reels is off", "The server has stopped and nothing is running. Open Home Reels again whenever you want it back.");
}
function showStopped(title, text) {
  stopped = true;
  heroFull.detach();
  main.replaceChildren(el("div", { class: "empty" },
    el("div", { class: "big-icon" }, svg('<path d="M12 3v8M6.3 6.8a8 8 0 1 0 11.4 0" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"/>')),
    el("h1", { text: title }), el("p", { text })));
}
let stopped = false;
$("#quit").addEventListener("click", turnOff);
$("#powerBtn").addEventListener("click", turnOff);

// Let the server know this tab is open, and when it closes, so it can stop by
// itself about a minute after the last Home Reels tab is gone.
let missed = 0;
setInterval(async () => {
  if (stopped) return;
  try {
    const r = await fetch("/api/ping", { cache: "no-store" });
    if (r.status === 403) { location.reload(); return; } // restarted: pick up the new key
    missed = r.ok ? 0 : missed + 1;
  } catch (_) { missed++; }
  if (missed >= 2) showStopped("Home Reels has stopped", "It stops by itself when no tab is open, or when you turn it off. Open Home Reels again to start it.");
}, 30000);
window.addEventListener("pagehide", () => {
  if (!stopped) navigator.sendBeacon("/api/bye", new Blob(["{}"], { type: "application/json" }));
});

// ---------------------------------------------------------------- player
const previewer = new Previewer("preview", 350);
const heroPreview = new Previewer("hero", 1500);
const heroFull = new HeroFull({
  preview: heroPreview,
  open: playTop,
  poster: (id) => state.ffmpeg && `/thumb/${id}.jpg`,
  typing: () => document.activeElement === q,
  busy: () => player.open || !!document.querySelector("dialog[open]"),
});
let lastPlayed = null;
const player = new PlayerUI({
  videoById: (id) => state.byId.get(id),
  hasMpv: () => state.mpv,
  showKeys,
  search: (ts) => state.videos.filter((v) => matches(v, ts)),
  onProgress: (id, pos, dur) => { const v = state.byId.get(id); if (v) { v.pos = pos; lastPlayed = id; } },
  onOpen: (id) => trail.open(id),
  onMove: (id) => trail.moved(id),
  onLeave: () => trail.leaving(),
  back: () => trail.back(),
  onClose: (settled) => {
    if (!settled) refresh(lastPlayed || player.id);
    else if (heroFull.hero && !heroPreview.target) heroPreview.start(heroFull.bg, heroFull.id, 0.1);
  },
  glide: { preview: heroPreview, hold: () => heroFull.hold(), release: quiet, landing },
});
const trail = new Trail({
  player,
  name: (id) => (state.byId.get(id) || {}).name,
  known: (id) => state.byId.has(id),
  stopped: () => stopped,
  gone: () => toast("That video isn't in your library any more", true),
  quiet,
  page: pageView,
  showPage(query, view) {
    if (q.value.trim() === query.trim()) return;
    q.value = query;
    state.gridLimit = view ? view.grid : GRID_PAGE;
    cancelAnimationFrame(searchRaf);
    render();
    if (view) restoreView(view); else window.scrollTo(0, 0);
  },
  // From its address alone, after a reload or a bookmark: carry on through the search
  // it was found with, or else its folder.
  playFresh(id) {
    const v = state.byId.get(id), ts = terms();
    const found = ts.length ? state.videos.filter((x) => matches(x, ts)) : [];
    const list = found.includes(v) ? found : state.videos.filter((x) => x.group === v.group);
    player.play(list.map((x) => x.id), list.indexOf(v));
  },
});
document.addEventListener("visibilitychange", () => { 
  if (heroFull.on) { if (document.hidden) heroPreview.v.pause(); else heroPreview.v.play().catch(() => {}); } // carry on where it was
  else if (document.hidden) { previewer.stop(); heroPreview.stop(); }
});

// ---------------------------------------------------------------- load
async function load() {
  const d = await api("/api/library");
  state.folders = d.folders; state.mpv = d.mpv; state.ffmpeg = d.ffmpeg; state.scanning = d.scanning;
  state.platform = d.platform; state.install = d.install;
  state.videos = d.videos.map((v) => ({ ...v, _hay: v.rel.toLowerCase(), _folder: words(v.group).join(" ") }));
  state.byId = new Map(state.videos.map((v) => [v.id, v]));
  render();
  return d;
}

(async function init() {
  const params = new URLSearchParams(location.search);
  if (params.get("q")) q.value = params.get("q");
  let d;
  try { d = await load(); } catch (e) { toast("Can't reach the Home Reels server", true); return; }
  trail.arrive(true);
  openHash();
  // Durations are filled in by the server in the background; patch them in
  // place so nothing on screen jumps.
  for (let i = 0; i < 8 && d.videos.some((v) => !v.duration); i++) {
    await new Promise((r) => setTimeout(r, 2000));
    d = await api("/api/library");
    for (const nv of d.videos) {
      const v = state.byId.get(nv.id);
      if (!v || v.duration || !nv.duration) continue;
      v.duration = nv.duration;
      for (const c of document.querySelectorAll(`.card[data-id="${v.id}"] .thumb`)) {
        if (!c.querySelector(".dur")) c.append(el("span", { class: "dur", text: fmtDur(v.duration) }));
      }
    }
  }
})();
// Taken off the address once used, so going back doesn't open it again.
function openHash() {
  if (location.hash === "#library") openLibrary();
  else if (location.hash === "#keys" && !$("#keysDlg").open) showKeys();
  if (location.hash) history.replaceState(history.state, "", location.pathname + location.search);
}
window.addEventListener("hashchange", openHash);
