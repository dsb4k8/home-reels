# Home Studio

A private, Netflix-style front end for the video folders on your Mac.
Browse everything as rows of thumbnails, type a few letters to find the thing
on the tip of your tongue, and press Enter: it plays in **mpv**, so playback
speed and every key you already use (`.` `,` `[` `]` `d` `m` …) stay the same.

## Privacy

- The server listens on **127.0.0.1 only**; nothing on your network can reach it.
- It makes **no outside requests**: no CDNs, web fonts, analytics or update checks.
  The page's Content-Security-Policy only allows loading from itself.
- It refuses requests that don't address it as `127.0.0.1`/`localhost`, and
  refuses cross-site POSTs, so a web page you visit can't poke at it.
- Your videos are never copied or modified. Thumbnails, durations and your folder
  list live in `~/Library/Application Support/HomeStudio/`.
- Python standard library only: no third-party packages to trust.

## Setup (about 2 minutes)

1. Install the players and tools, if you don't have them:

   ```sh
   brew install mpv ffmpeg python
   ```

2. Build the launcher app (from this folder):

   ```sh
   ./macos/build-app.sh
   ```

   This creates **Home Studio.app** in `~/Applications`. Open it from Spotlight or
   Launchpad, or drag it to your Dock.

3. Open Home Studio, click **Add a folder…**, and pick e.g. your `Home Videos`
   folder. Add as many folders as you like from **Library**; they're remembered.

macOS may ask once whether Python can access a folder (Desktop, Documents,
Downloads or an external drive). Say yes, since that's the server reading your videos.

Prefer the terminal? `python3 server.py` runs the same thing; open
http://127.0.0.1:8765. `python3 server.py --add-folder "~/Home Videos"` adds
a folder without the browser.

## Using it

| In Home Studio | |
|---|---|
| Just start typing, or `/` | Search: case-insensitive substring on the path, like `find -ipath "*term*"`. Several words must all match, in any order. |
| `Enter` | Play the selected (or first) result |
| `Shift`+`Enter` / **Shuffle** | Shuffle everything on screen in mpv, like `mpv --shuffle` |
| Arrow keys | Move between titles |
| Hover and move the mouse across a thumbnail | Scrub through 8 frames of the video |
| `R` or the folder icon | Show the file in Finder |
| `Esc` | Clear search |

In mpv, your usual keys apply: `.`/`,` frame step, `[`/`]` speed (Backspace
resets), `d` deinterlace, `m` mute, `>`/`<` next/previous, plus your own
`~/.config/mpv/input.conf`.

By default Home Studio **reuses one mpv window**: clicking another title replaces
what's playing instead of stacking windows. Turn that off under **Library**.

Searches are bookmarkable (`http://127.0.0.1:8765/?q=lisbon`).

## Options

- **App-style window** (no browser tabs or address bar): set
  `HOMESTUDIO_APP_WINDOW=1` in the launcher (`Home Studio.app/Contents/MacOS/HomeStudio`)
  and have Chrome, Brave or Edge installed. In Safari you can also use
  File › Add to Dock on the page.
- **Port**: `HOMESTUDIO_PORT` (default 8765).
- **mpv flags**: add them to `"mpv_extra_args"` in
  `~/Library/Application Support/HomeStudio/config.json`, e.g. `["--fs"]`.
- **Stop the server**: Library › Quit Home Studio. Opening the app starts it again.

## Files

```
server.py            local server (scan, search data, thumbnails, mpv handoff)
static/              the site (HTML, CSS, JS; no external assets)
macos/build-app.sh   builds Home Studio.app
macos/launcher.sh    what the app runs: start server if needed, open the site
macos/icon.png       app icon
```

Logs: `~/Library/Logs/HomeStudio.log`. Uninstall: delete the app and
`~/Library/Application Support/HomeStudio/`.

## How it was tested

Built and tested in a Linux sandbox with 19 generated sample videos (mp4, mkv,
webm, mov, avi, flv, wmv) in two library folders, real ffmpeg thumbnails, and
real mpv (headless) for playback, shuffle and window reuse. Search stays under
70 ms with 5,000 titles. The launcher script was tested with `open`/`osascript`
stubbed out. **Not yet run on a real Mac**: the native folder picker
(`osascript`), `.icns` icon and the Finder reveal are macOS-only and untested.
