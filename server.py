#!/usr/bin/env python3
"""Home Reels: a private, local, Netflix-style player for your video folders.

Standard library only. Listens on 127.0.0.1 and makes no outside requests, except
the one-time caption download in captions.py when you click it.
Videos play in the browser: files the browser understands are served as they
are, everything else is repackaged or transcoded live by ffmpeg, so nothing
extra is stored except one small poster image per title.
"""
import argparse
import hashlib
import hmac
import secrets
import json
import os
import re
import shutil
import signal
import socket
import stat
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from captions import TEXT_SUBS, Captions
from similar import Similar

APP_NAME = "Home Reels"
VIDEO_EXTS = {".mp4", ".mkv", ".avi", ".mov", ".webm", ".flv", ".wmv", ".m4v", ".mpg", ".mpeg", ".ts",
              ".m2ts", ".mts", ".3gp", ".ogv", ".vob", ".dv"}
STATIC_DIR = Path(__file__).resolve().parent / "static"
DEFAULT_PORT = 8765
PROBE_VERSION = 4
INSTALL_CMD = "brew install" if sys.platform == "darwin" else "sudo apt install"

# What a browser can play straight from disk (checked again in the page).
DIRECT_CONTAINERS = {"mp4": "video/mp4", "m4v": "video/mp4", "mov": "video/mp4", "webm": "video/webm"}
H264_PROFILES = {"Baseline": "42", "Constrained Baseline": "42", "Main": "4d", "Extended": "58", "High": "64"}
BROWSER_PIXFMTS = {"yuv420p", "yuvj420p", "nv12"}
BROWSER_PIXFMTS_10 = BROWSER_PIXFMTS | {"yuv420p10le", "p010le"}
INTERLACED = {"tt", "bb", "tb", "bt"}
AAC = "mp4a.40.2"


def data_dirs() -> tuple:
    """Where the library, watch history and posters live now, and where they were
    when this was called Home Studio (up to 3.7)."""
    if sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
        return base / "HomeReels", base / "HomeStudio"
    base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    return base / "home-reels", base / "homestudio"


def default_data_dir() -> Path:
    new, old = data_dirs()
    if old.is_dir() and not new.exists():
        try:
            old.rename(new)
        except OSError:
            return old  # keep using it where it is rather than start empty
        print(f"{APP_NAME}: kept your folders and watch history from Home Studio.", flush=True)
    return new


def find_tool(name: str, configured: str = "") -> str:
    if configured and Path(configured).exists():
        return configured
    found = shutil.which(name)
    if found:
        return found
    for d in ("/opt/homebrew/bin", "/usr/local/bin", "/opt/local/bin", "/usr/bin"):
        p = Path(d) / name
        if p.exists():
            return str(p)
    return ""


