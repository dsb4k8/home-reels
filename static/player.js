"use strict";
// Home Reels playback: an in-page player with mpv's keys, and hover previews.
// Files the browser can read are played as they are. Anything else is streamed
// from the local server (repackaged or transcoded by ffmpeg) through Media
// Source Extensions, placed on the real timeline so seeking works normally.

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const waitEvent = (target, name) => new Promise((r) => target.addEventListener(name, r, { once: true }));
const probeCache = new Map();
async function probe(id) {
  if (!probeCache.has(id)) {
    const p = fetch(`/api/probe/${id}`).then((r) => { if (!r.ok) throw new Error("probe failed"); return r.json(); });
    probeCache.set(id, p);
    p.catch(() => probeCache.delete(id));
  }
  return probeCache.get(id);
}
const MSE = window.MediaSource || window.ManagedMediaSource;

class Engine {
  constructor(video, slot) {
    this.v = video; this.slot = slot;
    this.gen = 0; this.info = null; this.mode = null; this.deint = false; this.preview = false; this.silent = false;
    this.ms = null; this.sb = null; this.ctrl = null; this.url = null; this.ended = false;
  }

  // mode: "direct" (the file itself) | "copy" (same video, new wrapper) | "transcode"
  pickMode(info, deint) {
    if (!deint && info.direct && this.v.canPlayType(info.direct)) return "direct";
    if (!MSE) return "direct";
    if (!deint && info.copy && MSE.isTypeSupported(this.mime(info, "copy"))) return "copy";
    return "transcode";
  }
  mime(info, mode) {
    const v = mode === "copy" ? info.copy : "avc1.640033";
    const audio = info.acodec && !this.preview && !this.silent;
    return `video/mp4; codecs="${v}${audio ? ", mp4a.40.2" : ""}"`;
  }

  async load(info, { start = 0, deint = false, preview = false, silent = false } = {}) {
    this.stop();
    const gen = this.gen;
    this.info = info; this.deint = deint; this.preview = preview; this.silent = silent;
    this.mode = this.pickMode(info, deint);
    if (this.mode === "direct") {
      this.v.src = `/media/${info.id}`;
      if (start > 0) {
        await waitEvent(this.v, "loadedmetadata");
        if (gen !== this.gen) return;
        this.v.currentTime = start;
      }
      return;
    }
    const ms = new MSE();
    this.ms = ms;
    this.url = URL.createObjectURL(ms);
    if (window.ManagedMediaSource && ms instanceof window.ManagedMediaSource) this.v.disableRemotePlayback = true;
    this.v.src = this.url;
    await waitEvent(ms, "sourceopen");
    if (gen !== this.gen) return;
    if (info.duration) ms.duration = info.duration;
    this.sb = ms.addSourceBuffer(this.mime(info, this.mode));
    this.sb.mode = "segments";
    this.v.currentTime = start;
    this.pump(start, gen);
  }

  stop() {
    this.gen++;
    if (this.ctrl) { this.ctrl.abort(); this.ctrl = null; }
    this.v.removeAttribute("src");
    try { this.v.load(); } catch (_) { /* ignore */ }
    if (this.url) { URL.revokeObjectURL(this.url); this.url = null; }
    this.ms = null; this.sb = null; this.ended = false;
  }

  get duration() { return (this.info && this.info.duration) || this.v.duration || 0; }

  inBuffer(t) {
    const b = this.v.buffered;
    for (let i = 0; i < b.length; i++) if (t >= b.start(i) - 0.05 && t <= b.end(i) - 0.15) return true;
    return false;
  }
  ahead() {
    const b = this.v.buffered, t = this.v.currentTime;
    for (let i = 0; i < b.length; i++) if (t >= b.start(i) - 0.3 && t <= b.end(i)) return b.end(i) - t;
    return 0;
  }

