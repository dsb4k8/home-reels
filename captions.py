"""Home Studio captions: speech recognition and translation to English, on this computer.

Two halves live here:

* `Captions` runs inside the server. It fetches the speech engine once, when
  asked to, keeps finished captions, and starts and stops the worker.
* `python3 captions.py --worker ...` is that worker: a separate low-priority
  process, so the memory a speech model needs is given back the moment captions
  are switched off, and a crash there can't touch playback.

The language is worked out again for every stretch of speech rather than once
per file, so a video can open with an English word, carry on in Spanish and end
in Japanese. See `Worker.utterances`.
"""
import hashlib
import json
import os
import platform
import re
import shutil
import ssl
import subprocess
import sys
import tarfile
import threading
import time
import urllib.request
import zipfile
from pathlib import Path

RATE = 16000
GH = "https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/"
PY = "https://files.pythonhosted.org/packages/"
# Everything that is ever downloaded, pinned by size and SHA-256.
MODELS = [
    (GH + "silero_vad.onnx", 643854, "9e2449e1087496d8d4caba907f23e0bd3f78d91fa552479bb9c23ac09cbb1fd6"),
    (GH + "sherpa-onnx-whisper-base.tar.bz2", 207557382, "911b2083efd7c0dca2ac3b358b75222660dc09fb716d64fbfc417ba6c99ff3de"),
    (GH + "sherpa-onnx-whisper-small.tar.bz2", 639387718, "486a46afbb7ba798507190ffe02fea2dd726049af212e774537efac6afb210a6"),
]
ENGINE_CORE = (PY + "eb/49/72fc824414b42d3f0729f9b6ed7f43c1c506b085b0f927f6217ebcbe6c02/sherpa_onnx_core-2.0.4-py3-none-manylinux2014_x86_64.whl",
               11797675, "085a997fd0d12f1b0dcc98c72dfeed8127be31d88399fb28122c524cb4585698")
