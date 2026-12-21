#!/usr/bin/env python3
"""Home Studio: a private, local, Netflix-style browser for your video folders.

Standard library only. Listens on 127.0.0.1 and makes no outside requests.
Thumbnails come from ffmpeg; playback is handed to mpv so its speed and
key bindings stay exactly as you know them.
"""
import argparse
import hashlib
import json
import os
import random
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

APP_NAME = "Home Studio"
VIDEO_EXTS = {".mp4", ".mkv", ".avi", ".mov", ".webm", ".flv", ".wmv", ".m4v", ".mpg", ".mpeg", ".ts"}
STATIC_DIR = Path(__file__).resolve().parent / "static"
DEFAULT_PORT = 8765
STORYBOARD_FRAMES = 8


def default_data_dir() -> Path:
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "HomeStudio"
    return Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / "homestudio"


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
    """Config (library folders, options) and the cached video index."""

    def __init__(self, data_dir: Path):
        self.data_dir = data_dir
        self.thumb_dir = data_dir / "thumbs"
        self.thumb_dir.mkdir(parents=True, exist_ok=True)
        self.config_path = data_dir / "config.json"
        self.index_path = data_dir / "index.json"
        self.lock = threading.RLock()
        self.config = {
            "folders": [],
            "mpv_path": "",
            "ffmpeg_path": "",
            "reuse_mpv_window": True,
            "mpv_extra_args": [],
        }
        self.config.update(self._load(self.config_path, {}))
        self.videos = {}  # id -> record
        cached = self._load(self.index_path, {})
        self.meta_cache = cached.get("meta", {}) if isinstance(cached, dict) else {}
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
                        except OSError:
                            continue
                        vid = hashlib.sha1(full.encode()).hexdigest()[:16]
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
                if m and m.get("sig") == rec["sig"]:
                    rec["duration"] = m.get("duration")
            with self.lock:
                self.videos = found
                self.last_scan = time.time()
        finally:
            with self.lock:
                self.scanning = False


class Media:
    """ffmpeg/ffprobe thumbnails, storyboards and durations, cached on disk."""

    def __init__(self, store: Store):
        self.store = store
        self.pool = ThreadPoolExecutor(max_workers=max(2, min(4, (os.cpu_count() or 2))))
        self.inflight = {}
        self.inflight_lock = threading.Lock()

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

    def duration(self, rec) -> float:
        if rec.get("duration"):
            return rec["duration"]
        dur = 0.0
        probe = self.ffprobe
        if probe:
            try:
                out = subprocess.run(
                    [probe, "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", rec["path"]],
                    capture_output=True, text=True, timeout=20,
                ).stdout.strip()
                dur = float(out) if out and out != "N/A" else 0.0
            except (subprocess.SubprocessError, ValueError, OSError):
                dur = 0.0
        rec["duration"] = dur
        with self.store.lock:
            self.store.meta_cache[rec["id"]] = {"sig": rec["sig"], "duration": dur}
        return dur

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
            dur = self.duration(rec)
            t = dur * 0.2 if dur > 1 else 0
            tmp = out.with_suffix(".part.jpg")
            cmd = [self.ffmpeg, "-loglevel", "error", "-y", "-ss", f"{t:.2f}", "-i", rec["path"],
                   "-frames:v", "1", "-vf", "scale=480:-2", "-q:v", "4", str(tmp)]
            subprocess.run(cmd, capture_output=True, timeout=45)
            if not tmp.exists() and t:
                cmd[5] = "0"
                subprocess.run(cmd, capture_output=True, timeout=45)
            if tmp.exists():
                tmp.replace(out)
            return out

        return self._once(("thumb", rec["id"]), make)

    def storyboard(self, rec) -> Path:
        """One wide JPEG with N frames side by side, for hover scrubbing."""
        out = self.store.thumb_dir / f"{rec['id']}-{rec['sig']}-sb{STORYBOARD_FRAMES}.jpg"
        if out.exists():
            return out

        def make():
            if out.exists():
                return out
            dur = self.duration(rec)
            if dur <= 1:
                return out
            n = STORYBOARD_FRAMES
            cmd = [self.ffmpeg, "-loglevel", "error", "-y"]
            for i in range(n):
                cmd += ["-ss", f"{dur * (i + 0.5) / n:.2f}", "-i", rec["path"]]
            chains = "".join(
                f"[{i}:v]scale=320:180:force_original_aspect_ratio=decrease,"
                f"pad=320:180:(ow-iw)/2:(oh-ih)/2,setsar=1[v{i}];" for i in range(n))
            chains += "".join(f"[v{i}]" for i in range(n)) + f"hstack=inputs={n}[out]"
            tmp = out.with_suffix(".part.jpg")
            cmd += ["-filter_complex", chains, "-map", "[out]", "-frames:v", "1", "-q:v", "5", str(tmp)]
            subprocess.run(cmd, capture_output=True, timeout=60)
            if tmp.exists():
                tmp.replace(out)
            return out

        return self._once(("sb", rec["id"]), make)


