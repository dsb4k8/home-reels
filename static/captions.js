"use strict";
// Home Studio captions: the CC button, its two small companions (style and
// text), and the caption line itself. The words come from the local server.

const CC_STYLES = [
  ["wb", "White on black"], ["bw", "Black on white"],
  ["b", "Black, no background"], ["w", "White, no background"],
];
const CC_MODES = { en: ["EN", "English (translated when needed)"], orig: ["Orig", "Original language"],
  both: ["Both", "Original and English"], file: ["File", "The video's own subtitles"] };

class Captions {
  constructor(player) {
    this.p = player; this.v = player.v;
    const $ = (s) => player.root.querySelector(s);
    this.line = $(".p-cap"); this.btn = $(".p-cc"); this.opts = $(".p-ccopts");
    this.styleBtn = $(".p-ccstyle"); this.modeBtn = $(".p-ccmode"); this.box = $(".p-ccbox");
    this.on = localStorage.getItem("hs-cc") === "1";
    this.style = Math.max(0, CC_STYLES.findIndex((s) => s[0] === localStorage.getItem("hs-cc-style")));
    this.mode = CC_MODES[localStorage.getItem("hs-cc-mode")] ? localStorage.getItem("hs-cc-mode") : "en";
    this.reset(null);
    this.btn.addEventListener("click", () => this.toggle());
    this.styleBtn.addEventListener("click", () => this.nextStyle());
    this.modeBtn.addEventListener("click", () => this.nextMode());
    this.v.addEventListener("seeking", () => { this.covered = false; this.waitFrom = Date.now(); this.draw(); this.soon(150); });
    this.v.addEventListener("timeupdate", () => this.draw());
    this.paint();
  }

  reset(id) {
    this.id = id; this.cues = []; this.rev = 0; this.covered = false; this.state = ""; this.hasFile = false;
    this.useFile = false; this.waitFrom = Date.now(); this.dismissed = false; this.told = "";
    this.gen = (this.gen || 0) + 1;
    clearTimeout(this.timer);
    this.box.hidden = true; this.asking = false;
    this.draw();
  }
  // Called for each title; and with null when the player closes.
  load(id) { this.reset(id); this.paint(); if (id && this.on) this.poll(); }

  get active() { return this.useFile ? "file" : this.mode; }

  toggle() {
    this.on = !this.on;
    localStorage.setItem("hs-cc", this.on ? "1" : "0");
    this.p.osd(`Captions: ${this.on ? CC_MODES[this.mode][1] : "off"}`);
    this.paint();
    this.load(this.id);
  }
  nextStyle() {
    this.style = (this.style + 1) % CC_STYLES.length;
    localStorage.setItem("hs-cc-style", CC_STYLES[this.style][0]);
    this.p.osd(CC_STYLES[this.style][1]);
    this.paint();
  }
  nextMode() {
    if (!this.on) return this.toggle();
    const all = ["en", "orig", "both"].concat(this.hasFile || this.active === "file" ? ["file"] : []);
    this.mode = all[(all.indexOf(this.active) + 1) % all.length];
    localStorage.setItem("hs-cc-mode", this.mode);
    this.p.osd(`Captions: ${CC_MODES[this.mode][1]}`);
    const had = this.hasFile;
    this.reset(this.id);
    this.hasFile = had;
    this.paint();
    this.poll();
  }

  paint() {
    this.btn.classList.toggle("on", this.on);
    this.btn.setAttribute("aria-pressed", this.on);
    this.opts.hidden = !this.on;
    const [cls, name] = CC_STYLES[this.style];
    this.styleBtn.className = `p-ccstyle cc-${cls}`;
    this.styleBtn.title = `Caption style: ${name} (c)`;
    this.line.className = `p-cap cc-${cls}`;
    this.modeBtn.textContent = CC_MODES[this.active][0];
    this.modeBtn.title = `Caption text: ${CC_MODES[this.active][1]} (j)`;
    this.draw();
  }

  soon(ms) { clearTimeout(this.timer); if (this.on && this.id) this.timer = setTimeout(() => this.poll(), ms); }

