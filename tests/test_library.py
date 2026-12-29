"""Which files the library scan picks up."""
import os
import unittest

from common import TempDirTest
from server import Store


class ScanTest(TempDirTest):
    def scan(self):
        store = Store(self.data)
        store.add_folder(str(self.library))
        store.scan()
        return store

    def add(self, *names):
        for name in names:
            path = self.library / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"the scan never opens the files")

    def found(self, store):
        return {v["rel"] for v in store.videos.values()}

    def test_finds_videos_at_any_depth_and_ignores_everything_else(self):
        self.add("top.mp4", "Trips/2024/beach.MKV", "notes.txt", ".hidden.mp4", ".trash/old.mp4")
        self.assertEqual(self.found(self.scan()), {"top.mp4", "Trips/2024/beach.MKV"})

    def test_groups_by_first_folder(self):
        self.add("top.mp4", "Trips/2024/beach.mkv")
        groups = {v["rel"]: v["group"] for v in self.scan().videos.values()}
        self.assertEqual(groups, {"top.mp4": "Videos", "Trips/2024/beach.mkv": "Trips"})

    def test_links_leading_out_of_the_library_are_skipped(self):
        secret = self.tmp / "private.mp4"
        secret.write_bytes(b"not in the library")
        self.add("ok.mp4")
        os.symlink(secret, self.library / "link.mp4")
        os.symlink(self.library / "ok.mp4", self.library / "inside.mp4")
        self.assertEqual(self.found(self.scan()), {"ok.mp4", "inside.mp4"})

    def test_rescan_notices_new_and_deleted_files_and_keeps_ids(self):
        self.add("stays.mp4", "goes.mp4")
        store = self.scan()
        before = {v["rel"]: v["id"] for v in store.videos.values()}
        (self.library / "goes.mp4").unlink()
        self.add("new.mp4")
        store.scan()
        after = {v["rel"]: v["id"] for v in store.videos.values()}
        self.assertEqual(set(after), {"stays.mp4", "new.mp4"})
        self.assertEqual(after["stays.mp4"], before["stays.mp4"])  # watch history hangs on the id

    def test_folders_are_remembered(self):
        self.scan()
        self.assertEqual(Store(self.data).config["folders"], [str(self.library)])

    def test_a_missing_folder_is_refused(self):
        with self.assertRaises(ValueError):
            Store(self.data).add_folder(str(self.tmp / "nope"))


if __name__ == "__main__":
    unittest.main()
