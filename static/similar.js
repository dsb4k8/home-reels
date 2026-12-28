"use strict";
// The "similar videos" sidebar in the player. The server compares what the
// videos look like (see similar.py); this asks for the list and shows it.

class SimilarBar {
  constructor(player) {
    this.p = player;
    this.box = player.$(".p-side");
    this.list = player.$(".p-side-list");
    this.note = player.$(".p-side-note");
    this.head = player.$(".p-side-head h2");
    this.btn = player.$(".p-simbtn");
    this.on = localStorage.getItem("hs-similar") !== "0";
    this.id = null; this.shown = ""; this.timer = null; this.turn = 0;
    this.auto = false;      // "Queue all": the list is, or is about to become, the playlist
    this.preview = new Previewer("preview", 350);
    this.autoBtn = player.$(".p-auto");
    this.autoBtn.addEventListener("click", () => { this.setAuto(!this.auto); this.autoBtn.blur(); });
    this.btn.addEventListener("click", () => this.toggle());
    player.$(".p-side-hide").addEventListener("click", () => this.toggle());
    this.box.addEventListener("wheel", (e) => e.stopPropagation(), { passive: true }); // scroll the list, don't seek
    this.apply();
  }

  apply() {
    this.p.root.classList.toggle("side", this.on);
    this.box.inert = !this.on;
    this.btn.setAttribute("aria-pressed", this.on);
    this.btn.classList.toggle("on", this.on);
  }
  toggle() {
    this.on = !this.on;
    localStorage.setItem("hs-similar", this.on ? "1" : "0");
    this.apply();
    if (!this.on) this.quiet(); else if (!this.p.detour) this.ask();
    if (this.box.contains(document.activeElement)) document.activeElement.blur();
  }
  // Out of the way for now, so the picture keeps its size. untuck: as you last had it.
  tuck() { this.on = false; this.apply(); }
  untuck() { this.on = localStorage.getItem("hs-similar") !== "0"; this.apply(); }
  quiet() { clearTimeout(this.timer); this.turn++; this.preview.stop(); }

  // On: the list as it stands becomes the playlist and stays put. Off: next and
  // previous go back to the normal list, and similar is worked out afresh for
  // whatever is playing.
  setAuto(on) {
    if (on === this.auto || !this.p.open) return;
    this.auto = on;
    this.showAuto();
    if (on) {
      if (!this.on) this.toggle();
      if (this.shown) this.begin();
      this.p.osd("Playing similar videos");
    } else {
      this.p.endDetour();
      this.load(this.p.id);
      this.p.osd("Back to the normal list");
    }
  }
  showAuto() {
    this.autoBtn.setAttribute("aria-checked", this.auto);
    this.autoBtn.querySelector("span").textContent = this.auto ? "Queued ✓" : "Queue all";
  }
  begin() {
    this.quiet();
    this.p.startDetour([...this.list.children].map((c) => c.dataset.id));
    this.note.textContent = "";
    this.mark();
  }
  mark() {
    const i = this.p.index, n = this.p.queue.length - 1;
    this.head.textContent = !this.p.detour ? "Similar videos" : i ? `Playing ${i} of ${n}` : `${n} up next`;
    for (const [i, c] of [...this.list.children].entries()) {
      const now = this.p.detour && i === this.p.index - 1;
      c.classList.toggle("now", now);
      if (now) { c.setAttribute("aria-current", "true"); c.scrollIntoView({ block: "nearest" }); } else c.removeAttribute("aria-current");
    }
  }

  // For coming back to a video: the same list, at the same spot.
  snapshot() {
    return { auto: this.auto, ids: [...this.list.children].map((c) => c.dataset.id), scroll: this.list.scrollTop };
  }
  restore(s) {
    this.auto = s.auto;
    this.showAuto();
    if (this.p.detour) { this.quiet(); this.note.textContent = ""; }
    if (s.ids.length) this.fill(s.ids);
    this.mark();
    this.list.scrollTop = s.scroll;
  }

  load(id) {
    if (id && this.p.detour) { this.id = id; this.mark(); return; }
    if (!id) { this.auto = false; this.showAuto(); }
    this.quiet();
    this.id = id; this.shown = "";
    this.head.textContent = "Similar videos";
    this.list.replaceChildren(); this.list.scrollTop = 0; this.note.textContent = "";
    if (id && this.on) this.ask();
  }

  async ask() {
    clearTimeout(this.timer);
    const turn = ++this.turn, id = this.id;
    if (!id) return;
    let d = null;
    try { const r = await fetch(`/api/similar/${id}`); if (r.ok) d = await r.json(); } catch (_) { /* try again below */ }
    if (turn !== this.turn) return;
    if (d) this.show(d);
    const more = !d || d.state === "looking" || (d.state === "ready" && d.done < d.total);
    if (more) this.timer = setTimeout(() => this.ask(), d && d.state === "ready" ? 10000 : 1500);
  }

  show(d) {
    const left = d.total - d.done;
    this.note.textContent = {
      looking: "Looking through this video…",
      unreadable: "Couldn't read any pictures from this video.",
      unsupported: "Similar videos can't run on this computer.",
      broken: "Similar videos can't run on this computer. On a Mac it needs macOS 13.4 or later.",
      off: "Similar videos are turned off in config.json.",
      ready: left > 0 ? `Still looking through your library: ${d.done} of ${d.total}` : d.ids.length ? "" : "Nothing to compare with yet.",
    }[d.state] || "";
    const key = d.ids.join();
    if (d.state !== "ready" || key === this.shown || (this.shown && this.list.matches(":hover"))) return; // don't move things under the mouse
    this.fill(d.ids);
    if (this.auto && this.list.children.length) this.begin();
  }

  fill(ids) {
    this.shown = ids.join();
    this.preview.stop();
    this.list.replaceChildren(...ids.map((id) => this.p.api.videoById(id)).filter(Boolean).map((v) => this.item(v)));
  }

  item(v) {
    const img = el("img", { alt: "", loading: "lazy", decoding: "async", draggable: "false", src: `/thumb/${v.id}.jpg` });
    img.addEventListener("load", () => img.classList.add("loaded"));
    img.addEventListener("error", () => img.remove());
    const thumb = el("div", { class: "thumb" }, el("div", { class: "ph", text: v.ext }), img,
      v.watched ? el("span", { class: "seen", title: "Watched", text: "✓" }) : null,
      v.duration ? el("span", { class: "dur", text: fmtDur(v.duration) }) : null);
    const item = el("button", { class: "s-item", "data-id": v.id, title: v.rel, onclick: () => this.p.playNow(v.id) },
      thumb, el("div", { class: "s-text" }, el("div", { class: "title", text: v.name }), el("div", { class: "sub", text: v.group })));
    item.addEventListener("mouseenter", () => this.preview.start(thumb, v.id, 0.2));
    item.addEventListener("mouseleave", () => this.preview.stop());
    return item;
  }
}