  async poll() {
    if (!this.on || !this.id) return;
    clearTimeout(this.timer);
    const gen = this.gen;
    let d = null;
    try {
      const q = new URLSearchParams({ t: (this.v.currentTime || 0).toFixed(2), mode: this.active, rev: this.rev });
      const r = await fetch(`/api/captions/${this.id}?${q}`, { cache: "no-store" });
      if (r.ok) d = await r.json();
    } catch (_) { /* the server may be stopping; try again below */ }
    if (gen !== this.gen || !this.on) return;
    if (!d) return this.soon(3000);
    this.state = d.state;
    if (d.hasFile !== undefined) this.hasFile = d.hasFile;
    if (d.cues) { this.cues = d.cues; this.rev = d.rev; }
    this.covered = !!d.covered;
    if (this.covered) this.waitFrom = Date.now();
    if (this.active === "file" && this.covered && !this.cues.length && this.mode === "file") {
      // Remembered from another video, but this one has no subtitles of its own.
      this.mode = "en"; this.paint(); this.rev = 0;
      return this.poll();
    }
    // Until speech captions are set up, a video's own subtitles still work.
    if (d.state === "missing" && this.hasFile && !this.useFile) { this.useFile = true; this.paint(); return this.poll(); }
    this.explain(d);
    this.draw();
    const busy = d.state === "downloading" || d.state === "unpacking";
    this.soon(busy || d.state === "ready" ? (this.active === "file" && this.covered ? 60000 : 900) : 5000);
  }

  // The small panel above the button: the one-time setup, or why there's nothing to show.
  explain(d) {
    const gb = (n) => (n / 1e9).toFixed(1);
    let text = "", action = "";
    if (d.state === "missing") {
      text = `Captions need a one-time ${gb(d.size)} GB download: a speech model from GitHub and its engine from PyPI. After that they work offline, and what you watch never leaves this computer.`;
      action = "Download";
    } else if (d.state === "downloading") {
      text = `Downloading the speech model: ${Math.floor((d.setup.done / d.setup.total) * 100)}% of ${gb(d.setup.total)} GB. You can keep watching.`;
    } else if (d.state === "unpacking") text = "Unpacking the speech model. This takes a minute or two.";
    else if (d.state === "failed") { text = `Setup didn't finish: ${d.setup.error}`; action = "Try again"; }
    else if (d.state === "unsupported") text = "Speech captions aren't available on this computer yet. Videos with their own subtitles still show them.";
    else if (d.state === "broken") text = "The speech engine stopped working. Turn Home Studio off and on to try again. Details are in captions/worker.log in its data folder.";
    else if (d.state === "silent" && this.told !== "silent") { this.told = "silent"; this.p.osd("No sound in this video to caption"); }
    this.box.hidden = !text || this.dismissed;
    this.asking = !this.box.hidden && !!action; // keeps the controls on screen
    if (this.asking) this.p.poke();
    if (this.box.hidden) return;
    const key = d.state + text;
    if (this.box.dataset.key === key) return;
    this.box.dataset.key = key;
    const p = document.createElement("p"); p.textContent = text;
    const row = document.createElement("div");
    const add = (label, cls, fn) => { const b = document.createElement("button"); b.className = `btn ${cls}`; b.textContent = label; b.addEventListener("click", fn); row.append(b); };
    if (action) add(action, "primary", async () => {
      await fetch("/api/captions/setup", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" }).catch(() => {});
      this.poll();
    });
    add(action ? "Not now" : "Hide", "ghost", () => { this.dismissed = true; this.box.hidden = true; this.asking = false; this.p.poke(); if (action) this.toggle(); });
    this.box.replaceChildren(p, row);
  }

  at(t, key) {
    let hit = "";
    for (const c of this.cues) {
      if (c.s > t) break;
      if (c[key] && t < c.e + 0.35) hit = c[key], this.lang = c.l;
    }
    return hit;
  }
  draw() {
    let lines = [];
    if (this.on && this.id) {
      const t = this.v.currentTime, m = this.active;
      if (m === "both") {
        const e = this.at(t, "en"), o = this.at(t, "orig");
        lines = o === e || (e && o && this.lang === "en") ? [["", e]] : [["o", o], ["", e]];
      } else lines = [["", this.at(t, m)]];
      lines = lines.filter((l) => l[1]);
      // Still working on this spot.
      if (!lines.length && this.state === "ready" && !this.covered && Date.now() - this.waitFrom > 700) lines = [["wait", "…"]];
    }
    const key = JSON.stringify(lines);
    if (key === this.drawn) return;
    this.drawn = key;
    this.line.replaceChildren(...lines.map(([cls, text]) => {
      const d = document.createElement("div"), s = document.createElement("span");
      d.className = cls; d.dir = "auto"; s.textContent = text; d.append(s);
      return d;
    }));
  }
}