_W = "sherpa_onnx-2.0.4-cp{0}-cp{0}-manylinux2014_x86_64.manylinux_2_17_x86_64.whl"
ENGINES = {  # by Python version
    (3, 8): ("b9/43/02fc33369573f4da520504bb9a0105e31689f7fc499de010a82097a4fb78/" + _W.format(38), 5154273, "5b0b7c802e58ca798e5e807a7f74c602160741bbfa21bc49c5604227bd0bcf0c"),
    (3, 9): ("65/0d/87fb2a8d5b0f4d8f1ad393dd89c7282486a25746782289fa253639fad8ae/" + _W.format(39), 5154859, "c84bc7c6262f98f033208d579d45a067971a5ff4ba058238644c37827c290687"),
    (3, 10): ("5a/8a/8fc9903935f7f81c0a70e5b44a360337089e52dc29d056f4f7875584aa91/" + _W.format(310), 5154475, "d0616a24687c14d0e0edeb8345f16744065b6f5aa5cd5ddbb6c09ccf19e51177"),
    (3, 11): ("37/b6/b22d8b0b457a78ba7c9153c02a4bbee000b7d719b128e0e8836fbaddef81/" + _W.format(311), 5154364, "7f7c2a8ba13506d3a0ac149939b5da541857c165d5df0c501db80d997df96a0f"),
    (3, 12): ("43/73/eb35466015d61ef29a1e6f5c10fdc7ebf151108101e58e9082a5243d8f2c/" + _W.format(312), 5154874, "7b36dccf08068325026bd5424213c531620a2439b0e3486d8846e21a024d7210"),
    (3, 13): ("6a/ca/f4ddeaa7ac802ff2097fa5535149ece68765334f6dc707d8e6373fe7a36e/" + _W.format(313), 5155286, "95bdde099e4dceb73d8579ee4a3840d0493522434345b80408f12cd1e2137079"),
    (3, 14): ("d1/44/58b27ae47779c51bc4a4b530f8cfa4971dced655ebd5457fb15d9ec00df7/" + _W.format(314), 5160487, "2995513aec4686ff2f47b50550a08455120543bf7093abdf69c0dc2aa13da901"),
}
MAC_CORES = {
    "arm64": ("23/9b/28d6b76762ced68a3f90328b14117edece2e833f276526b4ef24a1d1197e/sherpa_onnx_core-2.0.4-py3-none-macosx_11_0_arm64.whl",
              10553817, "e5ee190b0ec1ffb00b8bacb1b4b3aed1ad6ae4d4d16b9a4f245244cfe9c18e4a"),
    "x86_64": ("45/a3/2f56430a1ee89285ff7777d340a1ea243cec3344e72d2c57b8987477fdb2/sherpa_onnx_core-2.0.4-py3-none-macosx_10_15_x86_64.whl",
               11987278, "aa987e6d3bc75b09608cb15b77d6310f5ca68e20c0ed0fd47cf973b1b3f852ca"),
}
MAC_ENGINES = {  # by processor and Python version: (engine, numpy). Homebrew's Python doesn't come with numpy.
    ("arm64", (3, 9)): (("0b/e0/3d76e7aa9ee0a3d4385c3d6bd4bf04f608bc4ab94151a2ec4319e5686ca2/sherpa_onnx-2.0.4-cp39-cp39-macosx_11_0_arm64.whl", 2845837, "a180d0756a343809ac186a0621c73ede60f0eab8dc33a79032297d5e54c22733"),
        ("39/bc/fd298f308dcd232b56a4031fd6ddf11c43f9917fbc937e53762f7b5a3bb1/numpy-2.0.2-cp39-cp39-macosx_11_0_arm64.whl", 13711512, "423e89b23490805d2a5a96fe40ec507407b8ee786d66f7328be214f9679df6dd")),
    ("arm64", (3, 10)): (("08/d9/d7e32618e5951fd16aa4081a798fda74a01caee611117be9c8b75ede6bdf/sherpa_onnx-2.0.4-cp310-cp310-macosx_11_0_arm64.whl", 2845663, "a25956bc6b922a8a1e9d4a4efb257af173eadbc53640a2fdd782df4c826724f0"),
        ("22/c2/4b9221495b2a132cc9d2eb862e21d42a009f5a60e45fc44b00118c174bff/numpy-2.2.6-cp310-cp310-macosx_11_0_arm64.whl", 14360048, "8e41fd67c52b86603a91c1a505ebaef50b3314de0213461c7a6e99c9a3beff90")),
    ("arm64", (3, 11)): (("3d/41/9c4ec3996325621cb389978627edd01c82bba6a2b5cf2b9fbc4cfa954878/sherpa_onnx-2.0.4-cp311-cp311-macosx_11_0_arm64.whl", 2848029, "4b6715f0e7ba7af53173d58437d3168ce2d46db15d7b2a06597829f10df1a07b"),
        ("b3/2b/64e1affc7972decb74c9e29e5649fac940514910960ba25cd9af4488b66c/numpy-2.2.6-cp311-cp311-macosx_11_0_arm64.whl", 14406743, "c820a93b0255bc360f53eca31a0e676fd1101f673dda8da93454a12e23fc5f7a")),
    ("arm64", (3, 12)): (("8b/15/cc0ea242b00b5f7bb1106e513a561f7ebf4c5c7970b8fe6ff7cd6aa9aa62/sherpa_onnx-2.0.4-cp312-cp312-macosx_11_0_arm64.whl", 2855914, "78749e5e696ab34ba624890faa74c675f5d665aab4c74cc9f0edd0d17d8185f4"),
        ("66/ee/560deadcdde6c2f90200450d5938f63a34b37e27ebff162810f716f6a230/numpy-2.2.6-cp312-cp312-macosx_11_0_arm64.whl", 14119362, "de749064336d37e340f640b05f24e9e3dd678c57318c7289d222a8a2f543e90c")),
    ("arm64", (3, 13)): (("37/65/86a158fb7f9b1b5722d9cc74b88b78a48eaa882c2c2ae8071d71120627a0/sherpa_onnx-2.0.4-cp313-cp313-macosx_11_0_arm64.whl", 2856194, "64f2aec8f62cc26ce3c70575325e87fe1ecbfc17d83ba07c3eaa426b7364e812"),
        ("dc/9e/14520dc3dadf3c803473bd07e9b2bd1b69bc583cb2497b47000fed2fa92f/numpy-2.2.6-cp313-cp313-macosx_11_0_arm64.whl", 14143006, "287cc3162b6f01463ccd86be154f284d0893d2b3ed7292439ea97eafa8170e0b")),
    ("arm64", (3, 14)): (("b2/6e/d8929d9f07dab8846f7e3a7f16daf2b1a9423256dffd8f538abf2268883c/sherpa_onnx-2.0.4-cp314-cp314-macosx_11_0_arm64.whl", 2858796, "f3dec490de335c4d6003f3d9891339577147338c693d63d2854d4304f0bf9b77"),
        ("18/46/5d1c70b54257a56b3137d6fcc90c6db306f6177c02951eac7ebb42e7e1c7/numpy-2.5.5-cp314-cp314-macosx_11_0_arm64.whl", 10754769, "7ca51125c76817de53473dae31ddc17213776472761bea9cca68a1a0037a4827")),
    ("arm64", (3, 15)): (("63/85/29668a3e2174300ca00ef907431f74af4dcddec2d3ba24ae1583246a3780/sherpa_onnx-2.0.4-cp315-cp315-macosx_11_0_arm64.whl", 2858611, "52953a1e25a34b4e3d42f0502c5c001bfc3b135923d2c14d99846dfdea22fef6"),
        ("a7/ef/d0f38ea7ca697c03af3d687cb70d8ddc8414dcf430f8f7194ab7359d80f6/numpy-2.5.5-cp315-cp315-macosx_11_0_arm64.whl", 10753050, "d7d9be35d50366fe5ac28188364154c9e1e22ad1b977a06c9465c0680c8eeefe")),
    ("x86_64", (3, 9)): (("14/77/b0a2242f3a1097f3095c3d0dc01b39a28ccc081c85a6c6cc0b8592247dfb/sherpa_onnx-2.0.4-cp39-cp39-macosx_10_15_x86_64.whl", 3117583, "cb2044f27a2128060ab5c0f1d3e35122f1b34ca615b5daf4752356fb4de4c93c"),
        ("43/c1/41c8f6df3162b0c6ffd4437d729115704bd43363de0090c7f913cfbc2d89/numpy-2.0.2-cp39-cp39-macosx_10_9_x86_64.whl", 21169942, "9059e10581ce4093f735ed23f3b9d283b9d517ff46009ddd485f1747eb22653c")),
    ("x86_64", (3, 10)): (("98/94/822a6566c33ed245a3e15b63d64656cdb0844cb92c990c5fb3031d26c952/sherpa_onnx-2.0.4-cp310-cp310-macosx_10_15_x86_64.whl", 3117465, "705712ee231f4c6493b628f8f07fe4df1875656869ff208f19101ee84a7c4faf"),
        ("9a/3e/ed6db5be21ce87955c0cbd3009f2803f59fa08df21b5df06862e2d8e2bdd/numpy-2.2.6-cp310-cp310-macosx_10_9_x86_64.whl", 21165245, "b412caa66f72040e6d268491a59f2c43bf03eb6c96dd8f0307829feb7fa2b6fb")),
    ("x86_64", (3, 11)): (("c2/f3/5438113eba3cf41391aa7a036251c540777f0583948caa22034188e96c20/sherpa_onnx-2.0.4-cp311-cp311-macosx_10_15_x86_64.whl", 3118658, "0675d89dd054fedfb25a6a2a6e96c937f240351b5e5a084d65f82c76e8d38bc3"),
        ("da/a8/4f83e2aa666a9fbf56d6118faaaf5f1974d456b1823fda0a176eff722839/numpy-2.2.6-cp311-cp311-macosx_10_9_x86_64.whl", 21176963, "f9f1adb22318e121c5c69a09142811a201ef17ab257a1e66ca3025065b7f53ae")),
    ("x86_64", (3, 12)): (("ea/bc/db78d24df15d6115af2411db17e2d01bd6fb792203c23388c723e91c7887/sherpa_onnx-2.0.4-cp312-cp312-macosx_10_15_x86_64.whl", 3137787, "dbb49c69ee015104d1369d0a420e0b67d3b62b8ce450ac796f48af7f3662216f"),
        ("82/5d/c00588b6cf18e1da539b45d3598d3557084990dcc4331960c15ee776ee41/numpy-2.2.6-cp312-cp312-macosx_10_13_x86_64.whl", 20875348, "41c5a21f4a04fa86436124d388f6ed60a9343a6f767fced1a8a71c3fbca038ff")),
    ("x86_64", (3, 13)): (("bf/a3/14e160ce7be68f55d1c308393dea04832ebf97e506686e96be4351010537/sherpa_onnx-2.0.4-cp313-cp313-macosx_10_15_x86_64.whl", 3137956, "641a86769ebc0dfd21618952ed4e4d1688f37ea4aa786f8195cab17759d37d9c"),
        ("f9/5c/6657823f4f594f72b5471f1db1ab12e26e890bb2e41897522d134d2a3e81/numpy-2.2.6-cp313-cp313-macosx_10_13_x86_64.whl", 20867828, "0811bb762109d9708cca4d0b13c4f67146e3c3b7cf8d34018c722adb2d957c84")),
    ("x86_64", (3, 14)): (("da/d2/f572ad7dd00079c568e955332448093c2ccd37976151b288859435dddfb1/sherpa_onnx-2.0.4-cp314-cp314-macosx_10_15_x86_64.whl", 3139235, "97363e111997c84ee9f36617040794d4833fc3b46956f84787b0549deeb5c768"),
        ("6a/9a/f1493d897f51947644c45516ba63a67e66a7b06692f930fe37c58346cfbd/numpy-2.5.5-cp314-cp314-macosx_10_15_x86_64.whl", 14754557, "ab3ff087826c49d07953d0219eb00663ce5b1a0ef0a6b757e1ac041b09387428")),
    ("x86_64", (3, 15)): (("fb/cc/553b844c914dd9b087fa7adaa7517428a26360febab07ced67cde42fde8a/sherpa_onnx-2.0.4-cp315-cp315-macosx_10_15_x86_64.whl", 3139173, "6703946f9ef9bd3307e342f2931a6a4be146f668b7a9278df35ca4bc4e27e056"),
        ("9c/61/8578c9fdbfb59ba2c4ee633102666937ce4e66f8c3de8bc700573c856af5/numpy-2.5.5-cp315-cp315-macosx_10_15_x86_64.whl", 14752489, "ad0c8b963f9281f2eb118e283eb61964c716c8e344ed8e8c309b49c586d41ed1")),
}
MODEL_FILES = ["silero_vad.onnx"] + [f"{m}-{part}" for m in ("base", "small")
                                     for part in ("encoder.int8.onnx", "decoder.int8.onnx", "tokens.txt")]
