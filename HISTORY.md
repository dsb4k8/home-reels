# How this history was made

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

What is missing or different:

- The `v1` screenshots are lost. The screenshots in `v2` and later are the originals,
  and aren't always retaken for each version.
- Work between two packaged versions is one commit; smaller steps aren't invented.
- Scripts are marked executable throughout. The 3.4 to 3.7 Mac zips had lost that.
