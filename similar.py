"""Home Studio similar videos: finds videos that look alike, on this computer.

* `Similar` runs inside the server. While the site is open it takes a dozen
  still frames from each video, once, and has them described by an image model
  (CLIP) that ships in engine/. Nothing is ever downloaded or sent anywhere.
* `python3 similar.py --worker ...` is that model: a separate low-priority
  process that ends when every video is done, so its memory is given back.

What is kept per video is a few hundred numbers for each frame (about 8 KB in
all), never the pictures. Titles and folders are not looked at.
"""
import base64
import ctypes
import json
import os
import platform
import struct
import subprocess
import sys
import threading
import time
from array import array
from operator import mul
from pathlib import Path

HERE = Path(__file__).resolve().parent
ENGINE = HERE / "engine"
MODEL = ENGINE / "clip-vit-b16.onnx"
VERSION = 1         # raise this when the model or the way frames are picked changes
FRAMES = 12         # looked at per video
SIDE = 224          # what the model takes, in pixels
FRAME_BYTES = SIDE * SIDE * 3
DIM = 512
SHORTLIST = 60      # compared scene by scene, after a quick look at the averages
RESULTS = 24


def library() -> Path:
    ext = "dylib" if sys.platform == "darwin" else "so"
    system = "darwin" if sys.platform == "darwin" else "linux"
    machine = {"aarch64": "arm64", "AMD64": "x86_64"}.get(platform.machine(), platform.machine())
    return ENGINE / f"libonnxruntime-{system}-{machine}.{ext}"


def dot(a, b):
    return sum(map(mul, a, b))


def unit(v):
    n = dot(v, v) ** 0.5 or 1.0
    return array("f", [x / n for x in v])