AHEAD = 240         # seconds of captions to keep ready ahead of the playhead
IDLE_STOP = 20      # stop the worker this long after there was last something to do
TEXT_SUBS = {"subrip", "ass", "ssa", "webvtt", "mov_text", "text"}


def certificates():
    """Python from python.org has no certificate list until its installer script is run; use macOS's."""
    ctx = ssl.create_default_context()
    if sys.platform == "darwin" and os.path.exists("/etc/ssl/cert.pem"):
        ctx.load_verify_locations("/etc/ssl/cert.pem")
    return ctx


# ------------------------------------------------------------------ intervals
def add_span(spans, a, b):
    """Merge [a, b] into a sorted list of non-overlapping spans."""
    out = []
    for x, y in spans:
        if y < a - 0.05 or x > b + 0.05:
            out.append([x, y])
        else:
            a, b = min(a, x), max(b, y)
    out.append([a, b])
    return sorted(out)


def next_gap(spans, t, end):
    """First stretch at or after t that isn't covered yet, as (start, limit)."""
    for x, y in spans:
        if x <= t + 0.05 < y:
            t = y
    if t >= end - 0.3:
        return None
    return t, min([x for x, _ in spans if x > t] + [end])


# ===================================================================== server
class Captions:
    def __init__(self, store, media):
        self.store, self.media = store, media
        self.home = store.data_dir / "captions"
        self.texts = self.home / "titles"
        self.lock = threading.RLock()
        self.docs = {}          # (video id) -> {"cues": [...], "done": {"en": [...], "orig": [...]}}
        self.file_subs = {}     # video id -> cues from the file itself, or None while reading
        self.proc = None
        self.proc_ready = False
        self.want = None
        self.last_ask = 0.0
        self.setup = {"state": "idle", "done": 0, "total": 0, "error": ""}
        self.failures = 0

    # ---- one-time setup ------------------------------------------------
    @staticmethod
    def downloads():
        """The engine files for this computer, then the models; None if there's no engine for it."""
        arch, version = platform.machine(), sys.version_info[:2]
        if sys.platform == "darwin" and (arch, version) in MAC_ENGINES:
            wheels = [MAC_CORES[arch], *MAC_ENGINES[arch, version]]
            return [(PY + path, size, sha) for path, size, sha in wheels] + MODELS
        if sys.platform.startswith("linux") and arch == "x86_64" and version in ENGINES:
            path, size, sha = ENGINES[version]
            return [ENGINE_CORE, (PY + path, size, sha)] + MODELS
        return None

    @property
    def stamp(self):
        return self.home / ("ready-%d.%d" % sys.version_info[:2])

    def state(self):
        if self.setup["state"] in ("downloading", "unpacking", "failed"):
            return self.setup["state"]
        if self.stamp.exists():
            return "ready"
        return "missing" if self.downloads() else "unsupported"

    def start_setup(self):
        with self.lock:
            if self.state() not in ("missing", "failed"):
                return
            todo = self.downloads()
            # A Python upgrade only needs a new engine, not the models again.
            if all((self.home / f).exists() for f in MODEL_FILES):
                todo = todo[:-len(MODELS)]
            self.setup = {"state": "downloading", "done": 0, "total": sum(d[1] for d in todo), "error": ""}
        threading.Thread(target=self._setup, args=(todo,), daemon=True).start()

    def _setup(self, todo):
        parts = self.home / "download"
        try:
            parts.mkdir(parents=True, exist_ok=True)
            need = int(sum(d[1] for d in todo) * 1.7)
            if shutil.disk_usage(parts).free < need:
                raise RuntimeError("Not enough disk space: %.1f GB needed" % (need / 1e9))
            base = 0
            files = []
            for url, size, sha in todo:
                files.append(self._fetch(url, size, sha, parts, base))
                base += size
            self.setup["state"] = "unpacking"
            shutil.rmtree(self.home / "engine", ignore_errors=True)
            for f in files:
                if f.suffix == ".whl":
                    with zipfile.ZipFile(f) as z:
                        z.extractall(self.home / "engine")
                elif f.suffix == ".onnx":
                    shutil.copyfile(f, self.home / f.name)
                else:
                    self._unpack_model(f)
                f.unlink()
            shutil.rmtree(parts, ignore_errors=True)
            for old in self.home.glob("ready-*"):
                old.unlink()
            self.stamp.write_text("ok")
            self.failures = 0
            self.setup["state"] = "idle"
        except Exception as e:  # shown in the player, with a retry
            self.setup["error"] = str(getattr(e, "reason", e))[:200]
            self.setup["state"] = "failed"

    def _fetch(self, url, size, sha, folder, base):
        """Download one pinned file; a cut-off download carries on where it stopped."""
        path = folder / url.rsplit("/", 1)[1]
        have = path.stat().st_size if path.exists() else 0
        if have > size:
            path.unlink()
            have = 0
        if have < size:
            req = urllib.request.Request(url, headers={"User-Agent": "curl/8", "Range": f"bytes={have}-"})
            with urllib.request.urlopen(req, timeout=30, context=certificates()) as r:
                if r.status != 206:
                    have = 0
                with open(path, "ab" if have else "wb") as f:
                    while True:
                        chunk = r.read(1 << 18)
                        if not chunk:
                            break
                        if self.media.closing:
                            raise RuntimeError("stopped")
                        f.write(chunk)
                        have += len(chunk)
                        self.setup["done"] = base + have
        h = hashlib.sha256()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        if h.hexdigest() != sha:
            if have >= size:
                path.unlink()
                raise RuntimeError("A download didn't match its checksum, so it was thrown away. Try again.")
            raise RuntimeError("The download was cut off. Try again to carry on.")
        self.setup["done"] = base + size
        return path

    def _unpack_model(self, archive):
        # Only the compact (int8) model files are kept.
        left = 3
        with tarfile.open(archive, "r|bz2") as t:
            for m in t:
                name = os.path.basename(m.name)
                if m.isfile() and name in MODEL_FILES:
                    tmp = self.home / (name + ".tmp")
                    with t.extractfile(m) as src, open(tmp, "wb") as dst:
                        shutil.copyfileobj(src, dst, 1 << 20)
                    tmp.replace(self.home / name)
                    left -= 1
                    if not left:
                        break

    # ---- subtitles that came with the video -----------------------------
    def file_source(self, rec):
        stem = os.path.splitext(rec["path"])[0]
        for ext in (".en.srt", ".srt", ".en.vtt", ".vtt", ".ass"):
            if os.path.isfile(stem + ext):
                return ["-i", stem + ext]
        subs = self.media.probe(rec).get("subs") or []
        return ["-i", rec["path"], "-map", f"0:{subs[0]}"] if subs else None

    def file_cues(self, rec):
        with self.lock:
            if rec["id"] in self.file_subs:
                return self.file_subs[rec["id"]]
            self.file_subs[rec["id"]] = None
        threading.Thread(target=self._read_file_subs, args=(rec,), daemon=True).start()
        return None

    def _read_file_subs(self, rec):
        cues = []
        try:
            src = self.file_source(rec)
            if src:
                out = self.media.run([self.media.ffmpeg, "-nostdin", "-v", "error"] + src +
                                     ["-f", "srt", "pipe:1"], timeout=300).stdout
                cues = parse_srt(out or "")
        except (OSError, subprocess.SubprocessError, UnicodeDecodeError):
            pass
        self.file_subs[rec["id"]] = cues

    # ---- finished captions -----------------------------------------------
    def doc(self, rec):
        with self.lock:
            d = self.docs.get(rec["id"])
            if d is None or d["sig"] != rec["sig"]:
                try:
                    d = json.loads((self.texts / f"{rec['id']}.json").read_text())
                except (OSError, ValueError):
                    d = {}
                if d.get("sig") != rec["sig"]:
                    d = {"sig": rec["sig"], "cues": [], "done": {"en": [], "orig": []}}
                d["rev"] = 1
                self.docs[rec["id"]] = d
            return d

    def _save(self, vid):
        with self.lock:
            d = self.docs.get(vid)
            if d and d.pop("dirty", False):
                self.texts.mkdir(parents=True, exist_ok=True)
                self.store._save(self.texts / f"{vid}.json", d)

    # ---- asked for by the player, about once a second ----------------------
    def ask(self, rec, t, mode, rev):
        if mode == "file":
            cues = self.file_cues(rec)
            return {"state": "ready", "rev": 1, "covered": cues is not None, "cues": cues or []}
        out = {"state": self.state(), "hasFile": bool(self.file_source(rec))}
        if out["state"] != "ready":
            out["setup"] = dict(self.setup)
            out["size"] = sum(d[1] for d in self.downloads() or [])
            return out
        info = self.media.probe(rec)
        if not info["acodec"]:
            return {**out, "state": "silent"}
        tasks = ["en", "orig"] if mode == "both" else [mode]
        d = self.doc(rec)
        dur = info["duration"] or 0
        with self.lock:
            job = {"id": rec["id"], "path": rec["path"], "t": t, "dur": dur, "tasks": tasks}
            pending = any((next_gap(d["done"][k], t, dur) or (1e12,))[0] < min(dur, t + AHEAD) for k in tasks)
            if pending:
                self.last_ask = time.time()
            if pending or (self.proc and self.want):
                self._send(job, d)
            out["covered"] = all((next_gap(d["done"][k], t, dur) or (1e12,))[0] > t + 1 for k in tasks)
            out["rev"] = d["rev"]
            if rev != d["rev"]:
                out["cues"] = d["cues"]
        if self.failures >= 3:
            out["state"] = "broken"
        return out

    def _send(self, job, d):
        if self.media.closing or self.failures >= 3:
            return
        if self.proc is None or self.proc.poll() is not None:
            env = dict(os.environ, PYTHONPATH=str(self.home / "engine"), PYTHONDONTWRITEBYTECODE="1")
            log = open(self.home / "worker.log", "wb")
            self.proc = subprocess.Popen(
                [sys.executable, str(Path(__file__).resolve()), "--worker", str(self.home), self.media.ffmpeg],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=log, text=True, bufsize=1, env=env)
            log.close()
            self.media.track(self.proc)
            self.want = None
            threading.Thread(target=self._listen, args=(self.proc,), daemon=True).start()
            threading.Thread(target=self._idle_stop, args=(self.proc,), daemon=True).start()
        msg = dict(job)
        if not self.want or self.want["id"] != job["id"]:
            msg["done"] = d["done"]
        self.want = job
        try:
            self.proc.stdin.write(json.dumps(msg) + "\n")
            self.proc.stdin.flush()
        except (OSError, ValueError):
            pass

    def _listen(self, proc):
        good = False
        for line in proc.stdout:
            try:
                m = json.loads(line)
            except ValueError:
                continue
            good = True
            with self.lock:
                d = self.docs.get(m["id"])
                if not d:
                    continue
                for c in m.get("cues", []):
                    merge_cue(d["cues"], c)
                if "span" in m:
                    for k in m["tasks"]:
                        d["done"][k] = add_span(d["done"][k], *m["span"])
                d["dirty"] = True
                d["rev"] += 1
            if "span" in m:
                self._save(m["id"])
        code = proc.wait()
        with self.media.children_lock:
            self.media.children.discard(proc)
        with self.lock:
            if self.proc is proc:
                self.proc = None
                if code > 0 or code in (-4, -6, -8, -11):  # failed or crashed, not stopped by us
                    self.failures = 0 if good else self.failures + 1

    def _idle_stop(self, proc):
        while proc.poll() is None:
            if time.time() - self.last_ask > IDLE_STOP:
                self.stop(proc)
                return
            time.sleep(1)

    def stop(self, proc=None):
        with self.lock:
            if self.proc and (proc is None or proc is self.proc):
                self.proc.kill()
                self.proc = None
                self.want = None