class Store:
    """Config (library folders, options), the video index and watch history."""

    def __init__(self, data_dir: Path):
        self.data_dir = data_dir
        self.thumb_dir = data_dir / "thumbs"
        self.thumb_dir.mkdir(parents=True, exist_ok=True)
        try:
            data_dir.chmod(0o700)  # posters and watch history are for this user only
        except OSError:
            pass
        self.config_path = data_dir / "config.json"
        self.index_path = data_dir / "index.json"
        self.watch_path = data_dir / "watch.json"
        self.lock = threading.RLock()
        self.config = {
            "folders": [],
            "mpv_path": "",
            "ffmpeg_path": "",
            "reuse_mpv_window": True,
            "mpv_extra_args": [],
            "video_encoder": "",  # blank = best available (VideoToolbox on a Mac)
            "similar": True,      # look through the videos for the "similar videos" list
            "auto_quit": True,    # stop the server about a minute after the last tab closes
        }
        self.config.update(self._load(self.config_path, {}))
        self.videos = {}  # id -> record
        cached = self._load(self.index_path, {})
        self.meta_cache = cached.get("meta", {}) if isinstance(cached, dict) else {}
        self.watch = self._load(self.watch_path, {})
        self._watch_dirty = False
        self.scanning = False
        self.last_scan = 0.0

    @staticmethod
    def _load(path: Path, default):
        try:
            return json.loads(path.read_text())
        except (OSError, ValueError):
            return default

    def _save(self, path: Path, data):
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=1))
        tmp.replace(path)

    def save_config(self):
        with self.lock:
            self._save(self.config_path, self.config)

    def save_meta(self):
        with self.lock:
            self._save(self.index_path, {"meta": self.meta_cache})

    # ---- watch history -------------------------------------------------
    def started(self, vid: str):
        with self.lock:
            w = self.watch.setdefault(vid, {"plays": 0})
            w["counted"] = False
            w["last"] = time.time()
            self._watch_dirty = True

    def record_progress(self, vid: str, pos: float, dur: float):
        with self.lock:
            w = self.watch.setdefault(vid, {"plays": 0})
            w["pos"] = round(max(0.0, pos), 2)
            w["dur"] = round(dur or w.get("dur") or 0, 2)
            w["last"] = time.time()
            if dur and pos >= dur * 0.92:
                w["watched"] = True
                w["pos"] = 0.0
            if not w.get("counted") and pos > 10:
                w["plays"] = w.get("plays", 0) + 1
                w["counted"] = True
            self._watch_dirty = True

    def mark(self, vid: str, watched: bool):
        with self.lock:
            w = self.watch.setdefault(vid, {"plays": 0})
            w["watched"] = watched
            w["pos"] = 0.0
            self._watch_dirty = True

    def flush_watch(self):
        with self.lock:
            if self._watch_dirty:
                self._save(self.watch_path, self.watch)
                self._watch_dirty = False

    # ---- folders -------------------------------------------------------
    def add_folder(self, folder: str) -> str:
        p = Path(os.path.expanduser(folder.strip())).resolve()
        if not p.is_dir():
            raise ValueError(f"Not a folder: {p}")
        with self.lock:
            if str(p) not in self.config["folders"]:
                self.config["folders"].append(str(p))
                self.save_config()
        return str(p)

    def remove_folder(self, folder: str):
        with self.lock:
            self.config["folders"] = [f for f in self.config["folders"] if f != folder]
            self.save_config()

    # ---- scanning ------------------------------------------------------
    def scan(self):
        with self.lock:
            if self.scanning:
                return
            self.scanning = True
        try:
            found = {}
            for root in list(self.config["folders"]):
                root_p = Path(root)
                if not root_p.is_dir():
                    continue
                root_real = os.path.realpath(root)
                for dirpath, dirnames, filenames in os.walk(root_p):
                    dirnames[:] = [d for d in dirnames if not d.startswith(".")]
                    for fn in filenames:
                        if fn.startswith("."):
                            continue
                        ext = os.path.splitext(fn)[1].lower()
                        if ext not in VIDEO_EXTS:
                            continue
                        full = os.path.join(dirpath, fn)
                        try:
                            st = os.stat(full)
                            real = os.path.realpath(full)
                        except OSError:
                            continue
                        # Only regular files that really live inside this library
                        # folder (a symlink pointing elsewhere is skipped).
                        if not stat.S_ISREG(st.st_mode) or not (real == root_real or real.startswith(root_real + os.sep)):
                            continue
                        vid = hashlib.sha1(os.fsencode(full)).hexdigest()[:16]
                        rel = os.path.relpath(full, root_p)
                        parts = Path(rel).parts
                        found[vid] = {
                            "id": vid,
                            "path": full,
                            "root": root,
                            "rel": rel,
                            "name": os.path.splitext(fn)[0],
                            "ext": ext[1:],
                            "group": parts[0] if len(parts) > 1 else root_p.name,
                            "size": st.st_size,
                            "mtime": st.st_mtime,
                            "sig": f"{st.st_size}-{int(st.st_mtime)}",
                        }
            for vid, rec in found.items():
                m = self.meta_cache.get(vid)
                if m and m.get("sig") == rec["sig"] and m.get("v") == PROBE_VERSION:
                    rec["probe"] = m["probe"]
            with self.lock:
                self.videos = found
                self.last_scan = time.time()
        finally:
            with self.lock:
                self.scanning = False


# ---------------------------------------------------------------------------
def _num(x, default=0.0):
    try:
        return float(x)
    except (TypeError, ValueError):
        return default


def _rate(s):
    try:
        a, b = str(s).split("/")
        return float(a) / float(b) if float(b) else 0.0
    except (ValueError, ZeroDivisionError):
        return _num(s)


def video_codec_string(v) -> str:
    """RFC 6381 codec string for a video stream, or '' if browsers can't take it."""
    codec, pix = v.get("codec_name"), v.get("pix_fmt", "")
    level = int(_num(v.get("level"), 0))
    if codec == "h264" and pix in BROWSER_PIXFMTS:
        prof = H264_PROFILES.get(v.get("profile", ""))
        if prof and level > 0:
            constraint = "e0" if v.get("profile") == "Constrained Baseline" else "00"
            return f"avc1.{prof}{constraint}{level:02x}"
    if codec == "hevc" and pix in BROWSER_PIXFMTS_10:
        main10 = "10" in v.get("profile", "") or "10" in pix
        return f"hvc1.{2 if main10 else 1}.{4 if main10 else 6}.L{max(level, 30)}.B0"
    if codec == "vp9" and pix in BROWSER_PIXFMTS_10:
        return "vp09.02.10.10" if "10" in pix else "vp09.00.10.08"
    if codec == "vp8" and pix in BROWSER_PIXFMTS:
        return "vp8"
    if codec == "av1" and pix in BROWSER_PIXFMTS_10:
        return "av01.0.08M.10" if "10" in pix else "av01.0.08M.08"
    return ""


