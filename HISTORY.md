# How this history was made

The app was called **Home Studio** up to version 3.7, so that's the name in the older
commits. It has been **Home Reels** since 3.8.

The project was built from 21 to 23 December 2026 without version control. The
commits up to `v3.7` were put together afterwards, on 23 December 2026, and carry
the time each version was originally packaged.

- **`v3.0`, `v3.1`, `v3.2`, `v3.3`, `v3.4`, `v3.5`, `v3.6`, `v3.7`:** the app files
  match the released Mac zip and Linux .deb byte for byte, wherever that version had one.
- **`v1`, `v2` and the two commits between `v2` and `v3.0`:** their packages were
  overwritten at the time. They were recovered by replaying the recorded edits.
  Carrying that replay on to `v3.0` gives exactly the released `v3.0` files.
- **Packaging scripts and the Mac README** aren't in every release, so between
  releases they come from the same replay.

The history was tidied once more on 26 December 2026: an example folder name in the text,
metadata inside screenshots and links in the commit messages were changed or removed in
every commit. Apart from that example name, the app files are as described above.

## Versions

| Version | Packaged | Commit | What changed |
|---|---|---|---|
| 1 | 21 Dec 2026, 08:26 UTC | 031f0c1 | Home Studio v1: browse local videos and play them in mpv |
| 2 | 21 Dec 2026, 09:22 UTC | 13e374f | Play videos in the browser with mpv's keys |
| 3.0 | 21 Dec 2026, 09:41 UTC | 7e7fc4f | Turn off fully, and never run in the background |
| 3.1 | 22 Dec 2026, 04:25 UTC | c76fb93 | Add Linux Mint support, packaged as a .deb |
| 3.2 | 22 Dec 2026, 07:00 UTC | 0c460a0 | Add offline captions and translation to English |
| 3.3 | 22 Dec 2026, 07:08 UTC | bf339d5 | Bring captions to the Mac |
| 3.4 | 22 Dec 2026, 08:38 UTC | 936c8fa | Add the similar videos sidebar, and fix next / previous |
| 3.5 | 23 Dec 2026, 05:48 UTC | 08966f5 | Play the similar videos as a playlist |
| 3.6 | 23 Dec 2026, 05:50 UTC | 761c349 | Show the position in the similar playlist |
| 3.7 | 23 Dec 2026, 06:01 UTC | 245101d | Add search inside the player |

## What is missing or different

- The `v1` screenshots are lost. The screenshots in `v2` and later are the originals,
  and aren't always retaken for each version.
- Work between two packaged versions is one commit; smaller steps aren't invented.
- Scripts are marked executable throughout. The 3.4 to 3.7 Mac zips had lost that.
