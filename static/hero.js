"use strict";
// The top video, filling the window. Scroll up when the page is already at its top and
// it grows over everything, still muted. Scroll down or press Esc and it shrinks back.
// A click, at either size, opens it in the player in full screen.
// The top bar stays while the mouse is moving, and fades with the title when it rests.

const HERO_PULL = 40;     // how far to scroll before it opens or closes, in pixels
const HERO_REST = 2500;   // ms without moving the mouse before the titles fade
const HERO_FRESH = 180;   // ms of quiet that make the next scroll a new one
const HERO_ARRIVE = 350;  // ms after reaching the top before a new scroll counts
const HERO_INSIST = 300;  // pixels of steady scrolling at the top that count anyway

class HeroFull {
  constructor(app) {
    this.app = app;        // { preview, poster(id), open(id, t), typing(), busy() }
    this.on = false;
    this.hero = this.stage = this.bg = this.id = null;
    this.pull = { last: 0, size: 0, falling: 0, armed: false, sum: 0, extra: 0 };
    this.bar = document.querySelector(".topbar");
    this.arrived = -Infinity; // when the page last came back to its top
    // These only watch, so they never slow the page's own scrolling.
    window.addEventListener("wheel", (e) => this.wheel(e), { passive: true });
    window.addEventListener("scroll", () => {
      if (window.scrollY > 0) this.arrived = null; else this.arrived ??= performance.now();
    }, { passive: true });
    window.addEventListener("mousemove", (e) => {
      // Browsers also report a move when the page changes under a still mouse.
      if (e.clientX === this.x && e.clientY === this.y) return;
      this.x = e.clientX; this.y = e.clientY;
      if (this.on) this.wake();
    });
    window.addEventListener("resize", () => this.fit());
    // Tabbing to something behind it: get out of the way.
    document.addEventListener("focusin", (e) => { if (this.on && e.target.closest("#main") && !this.hero.contains(e.target)) this.close(); });
  }

  // A newly drawn top video.
  attach(hero, id) {
    this.hero = hero; this.id = id;
    this.stage = hero.querySelector(".hero-stage");
    this.bg = hero.querySelector(".hero-bg");
    this.stage.addEventListener("click", (e) => { if (!e.target.closest("button")) this.play(); });
    this.bg.addEventListener("loadedmetadata", () => this.fit(), true);
    // The poster has the video's shape, and is there first.
    this.shape = 0;
    const poster = new Image();
    poster.onload = () => { if (this.bg === bg && !this.shape) { this.shape = poster.naturalWidth / poster.naturalHeight; this.fit(); } };
    const bg = this.bg;
    if (this.app.poster(id)) poster.src = this.app.poster(id);
  }

  // Reaching the top isn't asking for this, and a trackpad keeps sending scrolls for a
  // second or more after the fingers lift. So a pull counts once it's clearly a new one:
  // it began at the top, it sped up again after dying down, or it just keeps coming.
  wheel(e) {
    if (!this.hero || this.app.busy() || e.ctrlKey || Math.abs(e.deltaX) > Math.abs(e.deltaY)) return;
    const p = this.pull, now = performance.now(), gap = now - p.last;
    const dy = e.deltaY * [1, 20, innerHeight][e.deltaMode], size = Math.abs(dy), before = p.size;
    p.last = now; p.size = size;
    const again = gap <= HERO_FRESH && p.falling >= 3 && size > before * 1.25 + 2;
    if (size > before) p.falling = 0; else if (size < before) p.falling++;
    // One click of a mouse wheel can be a few pixels on a Mac: each counts for something.
    const pull = gap > 60 ? Math.max(size, HERO_PULL / 2) : size;

    if (this.on) {
      p.sum = dy > 0 ? (gap > 1200 ? 0 : p.sum) + pull : 0;
      if (p.sum >= HERO_PULL) { this.close(); this.forget(); }
      return;
    }
    if (dy >= 0 || window.scrollY > 0) return this.forget();
    const settled = now - (this.arrived ?? now) > HERO_ARRIVE;
    if (gap > 1200) this.forget();
    if (size >= before) p.extra += size;
    if (again || (gap > HERO_FRESH && settled) || (settled && p.extra >= HERO_INSIST)) p.armed = true;
    if (!p.armed) return;
    p.sum += pull;
    if (p.sum >= HERO_PULL) { this.open(); this.forget(); }
  }
  forget() { Object.assign(this.pull, { armed: false, sum: 0, extra: 0 }); }