# ===================================================================== server
class Similar:
    def __init__(self, store, media):
        self.store, self.media = store, media
        self.path = store.data_dir / "similar.jsonl"
        self.lock = threading.RLock()
        self.known = {}         # video id -> (file signature, [one unit vector per frame])
        self.now = None         # the video being watched: looked at before the others
        self.ready = {}         # centred vectors, rebuilt when `known` changes
        self.ready_for = None
        self.changes = 0
        self.proc = None
        self.failures = 0
        self.wake = threading.Event()

    # ---- what's known so far --------------------------------------------
    def _load(self):
        lines = 0
        try:
            with open(self.path) as f:
                for line in f:
                    lines += 1
                    try:
                        m = json.loads(line)
                        if m["v"] != VERSION:
                            continue
                        raw = array("b", base64.b64decode(m["f"]))
                        self.known[m["id"]] = (m["sig"], [unit(raw[i:i + DIM]) for i in range(0, len(raw), DIM)])
                    except (ValueError, KeyError):
                        continue  # a line cut off by a power cut, say
        except OSError:
            return
        if lines > len(self.known) + 50:  # drop outdated lines now and then
            tmp = self.path.with_suffix(".tmp")
            with open(tmp, "w") as f:
                for vid, (sig, vecs) in self.known.items():
                    f.write(self._line(vid, sig, vecs))
            tmp.replace(self.path)

    @staticmethod
    def _line(vid, sig, vecs):
        out = array("b")
        for v in vecs:
            top = max(map(abs, v)) or 1.0
            out.extend(round(x / top * 127) for x in v)
        return json.dumps({"id": vid, "sig": sig, "v": VERSION, "f": base64.b64encode(out.tobytes()).decode()}) + "\n"

    def _learn(self, rec, vecs):
        with self.lock:
            self.known[rec["id"]] = (rec["sig"], vecs)
            self.changes += 1
            with open(self.path, "a") as f:
                f.write(self._line(rec["id"], rec["sig"], vecs))

    def _missing(self, rec):
        k = self.known.get(rec["id"])
        return k is None or k[0] != rec["sig"]

    # ---- looking at the videos --------------------------------------------
    def supported(self):
        return bool(self.media.ffmpeg) and library().exists() and MODEL.exists()

    def start(self):
        if self.store.config.get("similar", True) and self.supported():
            threading.Thread(target=self._run, daemon=True).start()

    def _next(self):
        videos = self.store.videos
        now = videos.get(self.now)
        if now and self._missing(now):
            return now
        return next((r for r in list(videos.values()) if self._missing(r)), None)

    def _run(self):
        self._load()
        while not self.media.closing and self.failures < 3:
            rec = self._next()
            if rec is None:
                self._stop_worker()
                self.wake.wait(5)
                self.wake.clear()
                continue
            try:
                frames = self.frames(rec)
            except (OSError, subprocess.SubprocessError):
                frames = []
            if self.media.closing:
                return
            if not frames:
                self._learn(rec, [])  # unreadable: don't try again until the file changes
                continue
            try:
                vecs = self._describe(frames)
            except (OSError, ValueError, struct.error):
                self._stop_worker()
                self.failures += 1
                continue
            self.failures = 0
            self._learn(rec, vecs)
        self._stop_worker()

    def frames(self, rec):
        """Up to FRAMES raw pictures spread over the whole video."""
        dur = self.media.probe(rec)["duration"]
        look = f"scale={SIDE}:{SIDE}:force_original_aspect_ratio=increase:flags=bicubic,crop={SIDE}:{SIDE},format=rgb24"
        base = ["nice", "-n", "15", self.media.ffmpeg, "-nostdin", "-v", "error", "-threads", "2"]
        tail = ["-an", "-sn", "-dn", "-f", "rawvideo", "pipe:1"]
        if dur > 60:
            # Jump to each spot and take the nearest complete picture: quick, however long the video.
            raw = b""
            for i in range(FRAMES):
                if self.media.closing:
                    return []
                t = dur * (i + 0.5) / FRAMES
                raw += self.media.run(base + ["-noaccurate_seek", "-ss", f"{t:.2f}", "-i", rec["path"], "-map", "0:v:0",
                                              "-frames:v", "1", "-vf", look] + tail, timeout=30, text=False).stdout or b""
        else:
            rate = f"fps={FRAMES / dur:.5f}," if dur > 0.5 else ""
            raw = self.media.run(base + ["-i", rec["path"], "-map", "0:v:0", "-frames:v", str(FRAMES), "-vf", rate + look]
                                 + tail, timeout=60, text=False).stdout or b""
        pics = [raw[i:i + FRAME_BYTES] for i in range(0, len(raw) - FRAME_BYTES + 1, FRAME_BYTES)]
        # Black or blank frames say nothing about a video, and would make unrelated ones look alike.
        return [p for p in pics if not self.blank(p)]

    @staticmethod
    def blank(pic):
        s = pic[1::997]
        mean = sum(s) / len(s)
        return sum((x - mean) ** 2 for x in s) / len(s) < 30

    def _describe(self, frames):
        if self.proc is None or self.proc.poll() is not None:
            self.proc = subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "--worker", str(library()), str(MODEL)],
                                         stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
            self.media.track(self.proc)
        p = self.proc
        p.stdin.write(struct.pack("<I", len(frames)) + b"".join(frames))
        p.stdin.flush()
        want = len(frames) * DIM * 4
        raw = p.stdout.read(want)
        if len(raw) != want:
            raise ValueError("the image model stopped")
        a = array("f", raw)
        return [unit(a[i:i + DIM]) for i in range(0, len(a), DIM)]

    def _stop_worker(self):
        p, self.proc = self.proc, None
        if p:
            p.kill()
            p.wait()
            p.stdin.close()
            p.stdout.close()
            with self.media.children_lock:
                self.media.children.discard(p)

    # ---- comparing ---------------------------------------------------------
    def _centred(self):
        """Every video's vectors with the library's own average taken out.

        All pictures share a lot in CLIP's eyes, above all within one person's
        library. Without that common part, what's left is what sets a video apart.
        """
        with self.lock:
            stamp = (self.changes, self.store.last_scan)
            if self.ready_for == stamp:
                return self.ready
            videos = self.store.videos
            known = {i: k[1] for i, k in self.known.items() if i in videos and k[1] and k[0] == videos[i]["sig"]}
            n, old = len(known), self.ready
            # Moving the average a hair for each new video isn't worth redoing everything.
            if old and old["n"] >= 50 and old["n"] * 0.9 < n < old["n"] * 1.1:
                common = old["common"]
            else:
                means = [[sum(c) / len(v) for c in zip(*v)] for v in known.values()]
                common = [sum(c) / (n + 10) for c in zip(*means)]  # + 10: go easy in a small library
            out = {"n": n, "common": common, "scenes": {}, "whole": {}}
            if old and old["common"] is common:
                out["n"] = old["n"]
            for i, vecs in known.items():
                if old and old["common"] is common and i in old["scenes"] and old["src"][i] is vecs:
                    out["scenes"][i], out["whole"][i] = old["scenes"][i], old["whole"][i]
                    continue
                s = [unit([x - c for x, c in zip(v, common)]) for v in vecs]
                out["scenes"][i] = s
                out["whole"][i] = unit([sum(c) for c in zip(*s)])
            out["src"] = known
            self.ready, self.ready_for = out, stamp
            return out

    def rank(self, vid):
        r = self._centred()
        if vid not in r["whole"]:
            return []
        me, mine = r["whole"][vid], r["scenes"][vid]
        quick = sorted(((dot(me, v), i) for i, v in r["whole"].items() if i != vid), reverse=True)[:SHORTLIST]
        out = []
        for whole, i in quick:
            # Each scene is matched with the most similar one in the other video, both
            # ways round, so shared scenes count wherever in the video they are.
            grid = [[dot(a, b) for b in r["scenes"][i]] for a in mine]
            there = sum(map(max, grid)) / len(grid)
            back = sum(map(max, zip(*grid))) / len(grid[0])
            out.append((whole + (there + back) / 2, i))
        return [i for _, i in sorted(out, reverse=True)[:RESULTS]]

    def ask(self, rec):
        if not self.store.config.get("similar", True):
            return {"state": "off"}
        if not self.supported():
            return {"state": "unsupported"}
        self.now = rec["id"]
        self.wake.set()
        videos = list(self.store.videos.values())
        done = sum(not self._missing(r) for r in videos)
        out = {"done": done, "total": len(videos), "ids": []}
        if self._missing(rec):
            out["state"] = "broken" if self.failures >= 3 else "looking"
        elif not self.known[rec["id"]][1]:
            out["state"] = "unreadable"
        else:
            out["state"] = "ready"
            out["ids"] = self.rank(rec["id"])
        return out


