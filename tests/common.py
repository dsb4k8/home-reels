"""Shared helpers: throwaway folders, tiny generated videos and a real running server."""
import http.client
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def make_video(path, *codec, seconds=2, picture="testsrc2", sound=True):
    """A small test pattern with a beep, in whatever format is asked for."""
    path.parent.mkdir(parents=True, exist_ok=True)
    cmd = ["ffmpeg", "-nostdin", "-v", "error", "-y",
           "-f", "lavfi", "-i", f"{picture}=size=320x240:rate=25"]
    if sound:
        cmd += ["-f", "lavfi", "-i", "sine=frequency=440"]
    subprocess.run(cmd + ["-t", str(seconds), *codec, str(path)], check=True)
    return path


H264 = ("-c:v", "libx264", "-pix_fmt", "yuv420p", "-g", "25")
AAC = ("-c:a", "aac")


class TempDirTest(unittest.TestCase):
    """Gives each test its own empty library and data folder."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="home-reels-test-")).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.library = self.tmp / "Videos"
        self.library.mkdir()
        self.data = self.tmp / "data"


class App:
    """server.py started as its own process, the way the launchers start it."""

    def __init__(self, data, *folders):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1]
        self.cookie = ""
        base = [sys.executable, str(ROOT / "server.py"), "--data-dir", str(data)]
        for f in folders:
            subprocess.run(base + ["--add-folder", str(f)], check=True, stdout=subprocess.DEVNULL)
        self.proc = subprocess.Popen(base + ["--port", str(self.port)], stdout=subprocess.DEVNULL)
        deadline = time.time() + 20
        while True:
            try:
                headers = self.request("GET", "/")[1]
                break
            except OSError:
                if self.proc.poll() is not None or time.time() > deadline:
                    self.stop()
                    raise RuntimeError("the server didn't start")
                time.sleep(0.1)
        self.set_cookie = headers["Set-Cookie"]
        self.cookie = self.set_cookie.split(";")[0]

    def request(self, method, path, body=None, **headers):
        """Returns (status, headers, body). Pass Cookie="" to leave the key out."""
        headers = {k.replace("_", "-"): v for k, v in headers.items()}
        headers.setdefault("Cookie", self.cookie)
        if body is not None:
            headers.setdefault("Content-Type", "application/json")
            body = json.dumps(body)
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        try:
            c.request(method, path, body, headers)
            r = c.getresponse()
            return r.status, r.headers, r.read()
        finally:
            c.close()

    def library(self):
        return json.loads(self.request("GET", "/api/library")[2])

    def stop(self):
        if self.proc.poll() is None:
            self.proc.terminate()  # saves the watch history, as Ctrl+C does
        self.proc.wait(timeout=15)
