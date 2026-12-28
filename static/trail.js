"use strict";
// Going back. Every video you open by hand gets its own address and its own step
// in the browser's history, so the Back button (here, in the browser or on the
// mouse) returns to what you were watching, at the spot you left, with the same
// list beside it, and in the end to the search or page you started from.
// Next / previous and videos that follow by themselves don't add steps.

class Trail {
  constructor(app) {
    this.app = app;        // { player, name(id), known(id), page(), showPage(q, view), playFresh(id), quiet(), gone(), stopped() }
    this.at = null;        // the step we're on: { n, depth, from, searched }; null while leaving the player
    this.views = new Map(); // step -> how it looked when it was left
    this.count = 0;
    this.btn = document.querySelector(".p-back");
    this.btn.addEventListener("click", () => { this.btn.blur(); this.back(); });
    history.scrollRestoration = "manual";
    window.addEventListener("popstate", () => this.arrive());
  }

  // depth: how many videos deep, 0 being the library. from: the video one step back.
  step(depth = 0, from = null, searched = false) {
    return { n: `${Date.now().toString(36)}-${++this.count}`, depth, from, searched };
  }
  address(change) {
    const url = new URL(location.href);
    url.hash = "";
    for (const [k, v] of Object.entries(change)) if (v) url.searchParams.set(k, v); else url.searchParams.delete(k);
    return url;
  }
  get video() { return new URLSearchParams(location.search).get("v"); }
  get query() { return new URLSearchParams(location.search).get("q") || ""; }

  // Remember how the step we're on looks, before moving off it.
  keep() {
    if (this.at) this.views.set(this.at.n, this.app.player.open ? { player: this.app.player.snapshot() } : { page: this.app.page() });
  }
  add(step, change) {
    this.keep();
    this.at = step;
    history.pushState(step, "", this.address(change));
    this.label();
  }

  // A video opened from the library, or picked from the sidebar or the player's search.
  open(id) {
    const p = this.app.player;
    this.add(p.open ? this.step((this.at ? this.at.depth : 0) + 1, p.id) : this.step(1), { v: id });
  }
  // The player moved along its list by itself: same step, new address.
  moved(id) { if (this.at && this.video !== id) history.replaceState(this.at, "", this.address({ v: id })); }

  // The search box changed. The first letter adds a step, the rest only update it.
  searched(q) {
    if (q.trim() === this.query.trim()) return;
    if (q.trim() && !this.query && this.at && !this.at.searched) this.add(this.step(0, null, true), { q });
    else history.replaceState(this.at, "", this.address({ q: q.trim() && q }));
  }

  back() { if (this.at && this.at.from) history.back(); else this.app.player.close(); }

  // The player is closing: go back to the library step it was opened from.
  leaving() {
    if (!this.at || !this.video) return;
    this.keep();
    const { depth } = this.at;
    if (depth) { this.at = null; history.go(-depth); }
    else history.replaceState(this.at, "", this.address({ v: "" })); // opened straight from its address
  }

  // The browser went to another step, or the page has just loaded.
  arrive(first = false) {
    if (first) this.ready = true;
    if (!this.ready || this.app.stopped()) return;
    if (!first) this.keep();
    this.at = history.state && history.state.n ? history.state : null;
    if (!this.at) { this.at = this.step(); history.replaceState(this.at, "", location.href); }
    const view = this.views.get(this.at.n) || {}, id = this.video, p = this.app.player;
    for (const d of document.querySelectorAll("dialog[open]")) d.close();
    this.app.showPage(this.query, view.page);
    if (id && this.app.known(id)) {
      this.app.quiet();
      if (view.player) p.restore(view.player); else this.app.playFresh(id);
    } else {
      if (id) { this.at = this.step(); history.replaceState(this.at, "", this.address({ v: "" })); this.app.gone(); }
      p.close(true);
    }
    this.label();
  }

  label() {
    const name = this.at && this.at.from && this.app.name(this.at.from);
    this.btn.hidden = !name;
    if (!name) return;
    this.btn.querySelector("span").textContent = `Back to ${name}`;
    this.btn.title = `Back to ${name} (b)`;
  }
}