# ===================================================================== worker
class Model:
    """The few calls needed from ONNX Runtime's C interface, so no Python packages are."""

    # Positions in the OrtApi table; they never move between versions.
    ERROR, ENV, SESSION, RUN, OPTIONS, OPTIMIZE, THREADS, TENSOR, DATA, MEMORY, FREE_STATUS, FREE_VALUE = \
        2, 3, 7, 9, 10, 23, 24, 49, 51, 69, 93, 96

    def __init__(self, lib, model, threads):
        class Base(ctypes.Structure):
            _fields_ = [("get", ctypes.CFUNCTYPE(ctypes.c_void_p, ctypes.c_uint32)), ("version", ctypes.c_void_p)]
        self.lib = ctypes.CDLL(lib)
        self.lib.OrtGetApiBase.restype = ctypes.POINTER(Base)
        self.api = ctypes.cast(self.lib.OrtGetApiBase().contents.get(16), ctypes.POINTER(ctypes.c_void_p))
        P = ctypes.c_void_p
        env, opts, self.session, self.mem = P(), P(), P(), P()
        self.call(self.ENV, ctypes.c_int(3), ctypes.c_char_p(b"homestudio"), ctypes.byref(env))
        self.call(self.OPTIONS, ctypes.byref(opts))
        self.call(self.THREADS, opts, ctypes.c_int(threads))
        self.call(self.OPTIMIZE, opts, ctypes.c_int(99))
        self.call(self.SESSION, env, ctypes.c_char_p(os.fsencode(model)), opts, ctypes.byref(self.session))
        self.call(self.MEMORY, ctypes.c_int(1), ctypes.c_int(0), ctypes.byref(self.mem))
        # Pixel value -> what the model expects, per colour.
        self.tables = [[(i / 255 - m) / s for i in range(256)] for m, s in
                       ((0.48145466, 0.26862954), (0.4578275, 0.26130258), (0.40821073, 0.27577711))]

    def call(self, index, *args):
        # Every argument is passed as an explicit ctypes object, so none gets cut to 32 bits.
        status = ctypes.CFUNCTYPE(ctypes.c_void_p, *[type(a) if not hasattr(a, "_obj") else ctypes.c_void_p for a in args])(
            self.api[index])(*[a if not hasattr(a, "_obj") else ctypes.cast(a, ctypes.c_void_p) for a in args])
        if status:
            text = ctypes.CFUNCTYPE(ctypes.c_char_p, ctypes.c_void_p)(self.api[self.ERROR])(status)
            raise RuntimeError(text.decode("utf-8", "replace"))

    def describe(self, pic):
        x = array("f")
        for c, table in enumerate(self.tables):
            x.extend(map(table.__getitem__, pic[c::3]))
        buf = (ctypes.c_float * len(x)).from_buffer(x)
        shape = (ctypes.c_int64 * 4)(1, 3, SIDE, SIDE)
        P = ctypes.c_void_p
        value, result, data = P(), P(), P()
        self.call(self.TENSOR, self.mem, ctypes.cast(buf, P), ctypes.c_size_t(len(x) * 4), ctypes.cast(shape, P),
                  ctypes.c_size_t(4), ctypes.c_int(1), ctypes.byref(value))
        free = ctypes.CFUNCTYPE(None, P)(self.api[self.FREE_VALUE])
        try:
            names_in, names_out = (ctypes.c_char_p * 1)(b"pixel_values"), (ctypes.c_char_p * 1)(b"output")
            self.call(self.RUN, self.session, P(None), ctypes.cast(names_in, P), ctypes.byref(value), ctypes.c_size_t(1),
                      ctypes.cast(names_out, P), ctypes.c_size_t(1), ctypes.byref(result))
            self.call(self.DATA, result, ctypes.byref(data))
            return ctypes.string_at(data, DIM * 4)
        finally:
            free(value)
            if result:
                free(result)


def worker(lib, model):
    try:
        os.nice(15)
    except OSError:
        pass
    m = Model(lib, model, max(1, min(2, (os.cpu_count() or 2) // 2)))
    pipe, out = sys.stdin.buffer, sys.stdout.buffer
    while True:
        head = pipe.read(4)
        if len(head) < 4:
            return  # the server is gone
        for _ in range(struct.unpack("<I", head)[0]):
            pic = pipe.read(FRAME_BYTES)
            if len(pic) < FRAME_BYTES:
                return
            out.write(m.describe(pic))
        out.flush()


if __name__ == "__main__" and len(sys.argv) == 4 and sys.argv[1] == "--worker":
    worker(sys.argv[2], sys.argv[3])