def merge_cue(cues, c):
    """Add a cue, or add its text to the same cue made for the other language."""
    for o in reversed(cues):
        if abs(o["s"] - c["s"]) < 0.02 and abs(o["e"] - c["e"]) < 0.02:
            o.update({k: v for k, v in c.items() if v})
            return
        if o["e"] < c["s"] - 30:
            break
    for k in ("en", "orig"):  # a stretch done again after a jump replaces what was there
        if c.get(k):
            for o in cues:
                if k in o and min(o["e"], c["e"]) - max(o["s"], c["s"]) > 0.5 * min(o["e"] - o["s"], c["e"] - c["s"]):
                    del o[k]
    cues[:] = [o for o in cues if o.get("en") or o.get("orig")]
    cues.append(c)
    cues.sort(key=lambda x: x["s"])


def parse_srt(text):
    cues = []
    ts = r"(\d+):(\d\d):(\d\d)[,.](\d{3})"
    for block in re.split(r"\r?\n\s*\r?\n", text):
        m = re.search(ts + r"\s*-->\s*" + ts + r"[^\n]*\n(.*)", block, re.S)
        if not m:
            continue
        g = [int(x) for x in m.groups()[:8]]
        body = re.sub(r"<[^>]*>|\{\\[^}]*\}", "", m.group(9)).replace("\\N", "\n").strip()
        if body:
            cues.append({"s": g[0] * 3600 + g[1] * 60 + g[2] + g[3] / 1000,
                         "e": g[4] * 3600 + g[5] * 60 + g[6] + g[7] / 1000, "file": body})
    return cues