  async seek(t) {
    t = Math.max(0, Math.min(t, Math.max(0, this.duration - 0.05)));
    if (this.mode === "direct" || !this.sb || this.inBuffer(t)) { this.v.currentTime = t; return; }
    // Outside what's loaded: restart the stream at the new spot.
    const gen = ++this.gen;
    if (this.ctrl) { this.ctrl.abort(); this.ctrl = null; }
    this.v.currentTime = t;
    await this.idle();
    if (gen !== this.gen) return;
    try { if (this.ms.readyState === "open") this.sb.abort(); } catch (_) { /* ignore */ }
    this.pump(t, gen);
  }

  // Converted video can begin a frame or two after the spot asked for, and some
  // browsers wait for ever at such a gap.
  stepIn(t) {
    const b = this.v.buffered, now = this.v.currentTime;
    if (Math.abs(now - t) > 0.01) return;
    for (let i = 0; i < b.length; i++) {
      if (b.end(i) <= now) continue;
      if (b.start(i) > now && b.start(i) - now < 0.5) this.v.currentTime = b.start(i) + 0.001;
      return;
    }
  }

  async idle() { while (this.sb && this.sb.updating) await waitEvent(this.sb, "updateend"); }

  async append(chunk, gen) {
    for (let attempt = 0; attempt < 4; attempt++) {
      await this.idle();
      if (gen !== this.gen || !this.sb) return;
      await this.evict(attempt ? 10 : 45);
      if (gen !== this.gen || !this.sb) return;
      try {
        this.sb.appendBuffer(chunk);
        await waitEvent(this.sb, "updateend");
        return;
      } catch (e) {
        if (e.name !== "QuotaExceededError") throw e;
      }
    }
  }

  // Keep memory in check: drop what's well behind the playhead.
  async evict(keepBehind) {
    const b = this.v.buffered, t = this.v.currentTime;
    if (!b.length) return;
    const cut = t - keepBehind;
    if (b.start(0) < cut - 5) {
      await this.idle();
      try { this.sb.remove(0, cut); await waitEvent(this.sb, "updateend"); } catch (_) { /* ignore */ }
    }
    const last = b.length - 1;
    if (b.end(last) > t + 400 && b.start(last) > t + 60) {
      await this.idle();
      try { this.sb.remove(b.start(last), Infinity); await waitEvent(this.sb, "updateend"); } catch (_) { /* ignore */ }
    }
  }

  async pump(t, gen) {
    const ctrl = new AbortController();
    this.ctrl = ctrl;
    const q = new URLSearchParams({ t: t.toFixed(3), mode: this.mode, slot: this.slot });
    if (this.deint) q.set("deint", "1");
    if (this.preview) q.set("preview", "1");
    if (this.preview || this.silent) q.set("audio", "0");
    let res;
    try {
      res = await fetch(`/stream/${this.info.id}?${q}`, { signal: ctrl.signal });
      if (!res.ok) throw new Error(`stream ${res.status}`);
      const start = parseFloat(res.headers.get("X-Stream-Start") || t);
      await this.idle();
      if (gen !== this.gen) return;
      this.sb.timestampOffset = start;
      const reader = res.body.getReader();
      const limit = this.preview ? 15 : 60;
      for (;;) {
        while (this.ahead() > limit && gen === this.gen) await sleep(300);
        if (gen !== this.gen) { reader.cancel().catch(() => {}); return; }
        const { value, done } = await reader.read();
        if (done) break;
        await this.append(value, gen);
        if (gen === this.gen) this.stepIn(t);
      }
      if (gen === this.gen && !this.preview) {
        await this.idle();
        const b = this.v.buffered;
        if (b.length && b.end(b.length - 1) >= this.duration - 1.5 && this.ms.readyState === "open") {
          try { this.ms.endOfStream(); this.ended = true; } catch (_) { /* ignore */ }
        }
      }
    } catch (e) {
      if (e.name !== "AbortError" && gen === this.gen) this.v.dispatchEvent(new CustomEvent("streamerror", { detail: e }));
    }
  }
}

// ---------------------------------------------------------------- the player
const SPEED_STEP = 1.1;

