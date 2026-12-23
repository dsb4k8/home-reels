"use strict";
// Search inside the player: a magnifying glass at the top right that comes and
// goes with the title. Resting the mouse on it slides a field open, and matches
// drop down under it while the video keeps playing.

const FIND_LIMIT = 50;

class PlayerSearch {
  constructor(player) {
    this.p = player;
    this.box = player.$(".p-find");
    this.input = player.$(".p-find input");
    this.btn = player.$(".p-find button");
    this.panel = player.$(".p-found");
    this.note = player.$(".p-found-note");
    this.list = player.$(".p-found-list");
    this.open = false; this.found = []; this.sel = 0; this.timer = null;

    // A short pause before opening, so passing over it on the way elsewhere does nothing.
    this.box.addEventListener("mouseenter", () => this.later(() => this.show(), 120));
    this.box.addEventListener("mouseleave", () => this.later(() => { if (!this.input.value) this.hide(); }, 500));
    this.btn.addEventListener("click", () => this.show());
    this.input.addEventListener("input", () => this.find());
    this.box.addEventListener("wheel", (e) => e.stopPropagation(), { passive: true }); // scroll the list, don't seek
    this.panel.addEventListener("mousedown", (e) => e.preventDefault()); // keep typing in the field
    // A click anywhere else puts it away. On the picture that's all it does: it doesn't also pause.
    player.root.addEventListener("pointerdown", (e) => {
      this.swallow = this.open && e.target === player.v;
      if (this.open && !this.box.contains(e.target)) this.hide();
    }, true);
    player.root.addEventListener("click", (e) => {
      if (this.swallow && e.target === player.v) e.stopPropagation();
      this.swallow = false;
    }, true);
    // Esc in fullscreen belongs to the browser: it leaves fullscreen without telling us.
    document.addEventListener("fullscreenchange", () => { if (!document.fullscreenElement) this.hide(); });
  }

  later(fn, ms) { clearTimeout(this.timer); this.timer = setTimeout(fn, ms); }

  show() {
    clearTimeout(this.timer);
    if (!this.p.open) return;
    this.open = true;
    this.box.classList.add("open");
    this.input.focus({ preventScroll: true });
    this.p.poke();
  }
  hide() {
    clearTimeout(this.timer);
    if (!this.open) return;
    this.open = false;
    this.box.classList.remove("open");
    this.input.value = "";
    this.find();
    this.input.blur(); this.btn.blur();
    this.p.poke();
  }

  // The same matching as the library's search box.
  find() {
    const ts = this.input.value.toLowerCase().split(/\s+/).filter(Boolean);
    this.found = ts.length ? this.p.api.search(ts) : [];
    this.panel.hidden = !ts.length;
    const n = this.found.length;
    this.note.textContent = !n ? "No matches" : n > FIND_LIMIT ? `First ${FIND_LIMIT} of ${n}` : `${n} match${n === 1 ? "" : "es"}`;
    this.list.replaceChildren(...this.found.slice(0, FIND_LIMIT).map((v, i) => this.item(v, i, ts)));
    this.list.scrollTop = 0;
    this.select(0);
  }
  item(v, i, ts) {
    const img = el("img", { alt: "", loading: "lazy", decoding: "async", draggable: "false", src: `/thumb/${v.id}.jpg` });
    img.addEventListener("load", () => img.classList.add("loaded"));
    img.addEventListener("error", () => img.remove());
    const folder = v.rel.includes("/") ? v.rel.slice(0, v.rel.lastIndexOf("/")) : v.group;
    const item = el("div", { class: "f-item", id: `found-${i}`, role: "option", title: v.rel, onclick: () => this.pick(i) },
      el("div", { class: "thumb" }, el("div", { class: "ph", text: v.ext }), img),
      el("div", { class: "s-text" }, el("div", { class: "title" }, highlight(v.name, ts)),
        el("div", { class: "sub" }, v.id === this.p.id ? "Playing now" : highlight(folder, ts))));
    item.addEventListener("mousemove", () => { if (this.sel !== i) this.select(i); });
    return item;
  }
  select(i) {
    const all = this.list.children;
    if (all[this.sel]) { all[this.sel].classList.remove("sel"); all[this.sel].removeAttribute("aria-selected"); }
    this.sel = Math.max(0, Math.min(i, all.length - 1));
    const now = all[this.sel];
    if (!now) { this.input.removeAttribute("aria-activedescendant"); return; }
    now.classList.add("sel"); now.setAttribute("aria-selected", "true");
    now.scrollIntoView({ block: "nearest" });
    this.input.setAttribute("aria-activedescendant", now.id);
  }
  pick(i) {
    const v = this.found[i];
    if (!v) return;
    this.hide();
    if (v.id !== this.p.id) this.p.playFound(v.id);
  }

  // While it's open every key belongs to the field, none to the player. The one
  // exception is space in an empty field, which still pauses.
  key(e) {
    if (e.isComposing) return;
    if (document.activeElement !== this.input) this.input.focus({ preventScroll: true });
    this.p.poke();
    const act = {
      Escape: () => this.hide(), Enter: () => this.pick(this.sel),
      ArrowDown: () => this.select(this.sel + 1), ArrowUp: () => this.select(this.sel - 1),
      " ": this.input.value ? null : () => this.p.togglePause(),
    }[e.key];
    if (e.key === "Tab") { this.hide(); return; }
    if (act) { e.preventDefault(); act(); }
  }
}