class Player:
    """Hands playback to mpv. Reuses one mpv window over its IPC socket."""

    def __init__(self, store: Store):
        self.store = store
        self.sock_path = str(Path(tempfile.gettempdir()) / f"homestudio-mpv-{os.getuid()}.sock")
        self.proc = None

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

    def play(self, paths, shuffle=False):
        mpv = self.mpv
        if not mpv:
            raise RuntimeError("mpv was not found. Install it with: brew install mpv")
        paths = list(paths)
        if shuffle:
            random.shuffle(paths)
        fd, playlist = tempfile.mkstemp(prefix="homestudio-", suffix=".m3u")
        with os.fdopen(fd, "w") as f:
            f.write("\n".join(paths) + "\n")

        # mpv reads the list right away; tidy it up a little later.
        threading.Timer(120, lambda: os.path.exists(playlist) and os.unlink(playlist)).start()

        reuse = self.store.config.get("reuse_mpv_window", True)
        if reuse and self._ipc([["loadlist", playlist, "replace"], ["set_property", "pause", False]]):
            return {"via": "existing mpv window", "count": len(paths)}

        args = [mpv, "--force-window=immediate", f"--playlist={playlist}", "--title=${filename} - " + APP_NAME]
        if reuse:
            args.append(f"--input-ipc-server={self.sock_path}")
        args += list(self.store.config.get("mpv_extra_args") or [])
        self.proc = subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                     stderr=subprocess.DEVNULL, start_new_session=True)
        return {"via": "new mpv window", "count": len(paths)}


