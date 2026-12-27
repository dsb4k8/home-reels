"use strict";
// The top video, filling the window. Scroll up over it when the page is already at
// its top and it grows over everything, still muted. Scroll down or press Esc and it
// shrinks back. A click opens it in the player, in full screen.
// The top bar stays while the mouse is moving, and fades with the title when it rests.

const HERO_PULL = 40;     // how far to scroll before it opens or closes, in pixels
const HERO_REST = 2500;   // ms without moving the mouse before the titles fade
const HERO_FRESH = 180;   // ms of quiet that make the next scroll a new one

class HeroFull {
  constructor(app) {
    this.app = app;        // { preview, open(id, t), typing() }
    this.on = false;
    this.hero = this.stage = this.bg = this.id = null;
    this.pull = { last: 0, armed: false, sum: 0 };
    this.bar = document.querySelector(".topbar");
    // Only watches when a scroll begins, so it never slows the page's own scrolling. A
    // scroll that began further down doesn't count: arriving at the top isn't asking for this.
    window.addEventListener("wheel", (e) => {
      if (e.timeStamp - this.pull.last > HERO_FRESH) this.pull = { last: 0, armed: window.scrollY <= 0, sum: 0 };
      this.pull.last = e.timeStamp;
    }, { passive: true, capture: true });
    this.bar.addEventListener("wheel", (e) => this.wheel(e), { passive: false });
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
    this.stage.addEventListener("wheel", (e) => this.wheel(e), { passive: false });
    this.stage.addEventListener("click", (e) => { if (this.on && !e.target.closest("button")) this.play(); });
    this.bg.addEventListener("loadedmetadata", () => this.fit(), true);
  }

  wheel(e) {
    if (!this.hero || e.ctrlKey || Math.abs(e.deltaX) > Math.abs(e.deltaY)) return;
    const dy = e.deltaY * [1, 20, innerHeight][e.deltaMode], p = this.pull;
    if (!this.on && !(dy < 0 && p.armed && window.scrollY <= 0)) return;
    if (e.cancelable) e.preventDefault();
    if (Math.sign(dy) !== Math.sign(p.sum)) p.sum = 0;
    p.sum += dy;
    if (this.on ? p.sum < HERO_PULL : p.sum > -HERO_PULL) return;
    p.sum = 0; p.armed = false;
    if (this.on) this.close(); else this.open();
  }

  open(instant = false) {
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
    this.app.preview.sharpen();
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
    document.body.classList.remove("hero-full");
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
    let x = 0, y = 0;
    const v = this.app.preview.v;
    if (this.on && v.videoWidth && this.bg.contains(v)) {
      const W = document.documentElement.clientWidth, H = innerHeight, a = v.videoWidth / v.videoHeight, w = W / H;
      if (Math.min(a / w, w / a) < 0.8) { if (a < w) x = (W - H * a) / 2; else y = (H - W / a) / 2; }
    }
    this.bg.style.setProperty("--x", `${x}px`);
    this.bg.style.setProperty("--y", `${y}px`);
    this.bg.classList.toggle("whole", x > 0 || y > 0);
  }

  wake() {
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