class PlayerUI {
  constructor(api) {
    this.api = api; // { videoById(id), onOpen(id), onMove(id), onLeave(), onClose(), onProgress() }
    this.root = document.getElementById("player");
    this.v = this.root.querySelector("video");
    this.engine = new Engine(this.v, "player");
    this.queue = []; this.index = 0; this.info = null; this.deint = false;
    this.loopA = null; this.loopB = null; this.inLoop = false;
    this.looping = false; // the whole video, until it is switched off or the player closes
    this.detour = null; // the normal { queue, index } while the similar list is playing
    this.guest = false; // playing one left over from it
    this.speed = 1;
    this.lastSave = 0;
    this.hideTimer = null;
    this.$ = (s) => this.root.querySelector(s);
    this.cc = new Captions(this);
    this.similar = new SimilarBar(this);
    this.search = new PlayerSearch(this);
    this.glide = new Glide(this);
    this.bind();
  }

  get open() { return !this.root.hidden; }
  get id() { return this.queue[this.index]; }
  get duration() { return this.engine.duration; }

  // start: where to begin, instead of where it was left. full: go to full screen,
  // whatever was used last time.
  async play(ids, index = 0, { resume = true, start = null, full = false } = {}) {
    this.queue = ids; this.index = index; this.detour = null; this.guest = false;
    this.reveal(full);
    await this.loadCurrent(resume, start);
  }
  reveal(full = false) {
    if (!this.open) {
      this.root.hidden = false;
      this.shownAt = performance.now();
      document.body.classList.add("playing");
      // The whole page rather than the player alone, so the page can show through on the way in and out.
      const page = document.documentElement;
      this.goingFull = page.requestFullscreen && (full || localStorage.getItem("hs-fullscreen") === "1") ? page.requestFullscreen().catch(() => {}) : null;
    }
  }

  // Everything needed to come back to this video as it is now.
  snapshot() {
    const here = this.info && this.info.id === this.id && this.v.readyState > 0;
    return {
      queue: [...this.queue], index: this.index, detour: this.detour, guest: this.guest,
      t: this.switching ? this.switching.t : here ? this.v.currentTime : null,
      similar: this.similar.snapshot(),
    };
  }
  restore(s) {
    this.search.hide();
    this.queue = [...s.queue]; this.index = s.index; this.detour = s.detour; this.guest = s.guest;
    this.reveal();
    this.loadCurrent(true, s.t);
    this.similar.restore(s.similar);
  }

  // A pick from the sidebar slots in right after this one, so "previous" comes
  // back here and "next" carries on through the list.
  playNow(id) {
    if (id !== this.id) this.api.onOpen(id);
    this.slotIn(id);
  }
  slotIn(id) {
    if (this.detour) { this.index = this.queue.indexOf(id, 1); this.loadCurrent(); return; }
    this.queue = [...this.queue];
    this.guest = false;
    this.queue.splice(this.index + 1, 0, id);
    this.next(1);
  }

  // A pick from the search. While the similar list is playing, one that isn't in it
  // goes back to the normal list first.
  playFound(id) {
    this.api.onOpen(id);
    if (this.detour && !this.queue.includes(id, 1)) this.similar.setAuto(false);
    this.slotIn(id);
  }

  // Play the similar list after this video, instead of what was coming.
  startDetour(ids) {
    const id = this.id;
    if (this.guest) this.dropGuest(-1);
    this.detour = { queue: this.queue, index: this.index };
    this.queue = [id, ...ids]; this.index = 0;
    this.updateSpot();
  }
  // Back to the normal list. What's playing sits in it as a guest, after the video
  // the detour started from, so "next" is what it was going to be before.
  endDetour() {
    if (!this.detour) return;
    const { queue, index } = this.detour, id = this.id;
    this.detour = null;
    this.queue = [...queue]; this.index = index;
    if (id !== queue[index]) { this.queue.splice(++this.index, 0, id); this.guest = true; }
    this.updateSpot();
  }
  // Moving on from a guest takes it out again, so it doesn't turn up twice.
  dropGuest(d) {
    this.guest = false;
    this.queue.splice(this.index, 1);
    if (d < 0) this.index--;
    return this.index;
  }
  updateSpot() {
    const n = this.queue.length, v = this.api.videoById(this.id) || {};
    this.$(".p-sub").textContent = this.detour ? (this.index ? `Similar videos: ${this.index} of ${n - 1}` : "Similar videos up next")
      : n > 1 ? `${this.index + 1} of ${n}` : (v.group || "");
    this.$(".p-prev").disabled = this.index === 0;
    this.$(".p-next").disabled = this.index === n - 1 && !(this.detour && this.detour.index < this.detour.queue.length - 1);
  }