# ===================================================================== worker
WINDOW = 24.0       # seconds of audio looked at in one go
MAX_UTT = 11.0      # longest stretch handed to the model at once
# Things Whisper makes up over music and noise, never worth showing.
MADE_UP = re.compile(r"amara\.org|subtitles by|subtitled by|sous-titr|untertitel (der|von|im)|subtítulos (por|realizados)|"
                     r"legendas pela|字幕|ご視聴ありがとうございました", re.I)


def looped(text):
    """True for the 'la la la la' or 'I'm going to, I'm going to…' loops a model falls into."""
    t = re.sub(r"\s+", " ", text.strip().lower())
    return bool(re.search(r"(.{1,40}?)\1{5,}", t)) or bool(re.search(r"(.{12,80}?)\1{2,}", t))


def split_cue(text, s, e):
    """Break a long line into cues of at most about two lines, timed by length."""
    text = re.sub(r"\s+", " ", text).strip()
    wide = sum(1 for ch in text if ord(ch) > 0x2E7F) > len(text) / 3
    limit = 38 if wide else 84
    if len(text) <= limit:
        return [(s, e, text)]
    n = -(-len(text) // limit)
    out, start = [], 0
    for i in range(1, n + 1):
        cut = len(text)
        if i < n:
            goal = start + (len(text) - start) // (n - i + 1)
            best = None
            for j in range(max(start + 1, goal - limit // 2), min(len(text) - 1, goal + limit // 2)):
                ch = text[j - 1]
                rank = 0 if ch in ".?!。？！" else 1 if ch in ",;:、，" else 2 if text[j] == " " else 3 if wide else 9
                score = (rank * 14 + abs(j - goal), j)
                if rank < 9 and (best is None or score < best):
                    best = score
            cut = best[1] if best else goal
        out.append((start, cut))
        start = cut
    total = len(text)
    return [(s + (e - s) * a / total, s + (e - s) * b / total, text[a:b].strip()) for a, b in out if text[a:b].strip()]


class Worker:
    def __init__(self, home, ffmpeg):
        import numpy
        import sherpa_onnx
        self.np, self.so = numpy, sherpa_onnx
        self.home, self.ffmpeg = home, ffmpeg
        self.threads = max(1, min(4, (os.cpu_count() or 2) - 1))
        self.size = "small"
        self.cost = []              # recent (model seconds, audio seconds)
        self.recs = {}
        self.loading = threading.Lock()
        self.langs = {}             # language -> seconds heard so far in this title
        c = sherpa_onnx.SpokenLanguageIdentificationConfig(
            whisper=sherpa_onnx.SpokenLanguageIdentificationWhisperConfig(
                encoder=f"{home}/base-encoder.int8.onnx", decoder=f"{home}/base-decoder.int8.onnx"),
            num_threads=self.threads)
        self.lid = sherpa_onnx.SpokenLanguageIdentification(c)
        self.job, self.job_id, self.done = None, None, {}
        self.cond = threading.Condition()

    # ---- models ----------------------------------------------------------
    def model(self, task):
        with self.loading:
            return self._model(task)

    def _model(self, task):
        key = (self.size, task)
        if key not in self.recs:
            p = f"{self.home}/{self.size}"
            self.recs[key] = self.so.OfflineRecognizer.from_whisper(
                encoder=p + "-encoder.int8.onnx", decoder=p + "-decoder.int8.onnx", tokens=p + "-tokens.txt",
                language="", task="translate" if task == "en" else "transcribe", num_threads=self.threads)
        return self.recs[key]

    def decode(self, x, task, lang=""):
        rec = self.model(task)
        st = rec.create_stream()
        st.set_option("max_tokens_per_second", "20")
        if lang:
            st.set_option("language", lang)
        st.accept_waveform(RATE, x)
        t0 = time.time()
        rec.decode_stream(st)
        self.cost = (self.cost + [(time.time() - t0, len(x) / RATE)])[-8:]
        r = st.result
        return r.text.strip(), r.lang.strip("<|>")

    def language(self, x):
        st = self.lid.create_stream()
        st.accept_waveform(RATE, x)
        return self.lid.compute(st)

    # ---- finding who speaks what, when --------------------------------------
    def speech(self, x):
        """Stretches of speech in x, as (start, end) samples, split at every short pause."""
        so = self.so
        c = so.VadModelConfig()
        c.silero_vad.model = f"{self.home}/silero_vad.onnx"
        c.silero_vad.min_silence_duration = 0.12
        c.silero_vad.min_speech_duration = 0.2
        c.silero_vad.max_speech_duration = MAX_UTT
        c.sample_rate = RATE
        v = so.VoiceActivityDetector(c, buffer_size_in_seconds=60)
        out = []

        def drain():
            while not v.empty():
                out.append((v.front.start, v.front.start + len(v.front.samples)))
                v.pop()
        for i in range(0, len(x) - 511, 512):
            v.accept_waveform(x[i:i + 512])
            drain()
        v.flush()
        drain()
        return out

    def quietest(self, x, a, b):
        """Sample index of the quietest moment between a and b."""
        n = 480
        frames = x[a:a + max(n, (b - a) // n * n)]
        frames = frames[:len(frames) // n * n].reshape(-1, n)
        if len(frames) < 3:
            return (a + b) // 2
        e = self.np.convolve((frames ** 2).mean(1), self.np.ones(3) / 3, "same")
        return a + int(e[1:-1].argmin() + 1) * n + n // 2

    def utterances(self, x, longest=MAX_UTT):
        """Split speech into stretches that are each in one language.

        Whisper decides on one language per call and silently drops, or garbles,
        whatever is in another. So the language is checked every two seconds or
        so, speech is cut where it changes, and only neighbours in the same
        language are joined up again (longer stretches translate better).
        A wrong cut costs a little context; a missed one loses words, so
        doubtful cases are cut.
        """
        pieces = []  # [start, end, language, how many checks agreed]
        for a, b in self.speech(x):
            n = max(1, round((b - a) / (2.0 * RATE)))
            edges = [a + (b - a) * i // n for i in range(n + 1)]
            win = [[p, q, self.language(x[p:q])] for p, q in zip(edges, edges[1:])]
            for i in range(1, len(win) - 1):  # one odd check between two that agree
                if win[i - 1][2] == win[i + 1][2] != win[i][2]:
                    win[i][2] = win[i - 1][2]
            runs = []
            for p, q, lang in win:
                if runs and runs[-1][2] == lang:
                    runs[-1][1] = q
                    runs[-1][3] += 1
                else:
                    runs.append([p, q, lang, 1])
            for r, s in zip(runs, runs[1:]):  # move each cut to the nearest pause
                cut = self.quietest(x, max(r[0] + RATE // 2, r[1] - RATE), min(s[1] - RATE // 2, s[0] + RATE))
                r[1] = s[0] = cut
            pieces += runs
        for o, p, q in zip(pieces, pieces[1:], pieces[2:]):
            # A single short sound between two stretches of one language belongs to them.
            if o[2] == q[2] != p[2] and p[3] == 1 and p[1] - p[0] < 1.3 * RATE and \
                    max(p[0] - o[1], q[0] - p[1]) < 0.5 * RATE:
                p[2] = o[2]
        out = []
        for p in pieces:
            o = out[-1] if out else None
            if o and o[2] == p[2] and p[0] - o[1] < 0.7 * RATE and p[1] - o[0] < longest * RATE:
                o[1], o[3] = p[1], o[3] + p[3]
            else:
                out.append(list(p))
        return out

    # ---- turning it into captions ------------------------------------------
    def caption(self, x, lang, checks, tasks):
        """{'l': language, 'en': text, 'orig': text} for one utterance."""
        secs = len(x) / RATE
        out = {}
        force = lang if checks >= 2 else ""
        main = max(self.langs, key=self.langs.get) if self.langs else ""
        for task in tasks:
            if task == "orig" and out.get("l") == "en":
                out["orig"] = out["en"]
                continue
            text, got = self.decode(x, task, force)
            if not force and got != lang and got not in self.langs and got != "en":
                # Two opinions that differ, on a language not heard here before:
                # a short sound was misjudged. Trust what this title has been speaking.
                # …unless it keeps switching anyway; then trust the closer look.
                again = lang if lang in self.langs or not main or len(self.langs) > 2 else main
                text, got = self.decode(x, task, again)
            force = got
            out["l"] = got
            if not re.search(r"\w", text) or looped(text) or MADE_UP.search(text) or \
                    (secs < 1.2 and len(text) > 60):
                text = ""
            out[task] = text
        if out.get("en") or out.get("orig"):
            self.langs[out["l"]] = self.langs.get(out["l"], 0) + (secs if checks >= 2 else secs / 4)
        return out

    def audio(self, path, start, secs):
        r = subprocess.run([self.ffmpeg, "-nostdin", "-v", "error", "-ss", f"{start:.3f}", "-i", path,
                            "-map", "0:a:0", "-t", f"{secs:.3f}", "-ac", "1", "-ar", str(RATE), "-f", "f32le", "pipe:1"],
                           stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        x = self.np.frombuffer(r.stdout[:len(r.stdout) // 4 * 4], dtype="<f4").copy()
        peak = float(abs(x).max()) if len(x) else 0.0
        return x * min(20.0, 0.7 / peak) if peak > 0.001 else x  # quiet recordings

    # ---- the job loop --------------------------------------------------------
    def read(self):
        for line in sys.stdin:
            with self.cond:
                m = json.loads(line)
                if m["id"] != self.job_id:
                    self.langs = {}
                if "done" in m:
                    self.done = m["done"]
                self.job, self.job_id = m, m["id"]
                self.cond.notify()
        os._exit(0)  # the server is gone

    def next_task(self):
        """(job, start, limit, tasks) for the most useful gap, or None."""
        j = self.job
        if not j:
            return None
        gaps = {k: next_gap(self.done[k], max(0.0, j["t"] - 0.5), j["dur"]) for k in j["tasks"]}
        gaps = {k: g for k, g in gaps.items() if g and g[0] < j["t"] + AHEAD}
        if not gaps:
            return None
        start = min(g[0] for g in gaps.values())
        tasks = [k for k in j["tasks"] if k in gaps and gaps[k][0] < start + 0.05]
        limit = min(gaps[k][1] for k in tasks)
        return j, start, limit, tasks

    def stale(self, job, start, end):
        """True when the player has moved somewhere this chunk doesn't help with."""
        j = self.job
        return j["id"] != job["id"] or j["tasks"] != job["tasks"] or not (start - AHEAD <= j["t"] <= end)

    def send(self, **m):
        sys.stdout.write(json.dumps(m) + "\n")
        sys.stdout.flush()

    def finish(self, job, a, b, tasks):
        with self.cond:
            if self.job_id == job["id"]:
                for k in tasks:
                    self.done[k] = add_span(self.done[k], a, b)
        self.send(id=job["id"], span=[round(a, 3), round(b, 3)], tasks=tasks)

    def run(self):
        threading.Thread(target=self.read, daemon=True).start()
        with self.cond:
            while not self.job:
                self.cond.wait()
            first = self.job["tasks"][0]
        threading.Thread(target=self.model, args=(first,), daemon=True).start()  # load while listening
        while True:
            with self.cond:
                todo = self.next_task()
                if not todo:
                    self.cond.wait(5)
                    continue
            self.chunk(*todo)

    def chunk(self, job, start, limit, tasks):
        # The first look after a jump is short, so captions show up quickly.
        fresh = not any(abs(y - start) < 0.1 for k in tasks for _, y in self.done[k])
        end = min(limit, start + (8.0 if fresh else WINDOW))
        x = self.audio(job["path"], start, end - start)
        if len(x) < RATE // 5:
            return self.finish(job, start, end, tasks)
        utts = self.utterances(x, 5.0 if fresh else MAX_UTT)
        # Speech still going at the end of this chunk is left for the next one,
        # so nobody is cut off mid-sentence.
        if utts and end < limit - 0.1 and utts[-1][1] > len(x) - 0.25 * RATE and utts[-1][0] > 0.2 * len(x):
            end = start + utts.pop()[0] / RATE - 0.1
        missed = start
        for a, b, lang, checks in utts:
            if self.stale(job, start, end):
                return None
            if start + b / RATE < self.job["t"] - 0.5 and start + a / RATE > job["t"] - 1:
                # Playback got past this one while others were being worked out:
                # what comes next matters more. It's picked up if you go back.
                missed = start + b / RATE
                continue
            pad = int(0.15 * RATE)
            c = self.caption(x[max(0, a - pad):b + pad], lang, checks, tasks)
            s, e = start + a / RATE, start + b / RATE
            self.emit(job, s, e, c)
            if self.job["t"] < e + 60:
                self.keep_up(tasks)
        if missed < end:
            self.finish(job, missed, end, tasks)

    def emit(self, job, s, e, c):
        e = max(e, s + 0.9)
        cues = []
        for k in ("en", "orig"):
            if c.get(k):
                cues += [{"s": round(a, 2), "e": round(b, 2), "l": c["l"], k: t} for a, b, t in split_cue(c[k], s, e)]
        if cues:
            self.send(id=job["id"], cues=cues)

    def keep_up(self, tasks):
        """On a slow computer, drop to the smaller model before captions fall behind."""
        spent, heard = map(sum, zip(*self.cost)) if self.cost else (0, 1)
        if self.size == "small" and len(self.cost) >= 4 and heard > 8 and spent * len(tasks) / heard > 0.8:
            self.size, self.recs, self.cost = "base", {}, []


if __name__ == "__main__" and len(sys.argv) == 4 and sys.argv[1] == "--worker":
    try:
        os.nice(10)
    except OSError:
        pass
    Worker(sys.argv[2], sys.argv[3]).run()