def pick_folder_dialog() -> str:
    """Native macOS folder picker; empty string if cancelled or unsupported."""
    if sys.platform != "darwin":
        return ""
    script = ('POSIX path of (choose folder with prompt "Add a folder to ' + APP_NAME + '")')
    r = subprocess.run(["osascript", "-e", script], capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else ""


def reveal(path: str):
    if sys.platform == "darwin":
        subprocess.Popen(["open", "-R", path])
    elif shutil.which("xdg-open"):
        subprocess.Popen(["xdg-open", os.path.dirname(path)])


# ---------------------------------------------------------------------------
class Handler(BaseHTTPRequestHandler):
    server_version = "HomeStudio/1.0"
    store: Store = None
    media: Media = None
    player: Player = None
    port: int = DEFAULT_PORT

    def log_message(self, fmt, *args):
        if os.environ.get("HOMESTUDIO_DEBUG"):
            super().log_message(fmt, *args)

    # Only answer requests addressed to this machine by name, which blocks
    # DNS-rebinding tricks from web pages you visit elsewhere.
    def _host_ok(self) -> bool:
        host = (self.headers.get("Host") or "").lower()
        return host in {f"127.0.0.1:{self.port}", f"localhost:{self.port}"}

    def _origin_ok(self) -> bool:
        origin = self.headers.get("Origin")
        if origin is None:
            return True
        return origin in {f"http://127.0.0.1:{self.port}", f"http://localhost:{self.port}"}

    def _send(self, code, body: bytes, ctype: str, extra=None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; "
                         "connect-src 'self'; frame-ancestors 'none'")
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
        n = int(self.headers.get("Content-Length") or 0)
        if n > 5_000_000:
            raise ValueError("too large")
        raw = self.rfile.read(n) if n else b"{}"
        return json.loads(raw or b"{}")

    def do_GET(self):
        if not self._host_ok():
            return self._send(403, b"forbidden", "text/plain")
        url = urlparse(self.path)
        p = url.path
        if p == "/" or p == "/index.html":
            return self._file(STATIC_DIR / "index.html", "text/html; charset=utf-8", cache=False)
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
                out = [{k: r.get(k) for k in ("id", "path", "root", "rel", "name", "ext", "group",
                                              "size", "mtime", "duration")} for r in vids]
                return self._json({
                    "folders": s.config["folders"],
                    "videos": out,
                    "scanning": s.scanning,
                    "last_scan": s.last_scan,
                    "mpv": bool(self.player.mpv),
                    "ffmpeg": bool(self.media.ffmpeg),
                    "reuse_mpv_window": s.config.get("reuse_mpv_window", True),
                })
        if p.startswith("/thumb/") or p.startswith("/storyboard/"):
            vid = p.rsplit("/", 1)[-1].split(".")[0]
            rec = self.store.videos.get(vid)
            if not rec or not self.media.ffmpeg:
                return self._send(404, b"not found", "text/plain")
            try:
                f = self.media.thumb(rec) if p.startswith("/thumb/") else self.media.storyboard(rec)
            except Exception:
                return self._send(500, b"thumbnail failed", "text/plain")
            if not f.exists():
                return self._send(404, b"no frame", "text/plain")
            return self._file(f, "image/jpeg")
        if p == "/api/meta":
            ids = parse_qs(url.query).get("ids", [""])[0].split(",")
            out = {}
            for vid in ids[:200]:
                rec = self.store.videos.get(vid)
                if rec:
                    out[vid] = self.media.duration(rec)
            self.store.save_meta()
            return self._json(out)
        return self._send(404, b"not found", "text/plain")

    do_HEAD = do_GET

    def do_POST(self):
        if not self._host_ok() or not self._origin_ok():
            return self._send(403, b"forbidden", "text/plain")
        if not (self.headers.get("Content-Type") or "").startswith("application/json"):
            return self._send(415, b"json only", "text/plain")
        try:
            body = self._body()
        except ValueError:
            return self._json({"error": "bad request"}, 400)
        p = urlparse(self.path).path
        s = self.store
        try:
            if p == "/api/play":
                ids = body.get("ids") or []
                paths = [s.videos[i]["path"] for i in ids if i in s.videos]
                if not paths:
                    return self._json({"error": "nothing to play"}, 400)
                return self._json(self.player.play(paths, shuffle=bool(body.get("shuffle"))))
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
            if p == "/api/settings":
                if "reuse_mpv_window" in body:
                    s.config["reuse_mpv_window"] = bool(body["reuse_mpv_window"])
                s.save_config()
                return self._json({"ok": True})
            if p == "/api/quit":
                self._json({"ok": True})
                threading.Thread(target=self.server.shutdown, daemon=True).start()
                return
        except (ValueError, RuntimeError) as e:
            return self._json({"error": str(e)}, 400)
        return self._send(404, b"not found", "text/plain")


def main():
    ap = argparse.ArgumentParser(description="Home Studio local video library")
    ap.add_argument("--port", type=int, default=int(os.environ.get("HOMESTUDIO_PORT", DEFAULT_PORT)))
    ap.add_argument("--data-dir", default=os.environ.get("HOMESTUDIO_DATA", str(default_data_dir())))
    ap.add_argument("--add-folder", action="append", default=[], help="add a library folder and exit")
    args = ap.parse_args()

    store = Store(Path(args.data_dir))
    for f in args.add_folder:
        print("added", store.add_folder(f))
    if args.add_folder:
        return

    Handler.store, Handler.media, Handler.player, Handler.port = store, Media(store), Player(store), args.port
    store.scan()
    httpd = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    httpd.daemon_threads = True
    print(f"{APP_NAME}: {len(store.videos)} videos in {len(store.config['folders'])} folder(s)")
    print(f"{APP_NAME}: http://127.0.0.1:{args.port}  (Ctrl+C to stop)", flush=True)

    def warm():
        # Fill in durations in the background so cards show lengths soon.
        for rec in list(store.videos.values()):
            if not rec.get("duration"):
                Handler.media.duration(rec)
        store.save_meta()
    threading.Thread(target=warm, daemon=True).start()

    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        store.save_meta()


if __name__ == "__main__":
    main()