  async loadCurrent(resume = true, start = null) {
    const id = this.id;
    this.saveProgress(true);
    this.api.onMove(id);
    let info;
    const v = this.api.videoById(id) || {};
    this.$(".p-title").textContent = v.name || "";
    this.updateSpot();
    this.similar.load(id);
    try { info = await probe(id); } catch (_) { this.glide.stop(); this.osd("Couldn't read this file"); return; }
    if (id !== this.id || !this.open) return;
    this.info = info;
    this.$(".p-mpv").hidden = !this.api.hasMpv();
    this.clearAB();
    this.cc.load(null);
    let t = start ?? 0;
    const pos = v.pos ?? info.pos; // info is from the first time it was opened
    if (start == null && resume && pos > 15 && pos < info.duration * 0.95) t = pos;
    await this.engine.load(info, { start: t, deint: this.deint });
    this.v.playbackRate = this.speed;
    if (this.glide.phase === "in") this.glide.meet(); else this.v.play().catch(() => {});
    if (t > 0 && start == null) this.osd(`Resuming at ${fmtTime(t)}`);
    else if (info.interlaced && !this.deint) this.osd("Interlaced: press d to deinterlace");
    fetch("/api/progress", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ id, start: true }) });
    this.cc.load(id);
    this.updateBadges();
    this.poke();
  }

  // arrived: the browser's Back button already took us to the library
  // settled: the page behind is up to date and showing already
  close(arrived = false, settled = false) {
    if (!this.open) return;
    this.glide.stop();
    if (!arrived) this.api.onLeave();
    this.saveProgress(true);
    this.search.hide();
    this.cc.load(null);
    this.detour = null;
    this.looping = false; this.clearAB();
    this.similar.load(null);
    this.similar.untuck();
    this.engine.stop();
    if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
    this.root.hidden = true;
    this.root.classList.remove("idle");
    document.body.classList.remove("playing");
    this.api.onClose(settled);
  }

  // Save the spot and wait until it's stored.
  saveNow() {
    const pos = this.v.currentTime || 0, dur = this.duration;
    if (!this.info || !dur || pos < 1) return null;
    return fetch("/api/progress", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ id: this.info.id, pos, dur }) });
  }

  saveProgress(force = false) {
    if (!this.info || !this.id) return;
    const now = Date.now();
    if (!force && now - this.lastSave < 5000) return;
    this.lastSave = now;
    const pos = this.v.currentTime || 0, dur = this.duration;
    if (!dur || pos < 1) return;
    const body = JSON.stringify({ id: this.info.id, pos, dur });
    if (force && navigator.sendBeacon) navigator.sendBeacon("/api/progress", new Blob([body], { type: "application/json" }));
    else fetch("/api/progress", { method: "POST", headers: { "Content-Type": "application/json" }, body }).catch(() => {});
    this.api.onProgress(this.info.id, pos, dur);
  }

  // ---- mpv-style controls ------------------------------------------------
  osd(text, ms = 1400) {
    const o = this.$(".p-osd");
    o.textContent = text; o.classList.toggle("show", !!text);
    clearTimeout(this.osdTimer); this.osdTimer = setTimeout(() => o.classList.remove("show"), ms);
  }
  togglePause() { if (this.v.paused) { this.v.play().catch(() => {}); } else { this.v.pause(); } }
  seekBy(d) { const t = this.v.currentTime + d; this.engine.seek(t); this.osd(`${fmtTime(Math.max(0, t))} / ${fmtTime(this.duration)}`); }
  seekTo(t) { this.engine.seek(t); }
  frameStep(dir) {
    const fps = (this.info && this.info.fps) * (this.deint ? 2 : 1) || 30;
    this.v.pause();
    const k = Math.round(this.v.currentTime * fps);
    const t = Math.max(0, (k + dir) / fps + 0.0005);
    this.engine.seek(t);
    this.osd(dir > 0 ? "Frame ›" : "‹ Frame");
  }
  setSpeed(s) {
    this.speed = Math.min(16, Math.max(0.0625, Math.round(s * 1e4) / 1e4));
    this.v.playbackRate = this.speed;
    this.osd(`Speed: ${this.speed.toFixed(2)}`);
    this.updateBadges();
  }
  toggleMute() { this.v.muted = !this.v.muted; this.osd(`Mute: ${this.v.muted ? "yes" : "no"}`); this.updateBadges(); }
  volume(d) {
    this.v.muted = false;
    this.v.volume = Math.min(1, Math.max(0, Math.round((this.v.volume + d) * 100) / 100));
    localStorage.setItem("hs-volume", this.v.volume);
    this.osd(`Volume: ${Math.round(this.v.volume * 100)}%`);
    this.updateBadges();
  }
  async toggleDeint() {
    this.deint = !this.deint;
    // If a switch is already under way, keep its spot and pause state.
    const t = this.switching ? this.switching.t : this.v.currentTime;
    const paused = this.switching ? this.switching.paused : this.v.paused;
    const mine = (this.switching = { t, paused });
    this.osd(`Deinterlace: ${this.deint ? "yes" : "no"}`);
    await this.engine.load(this.info, { start: t, deint: this.deint });
    if (this.switching !== mine) return;
    this.switching = null;
    this.v.playbackRate = this.speed;
    if (!paused) this.v.play().catch(() => {});
    this.updateBadges();
  }
  next(d) {
    if (this.detour && this.index + d >= this.queue.length) this.similar.setAuto(false); // played them all: carry on as normal
    const i = this.index + d;
    if (i < 0 || i >= this.queue.length) { this.osd(d > 0 ? "End of list" : "Start of list"); return false; }
    this.index = this.guest ? this.dropGuest(d) : i;
    this.loadCurrent(); return true;
  }
  abLoop() {
    const t = this.v.currentTime;
    if (this.loopA == null) { this.loopA = t; this.osd(`A-B loop: A ${fmtTime(t)}`); }
    else if (this.loopB == null) {
      const a = Math.min(t, this.loopA), b = Math.max(t, this.loopA, a + 0.2);
      this.loopA = a; this.loopB = b; this.inLoop = true;
      this.osd(`A-B loop: ${fmtTime(a)} to ${fmtTime(b)}`);
      this.engine.seek(a);
      this.watchLoop();
    } else { this.clearAB(); this.osd("A-B loop cleared"); }
    this.drawLoop(); this.updateBadges();
  }
  clearAB() {
    this.loopA = this.loopB = null; this.inLoop = false;
    cancelAnimationFrame(this.loopFrame);
    this.drawLoop();
  }
  // Checked on every screen refresh, because timeupdate only comes about four times a second.
  watchLoop() {
    cancelAnimationFrame(this.loopFrame);
    this.loopFrame = requestAnimationFrame(() => { this.checkLoop(); if (this.loopB != null) this.watchLoop(); });
  }
  // Like mpv, only playing up to B loops. Seeking past it carries on from there.
  checkLoop() {
    if (this.inLoop && !this.v.seeking && !this.v.paused && this.v.currentTime >= this.loopB) this.engine.seek(this.loopA);
  }
  drawLoop() {
    const m = this.$(".p-ab"), a = this.loopA, dur = this.duration;
    m.hidden = a == null || !dur;
    if (m.hidden) return;
    m.style.left = `${(a / dur) * 100}%`;
    m.style.width = `${(((this.loopB ?? a) - a) / dur) * 100}%`;
  }
  toggleLoop() {
    this.looping = !this.looping;
    this.osd(`Loop video: ${this.looping ? "yes" : "no"}`);
    this.updateBadges();
  }
  // At the end of the video: go round again if a loop is on.
  again() {
    const ab = this.loopB != null && this.inLoop;
    if (!ab && !this.looping) return false;
    this.engine.seek(ab ? this.loopA : 0);
    this.v.play().catch(() => {});
    return true;
  }
  fullscreen() {
    if (document.fullscreenElement) { document.exitFullscreen().catch(() => {}); localStorage.setItem("hs-fullscreen", "0"); }
    else { document.documentElement.requestFullscreen().catch(() => {}); localStorage.setItem("hs-fullscreen", "1"); }
  }
  openInMpv() {
    const t = this.v.currentTime;
    this.v.pause();
    fetch("/api/mpv", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ id: this.id, start: t }) })
      .then((r) => r.json()).then((d) => this.osd(d.error || "Opened in mpv")).catch(() => {});
  }

  updateBadges() {
    const b = [];
    if (this.speed !== 1) b.push(`${this.speed.toFixed(2)}×`);
    if (this.loopB != null) b.push("A-B loop");
    if (this.looping) b.push("Looping");
    if (this.deint) b.push("Deinterlaced");
    if (this.engine.mode === "transcode") b.push("Live transcode");
    else if (this.engine.mode === "copy") b.push("Remuxed");
    this.$(".p-badges").textContent = b.join("  ·  ");
    this.$(".p-mute").classList.toggle("off", this.v.muted || this.v.volume === 0);
    this.$(".p-vol").value = this.v.muted ? 0 : this.v.volume;
  }

  poke() {
    if (this.glide.phase) return;
    this.root.classList.remove("idle");
    clearTimeout(this.hideTimer);
    this.hideTimer = setTimeout(() => { if (!this.v.paused && !this.dragging && !this.cc.asking && !this.search.open) this.root.classList.add("idle"); }, 2200);
  }

  drawBar() {
    const dur = this.duration || 1, t = this.v.currentTime;
    this.$(".p-fill").style.width = `${Math.min(100, (t / dur) * 100)}%`;
    this.$(".p-time").textContent = `${fmtTime(t)} / ${fmtTime(this.duration)}`;
    const b = this.v.buffered, buf = this.$(".p-buf");
    let s = 0, e = 0;
    for (let i = 0; i < b.length; i++) if (t >= b.start(i) - 0.5 && t <= b.end(i) + 0.5) { s = b.start(i); e = b.end(i); }
    e = Math.min(e, dur); s = Math.min(s, e);
    buf.style.left = `${(s / dur) * 100}%`; buf.style.width = `${((e - s) / dur) * 100}%`;
    this.$(".p-play").classList.toggle("paused", this.v.paused);
  }

  bind() {
    const v = this.v;
    const vol = parseFloat(localStorage.getItem("hs-volume"));
    if (!Number.isNaN(vol)) v.volume = vol;
    v.addEventListener("timeupdate", () => {
      this.drawBar(); this.saveProgress();
      this.checkLoop(); // for when the page is in the background and gets no screen refreshes
    });
    v.addEventListener("seeking", () => { this.inLoop = this.loopB != null && v.currentTime < this.loopB; });
    v.addEventListener("progress", () => this.drawBar());
    v.addEventListener("play", () => { this.drawBar(); this.poke(); });
    v.addEventListener("pause", () => { this.drawBar(); this.poke(); this.saveProgress(true); });
    v.addEventListener("waiting", () => this.root.classList.add("loading"));
    v.addEventListener("playing", () => this.root.classList.remove("loading"));
    v.addEventListener("seeked", () => { this.root.classList.remove("loading"); this.drawBar(); });
    v.addEventListener("ended", () => { this.saveProgress(true); if (!this.again() && !this.next(1)) this.close(); });
    v.addEventListener("streamerror", () => this.osd("Playback error: try d, or Open in mpv"));
    v.addEventListener("error", () => {
      // A file the browser claimed it could play but couldn't: fall back to the server.
      if (this.engine.mode === "direct" && this.info) {
        this.info = { ...this.info, direct: "" };
        this.engine.load(this.info, { start: this.v.currentTime || 0, deint: this.deint }).then(() => v.play().catch(() => {}));
      }
    });
    // The second half of a double click that opened the player isn't meant for it.
    const settled = () => performance.now() - this.shownAt > 500 && !this.glide.phase;
    v.addEventListener("click", () => { if (settled() && !this.glide.click()) this.togglePause(); });
    v.addEventListener("dblclick", () => { if (settled()) this.fullscreen(); });
    this.root.addEventListener("mousemove", () => this.poke());
    this.root.addEventListener("wheel", (e) => { e.preventDefault(); this.glide.wheel(e); }, { passive: false });

    const bar = this.$(".p-bar");
    const at = (e) => { const r = bar.getBoundingClientRect(); return Math.min(1, Math.max(0, (e.clientX - r.left) / r.width)) * this.duration; };
    bar.addEventListener("mousemove", (e) => {
      const tip = this.$(".p-tip"), r = bar.getBoundingClientRect();
      tip.textContent = fmtTime(at(e)); tip.style.left = `${e.clientX - r.left}px`;
    });
    bar.addEventListener("pointerdown", (e) => {
      this.dragging = true; bar.setPointerCapture(e.pointerId);
      this.$(".p-fill").style.width = `${(at(e) / this.duration) * 100}%`;
    });
    bar.addEventListener("pointermove", (e) => { if (this.dragging) this.$(".p-fill").style.width = `${(at(e) / this.duration) * 100}%`; });
    bar.addEventListener("pointerup", (e) => { this.dragging = false; this.seekTo(at(e)); });

    this.$(".p-play").addEventListener("click", () => this.togglePause());
    this.$(".p-prev").addEventListener("click", () => this.next(-1));
    this.$(".p-next").addEventListener("click", () => this.next(1));
    this.$(".p-close").addEventListener("click", () => this.close());
    this.$(".p-full").addEventListener("click", () => this.fullscreen());
    this.$(".p-mute").addEventListener("click", () => this.toggleMute());
    this.$(".p-vol").addEventListener("input", (e) => { v.muted = false; v.volume = +e.target.value; localStorage.setItem("hs-volume", v.volume); this.updateBadges(); });
    this.$(".p-mpv").addEventListener("click", () => this.openInMpv());
    window.addEventListener("pagehide", () => this.saveProgress(true));
  }

  // mpv's default bindings, as far as a browser allows.
  key(e) {
    if (!this.open) return false;
    const k = e.key, shift = e.shiftKey;
    if (this.glide.phase === "out") { e.preventDefault(); return true; } // already on its way back
    if ((e.metaKey || e.ctrlKey) && !e.altKey && !shift && k.toLowerCase() === "f") { e.preventDefault(); this.search.show(); return true; }
    if (this.search.open) { this.search.key(e); return true; }
    // A sidebar title reached with Tab: Enter and space press it.
    if ((k === "Enter" || k === " ") && document.activeElement && document.activeElement.closest(".p-side")) return false;
    const map = {
      " ": () => this.togglePause(), p: () => this.togglePause(),
      ArrowRight: () => this.seekBy(shift ? 1 : 5), ArrowLeft: () => this.seekBy(shift ? -1 : -5),
      ArrowUp: () => this.seekBy(shift ? 5 : 60), ArrowDown: () => this.seekBy(shift ? -5 : -60),
      ".": () => this.frameStep(1), ",": () => this.frameStep(-1),
      "[": () => this.setSpeed(this.speed / SPEED_STEP), "]": () => this.setSpeed(this.speed * SPEED_STEP),
      "{": () => this.setSpeed(this.speed / 2), "}": () => this.setSpeed(this.speed * 2),
      Backspace: () => this.setSpeed(1),
      m: () => this.toggleMute(), M: () => this.toggleMute(),
      9: () => this.volume(-0.02), 0: () => this.volume(0.02), "/": () => this.volume(-0.02), "*": () => this.volume(0.02),
      d: () => this.toggleDeint(), D: () => this.toggleDeint(),
      v: () => this.cc.toggle(), j: () => this.cc.nextMode(), c: () => this.cc.nextStyle(),
      a: () => this.similar.setAuto(!this.similar.auto), A: () => this.similar.setAuto(!this.similar.auto),
      s: () => this.similar.toggle(), S: () => this.similar.toggle(),
      f: () => this.fullscreen(), F: () => this.fullscreen(),
      ">": () => this.next(1), "<": () => this.next(-1), Enter: () => this.next(1),
      l: () => this.abLoop(), L: () => this.toggleLoop(),
      "?": () => this.api.showKeys(),
      o: () => this.osd(`${fmtTime(this.v.currentTime)} / ${fmtTime(this.duration)}  (${Math.round((this.v.currentTime / (this.duration || 1)) * 100)}%)`),
      b: () => this.api.back(), B: () => this.api.back(),
      q: () => this.close(), Q: () => this.close(),
      Escape: () => { if (document.fullscreenElement) document.exitFullscreen(); else this.close(); },
    };
    const fn = map[k];
    if (!fn || e.metaKey || e.ctrlKey || e.altKey) return false;
    e.preventDefault();
    if (this.glide.phase === "in") { this.glide.stop(); this.v.play().catch(() => {}); }
    fn();
    this.poke();
    return true;
  }
}

