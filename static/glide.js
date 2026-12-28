"use strict";
// Moving between the page and the player without a cut.
// In: the top video keeps playing on screen while the player gets to the very same
// moment behind it, then the player fades in over it.
// Out: scroll down in a video. It shrinks a little as you pull and eases back if you
// stop. Pull far enough and it glides to its place on the page, still playing.
// Scroll up to go further in: full screen.

const GLIDE_PULL = 250;  // how far to scroll down before the video lets go, in pixels
const GLIDE_MS = 420;    // the same pace as the top video's growing and shrinking

const within = (ms, promise) => Promise.race([Promise.resolve(promise).catch(() => {}), sleep(ms)]);

class Glide {
  constructor(player) {
    this.p = player;
    this.v = player.v;
    this.app = player.api.glide; // { hold(), release(), preview, landing(id, t), landed() }
    this.phase = null;           // "in", "out" or null
    this.turn = 0;               // changes when a move is cut short
    this.sum = 0; this.last = 0; this.timer = null;
    this.rise = { last: 0, sum: 0, done: false };
    this.offered = 0;            // until when a click means full screen
  }

  // ---- in ----------------------------------------------------------------
  // match: the player starts at the moment on screen, so line the two up exactly.
  enter(match) {
    this.stop();
    this.phase = "in"; this.match = match;
    this.v.play().catch(() => {}); // while it's still the click: Safari then allows sound later
    this.p.root.classList.add("arriving", "idle");
    this.p.similar.tuck();
    this.app.hold();
    this.grown = sleep(GLIDE_MS + 40);
  }

  // The player has its video, and would start it now.
  async meet() {
    const turn = this.turn, gone = () => turn !== this.turn, { v } = this, h = this.app.preview.v, engine = this.p.engine;
    const until = async (ms, test) => {
      const end = performance.now() + ms;
      while (!gone() && performance.now() < end) { if (test()) return true; await sleep(8); }
      return false;
    };
    await Promise.all([this.grown, within(1500, this.p.goingFull)]);
    await until(5000, () => v.readyState >= 2);
    if (this.match && !h.paused && h.currentTime > 0) {
      // Wait a little ahead of it, and set off as it passes.
      for (let lead = 0.3; lead < 1; lead += 0.3) {
        const t = h.currentTime + lead;
        if (t > this.p.duration - 0.5) break;
        if (!(await until(1500, () => engine.mode === "direct" || engine.inBuffer(t)))) break;
        if (gone()) return;
        v.currentTime = t;
        await until(1500, () => !v.seeking && v.readyState >= 2);
        if (h.currentTime < t) { await until(1000, () => h.currentTime >= t - 0.07 || h.paused); break; }
      }
    }
    if (gone()) return;
    const playing = waitEvent(v, "playing");
    v.play().catch(() => {});
    await within(1000, playing);
    if (!gone()) this.arrive();
  }
  async arrive() {
    const turn = this.turn;
    this.p.root.classList.add("showing");
    await sleep(320);
    if (turn === this.turn) this.stop();
  }

  // ---- out ---------------------------------------------------------------
  wheel(e) {
    if (this.phase || e.ctrlKey || Math.abs(e.deltaX) >= Math.abs(e.deltaY)) return;
    const now = performance.now(), gap = now - this.last;
    const dy = e.deltaY * [1, 20, innerHeight][e.deltaMode];
    if (dy < 0) {
      this.up(-dy, now);
      return;
    }
    if (!dy) return;
    this.last = now;
    this.sum += gap > 60 ? Math.max(dy, 60) : dy; // one click of a mouse wheel can be a few pixels
    if (this.sum >= GLIDE_PULL) { this.leave(); return; }
    this.v.style.transition = "transform .12s ease-out";
    this.v.style.transform = `scale(${(1 - 0.14 * (this.sum / GLIDE_PULL)).toFixed(4)})`;
    clearTimeout(this.timer);
    this.timer = setTimeout(() => this.ease(), 450);
  }
  // Once per scroll. Changing your mind about leaving isn't asking for this, and nor is
  // what's left of a scroll that began on the page.
  up(dy, now) {
    const r = this.rise, gap = now - r.last;
    r.last = now;
    if (gap > 180) { r.done = false; if (gap > 1200) r.sum = 0; }
    if (this.sum || now - this.p.shownAt < 600) { if (this.sum) this.ease(); r.done = true; r.sum = 0; }
    if (r.done || document.fullscreenElement) return;
    r.sum += gap > 60 ? Math.max(dy, 20) : dy;
    if (r.sum < 40) return;
    r.done = true; r.sum = 0;
    this.further();
  }
  // Browsers only allow full screen soon after a click or a key. When it's been longer,
  // fill the window, as the top video does, and let the next click do the rest.
  async further() {
    const { p } = this;
    p.root.classList.add("widening");
    setTimeout(() => p.root.classList.remove("widening"), GLIDE_MS + 50);
    if (p.similar.on) p.similar.tuck();
    if (await this.full() || !p.open || this.phase || !document.documentElement.requestFullscreen) return;
    this.offered = performance.now() + 3000;
    p.osd("Click for full screen", 3000);
  }
  async full() {
    this.offered = 0;
    try { await document.documentElement.requestFullscreen(); return true; } catch (_) { return false; }
  }
  // Returns true if the click was for full screen.
  click() {
    if (performance.now() > this.offered) return false;
    this.p.shownAt = performance.now(); // a double click is still one ask
    this.p.osd("");
    this.full();
    return true;
  }

