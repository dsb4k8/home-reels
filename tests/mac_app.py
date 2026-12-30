"""Home Reels.app as a new Mac gets it: installed, opened, used and quit.

Not part of the usual run, because it needs a Mac without ffmpeg or a Home Reels
library of its own. .github/workflows/mac-app.yml runs it.
Usage: python3 mac_app.py "/Applications/Home Reels.app" folder-with-videos
"""
import http.client
import json
import subprocess
import sys
import time
from pathlib import Path

APP, VIDEOS = Path(sys.argv[1]), Path(sys.argv[2]).resolve()
LOG = Path.home() / "Library/Logs/Home Reels.log"
cookie = ""


def request(method, path, body=None):
    c = http.client.HTTPConnection("127.0.0.1", 8765, timeout=60)
    try:
        c.request(method, path, json.dumps(body) if body is not None else None,
                  {"Cookie": cookie, "Content-Type": "application/json"})
        r = c.getresponse()
        return r.status, r.headers, r.read()
    finally:
        c.close()


def get(path):
    status, _, body = request("GET", path)
    assert status == 200, (path, status, body[:300])
    return body


def running():
    """Anything started from inside the app."""
    out = subprocess.run(["ps", "-axo", "command"], capture_output=True, text=True).stdout
    return [line for line in out.splitlines() if line.startswith(str(APP))]


def until(what, check, seconds=60):
    end = time.time() + seconds
    while time.time() < end:
        try:
            found = check()
        except OSError:
            found = None
        if found:
            return found
        time.sleep(0.5)
    raise AssertionError(f"timed out: {what}")


def open_app():
    global cookie
    subprocess.run(["open", str(APP)], check=True)
    headers = until("the page", lambda: request("GET", "/"))[1]
    cookie = headers["Set-Cookie"].split(";")[0]


def quit_and_check():
    until("everything to stop", lambda: not running(), 20)


def main():
    began = time.time()
    open_app()
    print(f"started in {time.time() - began:.1f} s")
    assert json.loads(request("POST", "/api/folders/add", {"path": str(VIDEOS)})[2])["added"]
    lib = json.loads(get("/api/library"))
    assert lib["ffmpeg"] and lib["encoder"] == "h264_videotoolbox", lib
    names = {p.name for p in VIDEOS.iterdir()}
    assert len(lib["videos"]) == len(names), lib["videos"]
    for v in lib["videos"]:
        info = json.loads(get(f"/api/probe/{v['id']}"))
        assert info["duration"] > 1, info
        assert get(f"/thumb/{v['id']}")[:2] == b"\xff\xd8", v
        for extra in ("", "&deint=1"):
            stream = get(f"/stream/{v['id']}?mode=transcode&t=0{extra}")
            assert stream[4:8] == b"ftyp" and len(stream) > 20000, (v, extra, len(stream))
        similar = until("similar videos", lambda: (lambda s: s if s.get("state") == "ready" or s.get("ids") else None)(
            json.loads(get(f"/api/similar/{v['id']}"))), 120)
        print("ok:", v.get("rel") or v["id"], "direct" if info["direct"] else "copy" if info["copy"] else "transcode",
              str(similar)[:80])
    captions = json.loads(get(f"/api/captions/{lib['videos'][0]['id']}?t=0&mode=en&rev=0"))
    assert captions["state"] == "missing", captions  # offered, not yet downloaded

    subprocess.run(["osascript", "-e", f'tell application "{APP}" to quit'], check=True, timeout=30)
    quit_and_check()
    print("quit from the Dock menu: everything stopped")
    open_app()
    assert json.loads(get("/api/library"))["folders"], "the folder wasn't remembered"
    request("POST", "/api/quit", {})
    quit_and_check()
    print("power button on the page: everything stopped")
    open_app()
    launcher = subprocess.run(["pgrep", "-f", str(APP / "Contents/MacOS")], capture_output=True, text=True).stdout.split()
    subprocess.run(["kill", "-9", *launcher], check=True)
    quit_and_check()
    print("app killed: everything stopped")


try:
    main()
except BaseException:
    print("---- log\n" + (LOG.read_text() if LOG.exists() else "none"))
    print("---- running", running())
    raise
subprocess.run(["codesign", "--verify", "--deep", "--strict", str(APP)], check=True)
print("signature still intact after use")