  // Being opened in the player: grow if it hasn't yet, and show the picture alone,
  // exactly where the player will have it.
  hold() {
    this.exact = true;
    if (!this.on) this.open(false, false);
    this.rest(false);
    document.body.classList.add("hero-hold");
    this.fit();
  }

  open(instant = false, sharp = true) {
    if (this.on || !this.hero) return;
    this.on = true;
    clearTimeout(this.landing);
    if (!this.stage.classList.contains("lifted")) this.place();
    this.stage.classList.add("lifted");
    document.body.classList.add("hero-full");
    if (!instant) this.stage.getBoundingClientRect(); // start the growth from where it is
    this.stage.classList.add("full");
    this.stage.style.top = "0px";
    this.stage.style.height = "100vh";
    this.fit();
    this.wake();
    if (sharp) this.app.preview.sharpen();
  }

  close() {
    if (!this.on) return;
    this.on = false;
    this.rest(false);
    this.stage.classList.remove("full");
    this.place();
    this.fit();
    this.landing = setTimeout(() => this.reset(), 480);
  }

  // Back in the page at once, with no animation.
  reset() {
    clearTimeout(this.landing);
    this.on = false;
    this.rest(false);
    this.exact = false;
    document.body.classList.remove("hero-full", "hero-hold");
    if (!this.stage) return;
    this.stage.classList.remove("lifted", "full");
    this.stage.style.top = this.stage.style.height = "";
    this.fit();
  }
  detach() { this.reset(); this.hero = this.stage = this.bg = this.id = null; }

  place() {
    const r = this.hero.getBoundingClientRect();
    this.stage.style.top = `${r.top}px`;
    this.stage.style.height = `${r.height}px`;
  }

  // Filling the window crops a little off most videos. One that would lose over a
  // fifth, such as a phone video held upright, is shown whole instead.
  fit() {
    if (!this.bg) return;
    const v = this.app.preview.v;
    if (v.videoWidth && this.bg.contains(v)) this.shape = v.videoWidth / v.videoHeight;
    const a = this.shape;
    let x = 0, y = 0;
    if (this.on && a) {
      const W = document.documentElement.clientWidth, H = innerHeight, w = W / H;
      if (this.exact || Math.min(a / w, w / a) < 0.8) { if (a < w) x = (W - H * a) / 2; else y = (H - W / a) / 2; }
    }
    this.bg.style.setProperty("--x", `${x}px`);
    this.bg.style.setProperty("--y", `${y}px`);
    this.bg.classList.toggle("whole", x > 0 || y > 0);
  }

  wake() {
    if (this.exact) return;
    this.rest(false);
    this.timer = setTimeout(() => {
      if (this.app.typing() || document.querySelector("dialog[open]") || this.bar.matches(":hover")) this.wake(); else this.rest(true);
    }, HERO_REST);
  }
  rest(on) { clearTimeout(this.timer); document.body.classList.toggle("hero-rest", on); }

  // From the moment on screen; the player keeps its own sound setting.
  play() { this.app.open(this.id, this.app.preview.time); }

  // Returns true if the key was for the overlay.
  key(e) {
    if (!this.on || e.metaKey || e.ctrlKey || e.altKey) return false;
    this.wake();
    if (this.app.typing()) return false;
    const button = document.activeElement && document.activeElement.closest("button");
    if (["Escape", "ArrowDown", "PageDown"].includes(e.key)) this.close();
    else if (e.key === "Enter" && !e.shiftKey) { if (button) return true; this.play(); }
    else if (!["ArrowUp", "ArrowLeft", "ArrowRight", "PageUp", "Home", "End"].includes(e.key)) return false;
    e.preventDefault();
    return true;
  }
}