class Media:
    """ffprobe info, poster frames and live streams."""

    def __init__(self, store: Store):
        self.store = store
        self.pool = ThreadPoolExecutor(max_workers=max(2, min(4, (os.cpu_count() or 2))))
        self.inflight = {}
        self.inflight_lock = threading.Lock()
        self.slots = {}  # "player" / "preview" / "hero" -> running ffmpeg
        self.slots_lock = threading.Lock()
        self.children = set()  # every ffmpeg/ffprobe we start, so quitting can stop them all
        self.children_lock = threading.Lock()
        self.closing = False
        self._encoder = None

    def run(self, cmd, timeout, text=True):
        """subprocess.run, but tracked so a quit never leaves anything behind."""
        if self.closing:
            return subprocess.CompletedProcess(cmd, 1, "" if text else b"", "")
        proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL, text=text)
        with self.children_lock:
            self.children.add(proc)
        try:
            out, _ = proc.communicate(timeout=timeout)
            return subprocess.CompletedProcess(cmd, proc.returncode, out, "")
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
            raise
        finally:
            with self.children_lock:
                self.children.discard(proc)

    def track(self, proc):
        with self.children_lock:
            self.children.add(proc)

    def stop_all(self):
        self.closing = True
        with self.children_lock:
            procs = list(self.children)
        with self.slots_lock:
            procs += list(self.slots.values())
        for proc in procs:
            if proc.poll() is None:
                proc.kill()
        for proc in procs:
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                pass

    @property
    def ffmpeg(self):
        return find_tool("ffmpeg", self.store.config.get("ffmpeg_path", ""))

    @property
    def ffprobe(self):
        ff = self.ffmpeg
        if ff:
            sib = Path(ff).with_name("ffprobe")
            if sib.exists():
                return str(sib)
        return find_tool("ffprobe")

    def encoder(self) -> str:
        if self._encoder is None:
            want = self.store.config.get("video_encoder") or ""
            try:
                out = self.run([self.ffmpeg, "-hide_banner", "-encoders"], timeout=10).stdout
            except (OSError, subprocess.SubprocessError):
                out = ""
            names = set(re.findall(r"^\s*V\S*\s+(\S+)", out, re.M))
            self._encoder = ""
            for cand in ([want] if want else []) + ["h264_videotoolbox", "libx264"]:
                if cand in names:
                    self._encoder = cand
                    break
        return self._encoder

    # ---- probing -------------------------------------------------------
    def probe(self, rec) -> dict:
        if rec.get("probe"):
            return rec["probe"]
        info = {"duration": 0.0, "start": 0.0, "fps": 30.0, "width": 0, "height": 0, "interlaced": False,
                "vcodec": "", "acodec": "", "video": "", "direct": "", "copy": "", "early": False, "subs": []}
        if self.ffprobe:
            try:
                out = self.run(
                    [self.ffprobe, "-v", "error", "-of", "json", "-show_entries",
                     "format=duration,start_time,format_name:stream=index,codec_type,codec_name,profile,level,"
                     "pix_fmt,width,height,avg_frame_rate,r_frame_rate,field_order,has_b_frames:stream_disposition=attached_pic",
                     rec["path"]], timeout=30).stdout
                data = json.loads(out or "{}")
            except (subprocess.SubprocessError, ValueError, OSError):
                data = {}
            fmt = data.get("format", {})
            streams = data.get("streams", [])
            v = next((s for s in streams if s.get("codec_type") == "video"
                      and not (s.get("disposition") or {}).get("attached_pic")), None)
            a = next((s for s in streams if s.get("codec_type") == "audio"), None)
            info["duration"] = _num(fmt.get("duration"))
            info["start"] = _num(fmt.get("start_time"))
            if v:
                info["vcodec"] = v.get("codec_name", "")
                info["width"], info["height"] = v.get("width", 0), v.get("height", 0)
                fps = _rate(v.get("avg_frame_rate"))
                if not (1 <= fps <= 240):
                    fps = _rate(v.get("r_frame_rate"))
                info["fps"] = fps if 1 <= fps <= 240 else 30.0
                info["interlaced"] = v.get("field_order") in INTERLACED
                info["video"] = video_codec_string(v)
                # With B-frames, ffmpeg seeks a little early in everything but MP4 and MOV.
                info["early"] = bool(v.get("has_b_frames")) and "mp4" not in fmt.get("format_name", "")
            if a:
                info["acodec"] = a.get("codec_name", "")
            info["subs"] = [s["index"] for s in streams if s.get("codec_type") == "subtitle"
                            and s.get("codec_name") in TEXT_SUBS]
            ext, vstr, ac = rec["ext"], info["video"], info["acodec"]
            # Direct: the file as it is, no work at all.
            mime = DIRECT_CONTAINERS.get(ext)
            if vstr and mime:
                webm = mime == "video/webm"
                if webm == vstr.startswith(("vp", "av01")) or (not webm and vstr.startswith("av01")):
                    amap = {"aac": AAC, "mp3": "mp4a.6b", "alac": "alac", "flac": "flac",
                            "opus": "opus", "vorbis": "vorbis"}
                    if not ac:
                        info["direct"] = f'{mime}; codecs="{vstr}"'
                    elif ac in amap and webm == (ac in ("opus", "vorbis")):
                        info["direct"] = f'{mime}; codecs="{vstr}, {amap[ac]}"'
            # Copy: same video in a new wrapper (audio made AAC). Costs almost nothing.
            if vstr.startswith(("avc1", "hvc1")):
                info["copy"] = vstr
        rec["probe"] = info
        with self.store.lock:
            self.store.meta_cache[rec["id"]] = {"sig": rec["sig"], "v": PROBE_VERSION, "probe": info}
        return info

    def _once(self, key, fn):
        """Run fn once per key even if many requests ask at the same time."""
        with self.inflight_lock:
            fut = self.inflight.get(key)
            if fut is None:
                fut = self.pool.submit(fn)
                self.inflight[key] = fut
        try:
            return fut.result(timeout=60)
        finally:
            with self.inflight_lock:
                if self.inflight.get(key) is fut and fut.done():
                    del self.inflight[key]

    def thumb(self, rec) -> Path:
        out = self.store.thumb_dir / f"{rec['id']}-{rec['sig']}.jpg"
        if out.exists():
            return out

        def make():
            if out.exists():
                return out
            info = self.probe(rec)
            dur = info["duration"]
            t = dur * 0.2 if dur > 1 else 0
            tmp = out.with_suffix(".part.jpg")
            vf = ("yadif," if info["interlaced"] else "") + "scale=480:-2"
            cmd = [self.ffmpeg, "-loglevel", "error", "-y", "-ss", f"{t:.2f}", "-i", rec["path"],
                   "-frames:v", "1", "-vf", vf, "-q:v", "4", str(tmp)]
            self.run(cmd, timeout=45)
            if not tmp.exists() and t:
                cmd[5] = "0"
                self.run(cmd, timeout=45)
            if tmp.exists():
                tmp.replace(out)
            return out

        return self._once(("thumb", rec["id"]), make)

    # ---- live streams --------------------------------------------------
    def keyframe_before(self, rec, t: float) -> float:
        """Time of the last video keyframe at or before t (seconds from the start)."""
        info = self.probe(rec)
        if t <= 0.5:
            return 0.0
        base = info["start"]
        for back in (20, 120, 900):
            lo = max(0.0, t - back) + base
            try:
                out = self.run(
                    [self.ffprobe, "-v", "error", "-select_streams", "v:0", "-read_intervals",
                     f"{lo:.3f}%{t + base + 0.05:.3f}", "-show_entries", "packet=pts_time,flags",
                     "-of", "csv=p=0", rec["path"]], timeout=20).stdout
            except (subprocess.SubprocessError, OSError):
                return 0.0
            keys = [_num(line.split(",")[0], -1) - base for line in out.splitlines()
                    if "K" in line.split(",")[-1]]
            keys = [k for k in keys if 0 <= k <= t + 0.001]
            if keys:
                return max(keys)
            if lo <= base:
                break
        return 0.0

    def stream_cmd(self, rec, start: float, mode: str, deint: bool, preview: bool, with_audio: bool):
        """ffmpeg writing fragmented MP4 to stdout, starting exactly at `start`
        (for copy mode that must be a keyframe). The page places it on the
        timeline with that offset, so seeking and buffering work normally."""
        info = self.probe(rec)
        cmd = [self.ffmpeg, "-nostdin", "-hide_banner", "-loglevel", "error"]
        if start > 0:
            at = start
            if mode == "copy":
                # Copying begins at the last keyframe before this point. ffmpeg's early
                # seek (3/23 s) would land on the keyframe before the right one: undo it.
                at += 0.001 + (3 / 23 if info["early"] else 0)
            cmd += ["-ss", f"{at:.3f}"]
        cmd += ["-i", rec["path"], "-map", "0:v:0", "-sn", "-dn"]
        if preview:
            cmd += ["-t", "40"]
        if with_audio and info["acodec"]:
            cmd += ["-map", "0:a:0", "-ac", "2"]
            cmd += ["-c:a", "copy"] if info["acodec"] == "aac" else ["-c:a", "aac", "-b:a", "192k"]
        else:
            cmd += ["-an"]
        if mode == "copy" and info["copy"] and not deint:
            cmd += ["-c:v", "copy"]
            if info["vcodec"] == "hevc":
                cmd += ["-tag:v", "hvc1"]
        else:
            filters = []
            if deint:
                filters.append("bwdif=mode=send_field")
            if preview:
                filters.append("scale=-2:'min(360,ih)'")
            filters.append("format=yuv420p")
            fps = info["fps"] * (2 if deint else 1)
            gop = max(12, int(round(fps * (1 if preview else 2))))
            cmd += ["-vf", ",".join(filters)]
            enc = self.encoder()
            if enc == "h264_videotoolbox":
                px = max(1, info["width"] * info["height"])
                rate = 1.5e6 if preview else max(4e6, min(25e6, px * fps * 0.12))
                cmd += ["-c:v", enc, "-realtime", "1", "-allow_sw", "1", "-b:v", str(int(rate)), "-profile:v", "high",
                        "-g", str(gop)]
            else:
                cmd += ["-c:v", "libx264", "-preset", "ultrafast" if preview else "veryfast",
                        "-crf", "28" if preview else "20", "-profile:v", "high", "-g", str(gop),
                        "-keyint_min", str(gop), "-sc_threshold", "0"]
        cmd += ["-movflags", "frag_keyframe+empty_moov+default_base_moof", "-frag_duration", "1000000",
                "-f", "mp4", "pipe:1"]
        return cmd

    def claim(self, slot: str, proc):
        """One stream per slot: starting a new one stops the old one."""
        with self.slots_lock:
            old = self.slots.get(slot)
            self.slots[slot] = proc
        if old and old.poll() is None:
            old.kill()

    def release(self, slot: str, proc):
        with self.slots_lock:
            if self.slots.get(slot) is proc:
                del self.slots[slot]
        if proc.poll() is None:
            proc.kill()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            pass


