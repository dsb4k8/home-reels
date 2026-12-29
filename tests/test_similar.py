"""Similar videos, with the real CLIP model from engine/."""
import unittest

from common import H264, TempDirTest, make_video
from server import Media, Store
from similar import DIM, Similar


class SimilarTest(TempDirTest):
    def test_videos_that_look_alike_come_first(self):
        # Two fractals and two test cards, named so that titles would mislead.
        for name, picture in (("a1", "mandelbrot"), ("b1", "smptebars"),
                              ("a2", "smptehdbars"), ("b2", "mandelbrot")):
            make_video(self.library / f"{name}.mp4", *H264, picture=picture, sound=False,
                       seconds=3 if name.endswith("1") else 4)
        store = Store(self.data)
        store.add_folder(str(self.library))
        store.scan()
        media = Media(store)
        similar = Similar(store, media)
        self.addCleanup(media.pool.shutdown)
        self.addCleanup(similar._stop_worker)
        if not similar.supported():
            self.skipTest("no engine for this computer")
        for rec in store.videos.values():
            vectors = similar._describe(similar.frames(rec))
            self.assertEqual({len(v) for v in vectors}, {DIM})
            similar._learn(rec, vectors)
        best = {rec["name"]: store.videos[similar.rank(rec["id"])[0]]["name"] for rec in store.videos.values()}
        self.assertEqual(best, {"a1": "b2", "b2": "a1", "b1": "a2", "a2": "b1"})


if __name__ == "__main__":
    unittest.main()