  ease() {
    clearTimeout(this.timer);
    this.sum = 0;
    this.v.style.transition = "transform .3s cubic-bezier(.3, .7, .2, 1)";
    this.v.style.transform = "";
  }

  async leave() {
    if (this.phase || !this.p.open) return;
    clearTimeout(this.timer);
    this.phase = "out"; this.sum = 0;
    const turn = ++this.turn, { p, v } = this, root = p.root;
    root.classList.add("leaving");
    p.search.hide();
    if (document.fullscreenElement) { await within(1200, document.exitFullscreen()); await sleep(60); }
    await within(500, p.saveNow());
    if (turn !== this.turn) return;
    // The page is brought up to date behind the player, and says where this video sits in it.
    let to = null;
    try { to = await this.app.landing(p.id, v.currentTime + 0.5); } catch (_) { /* just fade */ }
    if (turn !== this.turn) return;

    const from = this.picture();
    this.volume = v.volume;
    const box = (r, radius = 0) => Object.assign(v.style, { left: `${r.left}px`, top: `${r.top}px`,
      width: `${r.width}px`, height: `${r.height}px`, borderRadius: `${radius}px` });
    Object.assign(v.style, { transition: "none", transform: "none", objectFit: "cover" });
    box(from);
    v.getBoundingClientRect();
    const ease = `${GLIDE_MS}ms cubic-bezier(.3, .7, .2, 1)`;
    v.style.transition = ["left", "top", "width", "height", "border-radius"].map((k) => `${k} ${ease}`).join() + ", opacity .22s";
    root.classList.add("clear");
    if (to) box(to.rect, to.radius);
    else {
      box({ left: from.left + from.width * 0.2, top: from.top + from.height * 0.2, width: from.width * 0.6, height: from.height * 0.6 });
      v.style.opacity = "0";
    }
    for (let i = 1; i <= 10; i++) {
      await sleep(GLIDE_MS / 10);
      if (turn !== this.turn) return;
      v.volume = this.volume * (1 - i / 10);
    }
    if (to) {
      await within(800, to.ready);
      if (turn !== this.turn) return;
      v.style.opacity = "0";
      await sleep(230);
      if (turn !== this.turn) return;
    }
    p.close(false, true);
    // What's left of the same scroll would run the page down as soon as it's back.
    let last = performance.now();
    const more = () => { last = performance.now(); }, end = last + 1500;
    window.addEventListener("wheel", more, { passive: true });
    document.body.classList.add("settling");
    while (performance.now() < Math.min(end, last + 200)) await sleep(20);
    document.body.classList.remove("settling");
    window.removeEventListener("wheel", more);
  }
  // Where the picture itself is, without the black around it.
  picture() {
    const b = this.v.getBoundingClientRect(), a = this.v.videoWidth / this.v.videoHeight || b.width / b.height;
    const width = Math.min(b.width, b.height * a), height = width / a;
    return { left: b.left + (b.width - width) / 2, top: b.top + (b.height - height) / 2, width, height };
  }

  // Finish at once, wherever it had got to.
  stop() {
    this.turn++;
    clearTimeout(this.timer);
    if (this.phase === "in") this.app.release();
    if (this.volume != null) { this.v.volume = this.volume; this.volume = null; }
    this.phase = null; this.sum = 0; this.offered = 0;
    this.p.root.classList.remove("arriving", "showing", "leaving", "clear");
    for (const k of ["left", "top", "width", "height", "borderRadius", "objectFit", "transition", "transform", "opacity"]) this.v.style[k] = "";
  }
}