class Player:
    """Optional: hand a title to mpv. Reuses one mpv window over its IPC socket."""

    def __init__(self, store: Store):
        self.store = store
        run_dir = os.environ.get("XDG_RUNTIME_DIR") or tempfile.gettempdir()
        self.sock_path = str(Path(run_dir) / f"homereels-mpv-{os.getuid()}.sock")

    @property
    def mpv(self):
        return find_tool("mpv", self.store.config.get("mpv_path", ""))

    def _ipc(self, commands) -> bool:
        if not os.path.exists(self.sock_path):
            return False
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
                s.settimeout(1.0)
                s.connect(self.sock_path)
                for c in commands:
                    s.sendall((json.dumps({"command": c}) + "\n").encode())
                return True
        except OSError:
            return False

    def play(self, path, start=0.0):
        mpv = self.mpv
        if not mpv:
            raise RuntimeError(f"mpv isn't installed ({INSTALL_CMD} mpv)")
        reuse = self.store.config.get("reuse_mpv_window", True)
        opts = f"start={start:.2f}" if start > 1 else ""
        cmds = [["loadfile", path, "replace", -1, opts] if opts else ["loadfile", path, "replace"],
                ["set_property", "pause", False]]
        if reuse and self._ipc(cmds):
            return {"via": "existing mpv window"}
        args = [mpv, "--force-window=immediate", "--title=${filename} - " + APP_NAME]
        if start > 1:
            args.append(f"--start={start:.2f}")
        if reuse:
            args.append(f"--input-ipc-server={self.sock_path}")
        args += list(self.store.config.get("mpv_extra_args") or []) + ["--", path]
        subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True)
        return {"via": "new mpv window"}


