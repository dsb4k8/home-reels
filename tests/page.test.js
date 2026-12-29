"use strict";
// The page's own logic: search, and the final choice of how to play a file.
// The page has no build step or modules, so the pieces under test are cut out
// of its files and run here with a pretend search box and browser.
const { test } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

// From the line that starts with `first` up to the line that starts with `last`.
function cut(file, first, last) {
  const text = fs.readFileSync(path.join(__dirname, "..", "static", file), "utf8");
  const from = text.indexOf("\n" + first), to = text.indexOf("\n" + last, from);
  assert.ok(from >= 0 && to > from, `${file} changed: "${first}" to "${last}" not found`);
  return text.slice(from, to);
}

function search(typed, videos) {
  const page = vm.createContext({ q: { value: typed } });
  vm.runInContext(cut("app.js", "function terms()", "// ----"), page);
  const ts = page.terms();
  return videos.filter((rel) => page.matches({ _hay: rel.toLowerCase() }, ts));
}

const VIDEOS = ["Trips/Beach day.mp4", "Trips/Mountains.mkv", "Birthdays/beach party.mov"];

test("search ignores case and matches part of a word", () => {
  assert.deepEqual(search("BEA", VIDEOS), [VIDEOS[0], VIDEOS[2]]);
});
test("search looks at folder names too", () => {
  assert.deepEqual(search("trips", VIDEOS), [VIDEOS[0], VIDEOS[1]]);
});
test("every word must match, in any order", () => {
  assert.deepEqual(search("  beach   trips ", VIDEOS), [VIDEOS[0]]);
  assert.deepEqual(search("beach mountains", VIDEOS), []);
});
test("an empty search shows everything", () => {
  assert.deepEqual(search("  ", VIDEOS), VIDEOS);
});

// supported: a word from each codec string that this pretend browser can play.
function pick(info, { supported = ["avc1"], deint = false, mse = true } = {}) {
  const can = (type) => supported.some((s) => type.includes(s));
  const page = vm.createContext({ MSE: mse ? { isTypeSupported: can } : undefined });
  vm.runInContext(cut("player.js", "class Engine", "}\n") + "\n}\nglobalThis.Engine = Engine;", page);
  return new page.Engine({ canPlayType: (type) => (can(type) ? "probably" : "") }).pickMode(info, deint);
}

const MP4 = { direct: 'video/mp4; codecs="avc1.640028"', copy: "avc1.640028" };
const MKV = { direct: "", copy: "avc1.640028" };
const HEVC = { direct: 'video/mp4; codecs="hvc1.1.6.L93.B0"', copy: "hvc1.1.6.L93.B0" };
const AVI = { direct: "", copy: "" };

test("the cheapest way that works is picked", () => {
  assert.equal(pick(MP4), "direct");
  assert.equal(pick(MKV), "copy");
  assert.equal(pick(AVI), "transcode");
});
test("a format this browser can't play is transcoded", () => {
  assert.equal(pick(HEVC), "transcode");
  assert.equal(pick(HEVC, { supported: ["avc1", "hvc1"] }), "direct");
});
test("deinterlacing always needs transcoding", () => {
  assert.equal(pick(MP4, { deint: true }), "transcode");
  assert.equal(pick(MKV, { deint: true }), "transcode");
});
