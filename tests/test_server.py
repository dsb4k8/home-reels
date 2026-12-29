"""The running server: who may talk to it, seeking, and the watch position."""
import json
import shutil
import socket
import tempfile
import unittest
from pathlib import Path

from common import App, TempDirTest

CONTENT = bytes(range(256)) * 40


class SecurityTest(unittest.TestCase):
    """One server for all of these, since none of them changes anything."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="home-reels-test-")).resolve()
        cls.addClassCleanup(shutil.rmtree, cls.tmp, ignore_errors=True)
        (cls.tmp / "Videos").mkdir()
        (cls.tmp / "Videos" / "clip.mp4").write_bytes(CONTENT)
        cls.app = App(cls.tmp / "data", cls.tmp / "Videos")
        cls.addClassCleanup(cls.app.stop)
        cls.media = "/media/" + cls.app.library()["videos"][0]["id"]

    def status(self, *args, **headers):
        return self.app.request(*args, **headers)[0]

    def test_page_gets_a_key_that_scripts_and_other_sites_cannot_use(self):
        self.assertIn("HttpOnly", self.app.set_cookie)
        self.assertIn("SameSite=Strict", self.app.set_cookie)

    def test_nothing_is_served_without_the_key(self):
        for path in ("/api/library", self.media, "/static/app.js"):
            self.assertEqual(self.status("GET", path), 200, path)
            self.assertEqual(self.status("GET", path, Cookie=""), 403, path)
        name = self.app.cookie.split("=")[0]
        self.assertEqual(self.status("GET", self.media, Cookie=f"{name}=wrong"), 403)

    def test_requests_started_by_other_sites_are_refused(self):
        # Even with the right key.
        self.assertEqual(self.status("GET", self.media, Sec_Fetch_Site="cross-site"), 403)
        self.assertEqual(self.status("GET", "/", Sec_Fetch_Site="cross-site"), 403)
        self.assertEqual(self.status("POST", "/api/rescan", {}, Origin="http://evil.example"), 403)

    def test_other_host_names_are_refused(self):
        # DNS rebinding: a website whose own name has been pointed at 127.0.0.1.
        self.assertEqual(self.status("GET", "/", Host=f"evil.example:{self.app.port}"), 403)

    def test_changes_must_be_sent_as_json(self):
        # A plain web form can't send JSON, so it can't change anything.
        self.assertEqual(self.status("POST", "/api/rescan", {}, Content_Type="text/plain"), 415)
        self.assertEqual(self.status("POST", "/api/rescan", {}), 200)

    def test_only_library_videos_can_be_fetched(self):
        for path in ("/static/../server.py", "/static/%2e%2e/server.py", "/media/../../etc/passwd",
                     "/media/0000000000000000"):
            self.assertEqual(self.status("GET", path), 404, path)

    @unittest.skipUnless(Path("/proc/net").exists(), "only Linux answers on all of 127.x.x.x")
    def test_listens_on_127_0_0_1_only(self):
        # A server open to the whole network would answer on this address too.
        with self.assertRaises(ConnectionRefusedError):
            socket.create_connection(("127.0.0.2", self.app.port), timeout=5)

    def test_seeking_gets_just_the_bytes_asked_for(self):
        code, headers, body = self.app.request("GET", self.media, Range="bytes=1000-1099")
        self.assertEqual((code, body), (206, CONTENT[1000:1100]))
        self.assertEqual(headers["Content-Range"], f"bytes 1000-1099/{len(CONTENT)}")
        self.assertEqual(self.app.request("GET", self.media, Range="bytes=-10")[2], CONTENT[-10:])
        self.assertEqual(self.status("GET", self.media, Range="bytes=999999-"), 416)


class WatchPositionTest(TempDirTest):
    def setUp(self):
        super().setUp()
        (self.library / "film.mp4").write_bytes(CONTENT)
        self.start(self.library)

    def start(self, *folders):
        self.app = App(self.data, *folders)
        self.addCleanup(self.app.stop)

    def video(self):
        return self.app.library()["videos"][0]

    def report(self, pos):
        code, _, _ = self.app.request("POST", "/api/progress", {"id": self.video()["id"], "pos": pos, "dur": 100})
        self.assertEqual(code, 200)

    def test_position_survives_a_restart(self):
        self.report(42.5)
        self.app.stop()
        self.start()
        self.assertEqual((self.video()["pos"], self.video()["watched"]), (42.5, False))

    def test_reaching_the_end_marks_it_watched_and_starts_over(self):
        self.report(91)
        self.assertFalse(self.video()["watched"])
        self.report(92)
        self.assertEqual((self.video()["pos"], self.video()["watched"]), (0, True))

    def test_unknown_videos_are_not_recorded(self):
        self.app.request("POST", "/api/progress", {"id": "nope", "pos": 5, "dur": 10})
        self.report(1)
        self.app.stop()
        self.assertEqual(len(json.loads((self.data / "watch.json").read_text())), 1)


if __name__ == "__main__":
    unittest.main()