def pick_folder_dialog() -> str:
    """Native folder picker (Finder's on a Mac, zenity's on Linux); empty string if cancelled."""
    if sys.platform != "darwin":
        zenity = shutil.which("zenity")
        if not zenity:
            raise RuntimeError("No folder picker found (sudo apt install zenity). You can paste a path instead.")
        videos = Path.home() / "Videos"
        start = videos if videos.is_dir() else Path.home()
        r = subprocess.run([zenity, "--file-selection", "--directory", f"--title=Add a folder to {APP_NAME}",
                            f"--filename={start}/"],
                           stdin=subprocess.DEVNULL, capture_output=True)
        if r.returncode not in (0, 1):  # 1 = cancelled
            raise RuntimeError("The folder picker didn't open. You can paste a path instead.")
        return os.fsdecode(r.stdout).rstrip("\n") if r.returncode == 0 else ""
    script = ('POSIX path of (choose folder with prompt "Add a folder to ' + APP_NAME + '")')
    r = subprocess.run(["osascript", "-e", script], capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else ""


def reveal(path: str):
    if sys.platform == "darwin":
        subprocess.Popen(["open", "-R", path])
        return
    # Ask the file manager (Nemo on Mint) to open the folder with the file selected.
    if shutil.which("gdbus"):
        uri = Path(path).as_uri().replace("'", "%27")
        try:
            r = subprocess.run(["gdbus", "call", "--session", "--dest", "org.freedesktop.FileManager1",
                                "--object-path", "/org/freedesktop/FileManager1",
                                "--method", "org.freedesktop.FileManager1.ShowItems", f"['{uri}']", ""],
                               stdin=subprocess.DEVNULL, capture_output=True, timeout=10)
            if r.returncode == 0:
                return
        except (OSError, subprocess.TimeoutExpired):
            pass
    open_url(os.path.dirname(path))


# ---------------------------------------------------------------------------
class Handler(BaseHTTPRequestHandler):
    server_version = "HomeReels/2.0"
    protocol_version = "HTTP/1.1"
    store: Store = None
    media: Media = None
    player: Player = None
    captions: Captions = None
    similar: Similar = None
    port: int = DEFAULT_PORT
    # A fresh secret each launch. The page gets it as a SameSite=Strict, HttpOnly
    # cookie, and every request except the front page must carry it, so other
    # websites (which can't get the cookie sent) can't use the server at all.
    token: str = secrets.token_urlsafe(32)
    last_seen: float = time.time()   # last request from the page
    bye_at: float = 0.0              # when the last tab said goodbye

    def log_message(self, fmt, *args):
        if os.environ.get("HOMEREELS_DEBUG"):
            super().log_message(fmt, *args)

    # Only answer requests addressed to this machine by name, which blocks
    # DNS-rebinding tricks from web pages you visit elsewhere.
    def _host_ok(self) -> bool:
        host = (self.headers.get("Host") or "").lower()
        return host in {f"127.0.0.1:{self.port}", f"localhost:{self.port}"}

    @property
    def cookie_name(self):
        return f"homereels_{self.port}"

    def _token_ok(self) -> bool:
        for part in (self.headers.get("Cookie") or "").split(";"):
            k, _, v = part.strip().partition("=")
            if k == self.cookie_name and hmac.compare_digest(v.encode(), self.token.encode()):
                return True
        return False

    def _site_ok(self) -> bool:
        # Browsers label every request with where it came from. Refuse anything
        # started by another site, even another port on this machine.
        return self.headers.get("Sec-Fetch-Site", "none") in ("same-origin", "none")

    def _deny(self):
        self.close_connection = True
        self._send(403, b"Forbidden. Open Home Reels at http://127.0.0.1:%d/ in your browser." % self.port,
                   "text/plain; charset=utf-8")

    def _origin_ok(self) -> bool:
        origin = self.headers.get("Origin")
        if origin is None:
            return True
        return origin in {f"http://127.0.0.1:{self.port}", f"http://localhost:{self.port}"}

    def _common_headers(self):
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; img-src 'self' data:; media-src 'self' blob:; style-src 'self'; "
                         "script-src 'self'; connect-src 'self'; frame-ancestors 'none'")

    def _send(self, code, body: bytes, ctype: str, extra=None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self._common_headers()
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, data, code=200):
        self._send(code, json.dumps(data).encode(), "application/json; charset=utf-8",
                   {"Cache-Control": "no-store"})

    def _file(self, path: Path, ctype: str, cache=True):
        try:
            body = path.read_bytes()
        except OSError:
            return self._send(404, b"not found", "text/plain")
        self._send(200, body, ctype, {"Cache-Control": "max-age=86400" if cache else "no-cache"})

    def _body(self):
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            n = 0
        if n > 1_000_000 or n < 0:
            self.close_connection = True
            raise ValueError("too large")
        raw = self.rfile.read(n) if n else b"{}"
        return json.loads(raw or b"{}")

    # ---- media ---------------------------------------------------------
    def _serve_original(self, rec):
        """The file itself, with byte ranges so the browser can seek."""
        try:
            size = os.path.getsize(rec["path"])
            f = open(rec["path"], "rb")
        except OSError:
            return self._send(404, b"not found", "text/plain")
        with f:
            start, end = 0, size - 1
            m = re.match(r"bytes=(\d*)-(\d*)$", (self.headers.get("Range") or "").strip())
            partial = bool(m and (m.group(1) or m.group(2)))
            if partial:
                if m.group(1):
                    start = int(m.group(1))
                    end = min(int(m.group(2)), size - 1) if m.group(2) else size - 1
                else:
                    start = max(0, size - int(m.group(2)))
                if start >= size or start > end:
                    self.send_response(416)
                    self.send_header("Content-Range", f"bytes */{size}")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
            self.send_response(206 if partial else 200)
            self.send_header("Content-Type", DIRECT_CONTAINERS.get(rec["ext"], "application/octet-stream"))
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(end - start + 1))
            if partial:
                self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            self.send_header("Cache-Control", "no-cache")
            self._common_headers()
            self.end_headers()
            if self.command == "HEAD":
                return
            f.seek(start)
            left = end - start + 1
            try:
                while left > 0:
                    chunk = f.read(min(1 << 20, left))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    left -= len(chunk)
            except (BrokenPipeError, ConnectionResetError):
                self.close_connection = True

    def _serve_stream(self, rec, query):
        q = {k: v[0] for k, v in parse_qs(query).items()}
        slot = q.get("slot") if q.get("slot") in ("player", "preview", "hero") else "player"
        mode, t = q.get("mode", "transcode"), max(0.0, _num(q.get("t")))
        if mode == "copy" and not self.media.probe(rec)["copy"]:
            mode = "transcode"
        start = self.media.keyframe_before(rec, t) if mode == "copy" and q.get("deint") != "1" else t
        cmd = self.media.stream_cmd(rec, start, mode, q.get("deint") == "1",
                                    q.get("preview") == "1", with_audio=q.get("audio") != "0")
        if self.media.closing:
            return self._send(503, b"stopping", "text/plain")
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                stdin=subprocess.DEVNULL, bufsize=0)
        self.media.claim(slot, proc)
        self.close_connection = True
        try:
            self.send_response(200)
            self.send_header("Content-Type", "video/mp4")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "close")
            self.send_header("X-Stream-Start", f"{start:.3f}")
            self.send_header("X-Stream-Mode", mode)
            self._common_headers()
            self.end_headers()
            while True:
                chunk = proc.stdout.read(256 * 1024)
                if not chunk:
                    break
                self.wfile.write(chunk)
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass
        finally:
            self.media.release(slot, proc)

    def _video_out(self, r):
        w = self.store.watch.get(r["id"], {})
        p = r.get("probe") or {}
        out = {k: r.get(k) for k in ("id", "path", "root", "rel", "name", "ext", "group", "size", "mtime")}
        out["duration"] = p.get("duration")
        out["pos"] = w.get("pos", 0)
        out["watched"] = bool(w.get("watched"))
        out["last"] = w.get("last", 0)
        return out

    def do_GET(self):
        if not self._host_ok() or not self._site_ok():
            return self._deny()
        url = urlparse(self.path)
        p = url.path
        if p == "/" or p == "/index.html":
            try:
                body = (STATIC_DIR / "index.html").read_bytes()
            except OSError:
                return self._send(404, b"not found", "text/plain")
            return self._send(200, body, "text/html; charset=utf-8", {
                "Cache-Control": "no-store",
                "Set-Cookie": f"{self.cookie_name}={self.token}; Path=/; HttpOnly; SameSite=Strict"})
        if not self._token_ok():
            return self._deny()
        Handler.last_seen, Handler.bye_at = time.time(), 0.0
        if p == "/api/ping":
            return self._json({"ok": True})
        if p.startswith("/static/"):
            name = unquote(p[len("/static/"):])
            target = (STATIC_DIR / name).resolve()
            if STATIC_DIR not in target.parents:
                return self._send(404, b"not found", "text/plain")
            ctype = {".js": "text/javascript", ".css": "text/css", ".svg": "image/svg+xml",
                     ".png": "image/png"}.get(target.suffix, "application/octet-stream")
            return self._file(target, ctype + ("; charset=utf-8" if target.suffix in (".js", ".css") else ""),
                              cache=False)
        if p == "/api/library":
            s = self.store
            with s.lock:
                vids = sorted(s.videos.values(), key=lambda r: r["rel"].lower())
                return self._json({
                    "folders": s.config["folders"],
                    "videos": [self._video_out(r) for r in vids],
                    "scanning": s.scanning,
                    "last_scan": s.last_scan,
                    "platform": sys.platform,
                    "install": INSTALL_CMD,
                    "mpv": bool(self.player.mpv),
                    "ffmpeg": bool(self.media.ffmpeg),
                    "encoder": self.media.encoder() if self.media.ffmpeg else "",
                })
        parts = p.strip("/").split("/")
        kind = parts[1] if p.startswith(("/api/probe/", "/api/captions/", "/api/similar/")) else parts[0]
        if kind in ("probe", "captions", "similar", "media", "stream", "thumb") and len(parts) in (2, 3):
            rec = self.store.videos.get(parts[-1].split(".")[0])
            if not rec:
                return self._send(404, b"not found", "text/plain")
            if kind == "probe":
                info = dict(self.media.probe(rec))
                info["id"] = rec["id"]
                info["pos"] = self.store.watch.get(rec["id"], {}).get("pos", 0)
                return self._json(info)
            if kind == "similar":
                return self._json(self.similar.ask(rec))
            if kind == "captions":
                q = {k: v[0] for k, v in parse_qs(url.query).items()}
                mode = q.get("mode") if q.get("mode") in ("en", "orig", "both", "file") else "en"
                if not self.media.ffmpeg:
                    return self._json({"state": "unsupported"})
                return self._json(self.captions.ask(rec, max(0.0, _num(q.get("t"))), mode, int(_num(q.get("rev")))))
            if kind == "media":
                return self._serve_original(rec)
            if not self.media.ffmpeg:
                return self._send(404, b"ffmpeg missing", "text/plain")
            if kind == "stream":
                return self._serve_stream(rec, url.query)
            try:
                f = self.media.thumb(rec)
            except Exception:
                return self._send(500, b"thumbnail failed", "text/plain")
            if not f.exists():
                return self._send(404, b"no frame", "text/plain")
            return self._file(f, "image/jpeg")
        return self._send(404, b"not found", "text/plain")

    do_HEAD = do_GET

    def do_POST(self):
        try:
            body = self._body()  # always read it, so a refused request can't leak into the next one
        except ValueError:
            body = None
        if not self._host_ok() or not self._site_ok() or not self._origin_ok() or not self._token_ok():
            return self._deny()
        if not (self.headers.get("Content-Type") or "").startswith("application/json"):
            self.close_connection = True
            return self._send(415, b"json only", "text/plain")
        if not isinstance(body, dict):
            self.close_connection = True
            return self._json({"error": "bad request"}, 400)
        # Not bye_at: a closing tab saves its position too, maybe after its goodbye.
        Handler.last_seen = time.time()
        p = urlparse(self.path).path
        s = self.store
        try:
            if p == "/api/progress":
                vid = body.get("id", "")
                if vid in s.videos:
                    if body.get("start"):
                        s.started(vid)
                    else:
                        s.record_progress(vid, _num(body.get("pos")), _num(body.get("dur")))
                return self._json({"ok": True})
            if p == "/api/mark":
                if body.get("id") in s.videos:
                    s.mark(body["id"], bool(body.get("watched")))
                    s.flush_watch()
                return self._json({"ok": True})
            if p == "/api/mpv":
                rec = s.videos.get(body.get("id", ""))
                if not rec:
                    return self._json({"error": "nothing to play"}, 400)
                return self._json(self.player.play(rec["path"], start=_num(body.get("start"))))
            if p == "/api/folders/add":
                folder = body.get("path") or pick_folder_dialog()
                if not folder:
                    return self._json({"cancelled": True})
                added = s.add_folder(folder)
                s.scan()
                return self._json({"added": added})
            if p == "/api/folders/remove":
                s.remove_folder(body.get("path", ""))
                s.scan()
                return self._json({"ok": True})
            if p == "/api/rescan":
                s.scan()
                return self._json({"ok": True, "count": len(s.videos)})
            if p == "/api/reveal":
                rec = s.videos.get(body.get("id", ""))
                if rec:
                    reveal(rec["path"])
                return self._json({"ok": bool(rec)})
            if p == "/api/captions/setup":
                self.captions.start_setup()
                return self._json({"ok": True})
            if p == "/api/bye":
                Handler.bye_at = time.time()
                return self._json({"ok": True})
            if p == "/api/quit":
                self._json({"ok": True})
                print(f"{APP_NAME}: stopped from the site.", flush=True)
                threading.Thread(target=self.server.shutdown, daemon=True).start()
                return
        except (ValueError, RuntimeError) as e:
            return self._json({"error": str(e)}, 400)
        return self._send(404, b"not found", "text/plain")


