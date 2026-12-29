"""How each kind of file will be played: as it is, repackaged or transcoded.

probe() offers the page two things: "direct", when a browser can play the file
untouched, and "copy", when only the wrapper has to change. With neither, the
video is transcoded. The page's own half of the choice is in page.test.js.
"""
import json
import subprocess
import unittest

from common import AAC, H264, TempDirTest, make_video
from server import Media, Store


class PlaybackTest(TempDirTest):
    def load(self, name, *codec, **options):
        make_video(self.library / name, *codec, **options)
        store = Store(self.data)
        store.add_folder(str(self.library))
        store.scan()
        media = Media(store)
        self.addCleanup(media.pool.shutdown)
        rec = next(iter(store.videos.values()))
        return media, rec, media.probe(rec)

    def test_mp4_with_h264_and_aac_plays_as_it_is(self):
        _, _, info = self.load("a.mp4", *H264, *AAC)
        self.assertRegex(info["direct"], r'^video/mp4; codecs="avc1\.6400\w\w, mp4a\.40\.2"$')
        self.assertAlmostEqual(info["duration"], 2, delta=0.2)

    def test_webm_with_vp9_and_opus_plays_as_it_is(self):
        _, _, info = self.load("a.webm", "-c:v", "libvpx-vp9", "-pix_fmt", "yuv420p", "-c:a", "libopus")
        self.assertEqual(info["direct"], 'video/webm; codecs="vp09.00.10.08, opus"')

    def test_mkv_with_h264_is_only_repackaged(self):
        _, _, info = self.load("a.mkv", *H264, *AAC)
        self.assertEqual(info["direct"], "")
        self.assertTrue(info["copy"].startswith("avc1."))

    def test_mp4_with_sound_browsers_cannot_play_is_repackaged(self):
        _, _, info = self.load("a.mp4", *H264, "-c:a", "ac3")
        self.assertEqual(info["direct"], "")
        self.assertTrue(info["copy"])

    def test_old_avi_is_transcoded(self):
        _, _, info = self.load("a.avi", "-c:v", "mpeg4", "-c:a", "mp3")
        self.assertEqual((info["direct"], info["copy"]), ("", ""))

    def test_h264_with_colours_browsers_cannot_show_is_transcoded(self):
        _, _, info = self.load("a.mp4", "-c:v", "libx264", "-pix_fmt", "yuv444p", *AAC)
        self.assertEqual((info["direct"], info["copy"]), ("", ""))

    def test_interlaced_video_is_noticed(self):
        _, _, info = self.load("a.mpg", "-c:v", "mpeg2video", "-flags", "+ildct+ilme",
                               "-vf", "setfield=tff", "-c:a", "mp2")
        self.assertTrue(info["interlaced"])

    def stream(self, media, rec, start, mode):
        """What the browser would receive, as ffprobe sees it."""
        out = self.tmp / "stream.mp4"
        with open(out, "wb") as f:
            subprocess.run(media.stream_cmd(rec, start, mode, False, False, True), stdout=f, check=True)
        found = json.loads(subprocess.run(
            ["ffprobe", "-v", "error", "-of", "json", "-show_streams", "-show_format", str(out)],
            check=True, capture_output=True).stdout)
        return {s["codec_type"]: s["codec_name"] for s in found["streams"]}, float(found["format"]["duration"])

    def test_transcoding_produces_h264_and_aac(self):
        media, rec, _ = self.load("a.avi", "-c:v", "mpeg4", "-c:a", "mp3")
        codecs, _ = self.stream(media, rec, 0, "transcode")
        self.assertEqual(codecs, {"video": "h264", "audio": "aac"})

    def check_repackaging(self, name, *sound):
        # Copied video can only start on a keyframe, and there is one every second here.
        media, rec, _ = self.load(name, *H264, *sound, seconds=6)
        start = media.keyframe_before(rec, 3.7)
        self.assertAlmostEqual(start, 3, delta=0.05)
        codecs, length = self.stream(media, rec, start, "copy")
        self.assertEqual(codecs, {"video": "h264", "audio": "aac"})
        self.assertAlmostEqual(length, 3, delta=0.2)  # from there to the end, and no more

    def test_repackaging_an_mp4_starts_at_the_keyframe_before_the_spot(self):
        self.check_repackaging("a.mp4", "-c:a", "ac3")

    # Known bug: ffmpeg starts one keyframe too early in MKVs with B-frames, so
    # after skipping, the picture is behind the time shown. Remove this line once fixed.
    @unittest.expectedFailure
    def test_repackaging_an_mkv_starts_at_the_keyframe_before_the_spot(self):
        self.check_repackaging("a.mkv", *AAC)


if __name__ == "__main__":
    unittest.main()