// ---------------------------------------------------------------- previews
// One muted video at a time follows your mouse over the posters.
class Previewer {
  constructor(slot = "preview", delay = 350) {
    this.slot = slot; this.delay = delay;
    this.target = null; this.timer = null; this.begin = null;
    this.next = null; // the full-quality one, while it's getting ready
    Object.assign(this, this.make());
  }
  make() {
    const v = document.createElement("video");
    v.muted = true; v.playsInline = true; v.loop = false;
    v.className = "preview";
    v.addEventListener("playing", () => v.classList.add("on"));
    return { v, engine: new Engine(v, this.slot) };
  }
  // at: start from this moment, and right away.
  start(host, id, frac = 0.2, at = null) {
    if (this.target === host) return;
    this.stop();
    this.target = host;
    this.begin = async () => {
      clearTimeout(this.timer);
      this.begin = null;
      let info;
      try { info = await probe(id); } catch (_) { return; }
      if (this.target !== host || !info.duration) return;
      host.append(this.v);
      await this.engine.load(info, { start: at ?? info.duration * frac, preview: true });
      if (this.target !== host) return;
      this.v.play().catch(() => {});
      if (this.sharp) this.sharpen();
    };
    if (at == null) this.timer = setTimeout(this.begin, this.delay); else this.begin();
  }
  // Shown large and for longer: a streamed preview is small and stops after 40 seconds,
  // so swap in the whole video at full quality, still without sound, once it's playing.
  async sharpen() {
    this.sharp = true;
    if (this.begin) { this.begin(); return; }
    this.v.onended = () => { this.engine.seek(0); this.v.play().catch(() => {}); };
    const { info, mode } = this.engine, host = this.target;
    if (!host || !info || mode === "direct" || !this.engine.preview || this.next) return;
    const old = { v: this.v, engine: this.engine }, next = this.make();
    this.next = next;
    host.append(next.v);
    const ready = waitEvent(next.v, "canplay");
    await next.engine.load(info, { start: old.v.currentTime, silent: true });
    await ready;
    if (this.next !== next) return;
    if (next.engine.inBuffer(old.v.currentTime)) next.v.currentTime = old.v.currentTime;
    next.v.play().catch(() => {});
    await waitEvent(next.v, "playing");
    if (this.next !== next) return;
    this.next = null;
    Object.assign(this, next);
    this.v.onended = old.v.onended;
    setTimeout(() => { old.engine.stop(); old.v.remove(); }, 300); // after the fade
  }
  // The moment on screen, or null if nothing is playing yet.
  get time() { return this.v.classList.contains("on") ? this.v.currentTime : null; }
  stop() {
    clearTimeout(this.timer);
    this.target = null; this.begin = null; this.sharp = false;
    if (this.next) { this.next.engine.stop(); this.next.v.remove(); this.next = null; }
    this.v.classList.remove("on");
    this.v.onended = null;
    this.engine.stop();
    this.v.remove();
  }
}

function fmtTime(s) {
  s = Math.max(0, Math.floor(s || 0));
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), x = s % 60;
  return h ? `${h}:${String(m).padStart(2, "0")}:${String(x).padStart(2, "0")}` : `${m}:${String(x).padStart(2, "0")}`;
}