class Server(ThreadingHTTPServer):
    def handle_error(self, request, client_address):
        # A browser dropping a connection mid-request is normal; don't fill the window with it.
        if not isinstance(sys.exc_info()[1], ConnectionError):
            super().handle_error(request, client_address)


def open_url(url: str):
    opener = "open" if sys.platform == "darwin" else "xdg-open"
    if shutil.which(opener):
        # Its own session, so a browser started from here outlives our terminal window.
        subprocess.Popen([opener, url], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True)


def main():
    ap = argparse.ArgumentParser(description="Home Reels local video library")
    ap.add_argument("--port", type=int, default=int(os.environ.get("HOMEREELS_PORT", DEFAULT_PORT)))
    ap.add_argument("--data-dir", default=os.environ.get("HOMEREELS_DATA"))
    ap.add_argument("--add-folder", action="append", default=[], help="add a library folder and exit")
    ap.add_argument("--open", action="store_true", help="open the site in your browser once running")
    args = ap.parse_args()

    url = f"http://127.0.0.1:{args.port}/"
    if not args.add_folder:
        # Take the port before touching any data, so a copy that's still running
        # (Home Studio included) never has its data folder moved away.
        try:
            httpd = Server(("127.0.0.1", args.port), Handler)
        except OSError:
            print(f"{APP_NAME}: already running at {url}", flush=True)
            if args.open:
                open_url(url)
            return
        httpd.daemon_threads = True

    store = Store(Path(args.data_dir) if args.data_dir else default_data_dir())
    for f in args.add_folder:
        print("added", store.add_folder(f))
    if args.add_folder:
        return

    media = Media(store)
    Handler.captions = Captions(store, media)
    Handler.similar = Similar(store, media)
    Handler.store, Handler.media, Handler.player, Handler.port = store, media, Player(store), args.port
    store.scan()
    print(f"{APP_NAME}: {len(store.videos)} videos in {len(store.config['folders'])} folder(s)")
    print(f"{APP_NAME}: {url}  (Ctrl+C to stop)", flush=True)
    if args.open:
        open_url(url)

    # Closing the Terminal window (SIGHUP), Ctrl+C or a kill all end up in the
    # same clean shutdown below.
    def backstop():
        # If a clean shutdown ever gets stuck, end the process anyway.
        t = threading.Timer(8, lambda: os._exit(1))
        t.daemon = True
        t.start()

    def on_signal(signum, frame):
        backstop()
        raise KeyboardInterrupt
    for sig in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT):
        signal.signal(sig, on_signal)

    auto_quit = store.config.get("auto_quit", True)
    grace = float(os.environ.get("HOMEREELS_BYE_GRACE", 60))
    idle = float(os.environ.get("HOMEREELS_IDLE_QUIT", 180))

    parent = os.getppid()

    def orphan_check():
        # Started from a terminal window that is now gone: never stay behind.
        while os.getppid() == parent:
            time.sleep(2)
        backstop()
        httpd.shutdown()
    if args.open:
        threading.Thread(target=orphan_check, daemon=True).start()

    def watchdog():
        # Stop by itself once no Home Reels tab is open: a minute after the last
        # tab closes, or a few minutes after the page stops checking in.
        while auto_quit:
            time.sleep(2)
            with media.slots_lock:
                streaming = any(p.poll() is None for p in media.slots.values())
            now = time.time()
            if streaming:
                continue
            if (Handler.bye_at and now - Handler.bye_at > grace) or now - Handler.last_seen > idle:
                print(f"{APP_NAME}: no tab open, stopping.", flush=True)
                httpd.shutdown()
                return
    threading.Thread(target=watchdog, daemon=True).start()

    def background():
        # Probe new files so lengths and play modes are ready; save watch history.
        for rec in list(store.videos.values()):
            if not rec.get("probe"):
                media.probe(rec)
        store.save_meta()
        while True:
            time.sleep(5)
            store.flush_watch()
    threading.Thread(target=background, daemon=True).start()
    Handler.similar.start()

    Handler.last_seen = time.time()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        for sig in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT):
            signal.signal(sig, signal.SIG_IGN)
        backstop()
        media.stop_all()
        httpd.server_close()
        store.save_meta()
        store.flush_watch()
        print(f"{APP_NAME}: stopped. Nothing is running now.", flush=True)


if __name__ == "__main__":
    main()
