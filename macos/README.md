# Home Reels on a Mac

The full guide for the Mac. For Linux, see [linux/README.md](../linux/README.md).

A private, Netflix-style player for the video folders on your Mac. Browse
everything as rows of posters, hover to see the real video play, type a few
letters to find the thing on the tip of your tongue, and press Enter. It plays
right in the page with **mpv's keys**: `.` `,` frame step, `[` `]` speed,
`d` deinterlace, `m` mute and the rest.

## Privacy and security

- The server listens on **127.0.0.1 only**; nothing on your network can reach it.
- It makes **no outside requests**: no CDNs, web fonts, analytics or update checks.
  The one exception is the caption download, and only if you click it (see Captions).
  The page's Content-Security-Policy only allows loading from itself.
- **Other websites can't use it.** Each launch makes a new secret key that the
  page receives as an HttpOnly, SameSite=Strict cookie, and every request except
  the front page must carry it. On top of that, requests a browser marks as started by
  another site (even another port on this Mac) are refused, the `Host` must be
  `127.0.0.1`/`localhost` (blocks DNS-rebinding), POSTs from a foreign `Origin`
  are refused, and there are no CORS headers. Tested with a page on another origin
  trying fetch, form-style POST, `<img>` and `<video>`: all blocked.
- **It only serves your videos.** Files are served by an id from the scan, never by
  path; the scan only takes regular files that really live inside the folders you
  added (a symlink pointing elsewhere is skipped). Static files are confined to `static/`.
- Your videos are never copied or modified. The only things stored are one small
  poster per title (about 10 to 40 KB), the folder list and your watch history, all in
  `~/Library/Application Support/HomeReels/`. Hover previews are streamed, not saved.
- Python standard library only (captions add their own engine), and no third-party JavaScript. Programs already
  running as you on this Mac can reach 127.0.0.1 like any local app, but they could
  read your files directly anyway.
- `xattr -dr com.apple.quarantine` (below) only removes macOS's "downloaded from
  the internet" tag from this folder's files. It doesn't open ports or change settings.

## Setup

1. Install the tools, if you don't have them:

   ```sh
   brew install ffmpeg python
   ```

   (`mpv` is optional now; if it's installed you get an **Open in mpv** button.)

2. If you downloaded a zip, unzip it, then in Terminal clear macOS's download flag and
   start it (once). Change the path if your folder is somewhere else; a `git clone`
   doesn't have the flag:

   ```sh
   cd ~/Downloads/home-reels-3.16 && xattr -dr com.apple.quarantine . && bash "Home Reels.command"
   ```

   After that you can just **double-click `Home Reels.command`** in Finder. A
   Terminal window opens (that window *is* the server; close it to stop) and your
   browser opens the site.

   Why: macOS blocks scripts downloaded from the internet, and on recent versions
   right-click › Open no longer gets around it. Instead of the command above you can
   also go to System Settings › Privacy & Security and click **Open Anyway**. Running
   it as `bash "Home Reels.command"` from Terminal always works, even without
   clearing the flag.

   Want a Dock icon? Run `bash macos/build-app.sh` from the unzipped folder: it
   makes **Home Reels.app** in `~/Applications`, which simply opens that same
   Terminal window. Nothing ever runs hidden in the background.

3. Click **Add a folder…** and pick e.g. your `Home Videos` folder. Add as many
   folders as you like from **Library**; they're remembered.

macOS may ask once whether Python can access a folder (Desktop, Documents,
Downloads or an external drive). Say yes; that's the server reading your videos.

### Coming from Home Studio

This app was called Home Studio up to version 3.7. Turn it off, then start **Home
Reels.command** from the new folder. The first start keeps your folders, watch history and
caption download. After that you can delete the old folder, and `Home Studio.app` if you
made one.

## Turning it off

Home Reels only runs while its Terminal window is open, and any of these stops
it completely, including every ffmpeg it started:

- the **power button** (top right of the site), or Library › Turn off Home Reels
- **closing the browser tab**: it stops by itself about a minute later
  (also if the browser quits or crashes, within ~3 minutes)
- **Ctrl+C** in its Terminal window, or **closing that window**

To check nothing is left: `lsof -nP -iTCP:8765 -sTCP:LISTEN` prints nothing.
Don't want the auto-stop? Set `"auto_quit": false` in
`~/Library/Application Support/HomeReels/config.json`.

## Captions and translation

Press **CC** in the player (or `v`). Two small buttons appear next to it:

| Button | Key | What it does |
|---|---|---|
| **CC** | `v` | Captions on / off |
| **Aa** | `c` | Style: white on black, black on white, black or white with no background. The button shows the current one. |
| **EN** | `j` | Text: English, the original language, both, or the video's own subtitles if it has any |

- **One-time setup.** The first time, it offers a 0.9 GB download (about 0.6 GB on
  disk afterwards): the Whisper speech model from GitHub, and its engine
  (sherpa-onnx and numpy) from PyPI. Nothing is fetched until you click Download, and
  each file is checked against a fixed fingerprint. It carries on if it's cut off.
  Nothing is added to your Mac's own Python; it all stays in Home Reels's data folder.
- **Offline after that.** Listening and translating happen on this Mac.
- **Language is detected again for every stretch of speech**, not once per video,
  so an English "Okay!" before a Spanish video, or a video that keeps switching,
  comes out right. Speech is translated to English only; that's what the model can do.
- Captions are made a few minutes ahead while you watch, starting where you are, and
  kept so a title is instant next time. Delete `captions/titles/` in
  `~/Library/Application Support/HomeReels/` to forget them, or the whole
  `captions/` folder to remove the model too.
- The speech engine is a separate low-priority process, only running while captions
  need it. It uses up to 4 cores and about 1.2 GB of memory. If the Mac can't
  keep up, it switches to a smaller, less accurate model by itself.
- Works on Apple silicon and Intel, with Python 3.9 to 3.15 (macOS 11 or later).
- It's machine transcription: expect mistakes, above all with names, very short
  phrases, singing, and people talking over each other.

## The top video

The video at the top of the page is a random pick, playing without sound. When the page
is at its top, scroll up and it grows to fill the window, still muted. The top
bar stays there and fades with the title when the mouse rests; moving the mouse brings
both back.

- **Click it**, at either size, to open it in full screen, from the moment on screen. The player keeps
  its own mute setting. The **Play** button starts where you last left it instead.
  The picture carries straight on, so the similar videos stay closed until you press `s`.
- **Scroll down or press `Esc`** to go back to the page.
- A video of a very different shape, such as an upright phone video, is shown whole
  rather than cropped.

## Scroll up to go in, down to come out

Keep scrolling down over a video and it glides back to its place on the page. A small
scroll only shrinks it a little, and it eases back when you stop. Your spot is saved.
Over the similar videos, scrolling moves the list.

Scroll up over a video to go full screen; if it already is, nothing happens. The similar
videos close so the picture has all the room, and `s` brings them back. Browsers only
allow full screen shortly after a click or a key press. If it's been longer, the video
fills the window and offers "Click for full screen".

## Similar videos

The sidebar next to the video lists what looks most like it. `s`, the button in
the player, or the arrow at its top hides it and gives the video the whole width;
it stays that way until you bring it back.

**Queue all** (or `a`) turns the list into the playlist, and then reads **Queued ✓**.
Your video plays to its end, then the list plays from the top, and `>` `<` step through
it. The list holds still meanwhile. Turn it off and `>` `<` go back to the normal list
where you left it, and similar videos are worked out again for whatever is playing. It
also goes back to the normal list by itself after the last one, and starts off each time
you open a video from the library.

- **It compares the pictures, not the names.** Twelve frames spread over each video
  are described by an image model (CLIP) and compared scene by scene, so what's in
  them counts: the place, the activity, the kind of shot. Titles, folders and sound
  aren't used.
- **Nothing is downloaded.** The model comes with Home Reels, in `engine/`.
- **Each video is looked at once**, about a second or two each, at low priority while
  Home Reels is open. The one you're watching goes first. It stops when it's done
  or when you turn Home Reels off, and carries on from there next time.
- It keeps about 8 KB of numbers per video, and no pictures, in `similar.jsonl` in
  `~/Library/Application Support/HomeReels/`. Delete it to start over, or set `"similar": false` in
  `config.json` there to turn it off.
- Needs macOS 13.4 or later. On an older one everything else still works.

## Search while watching

A magnifying glass sits at the top right and comes and goes with the title. Rest the
mouse on it and a search field slides open (or press `Ctrl`+`F` / `⌘F`). Matches drop
down under it while your video keeps playing. It searches the same way as the library.
`↑` `↓` choose, `Enter` or a click plays, and `<` brings you back to what you were watching.

Once you've typed something it stays open until you pick a video, press `Esc` or click
elsewhere. The player's keys are off while it's open, except `Space` in an empty field,
which still pauses. In fullscreen, `Esc` also leaves fullscreen, because the browser
keeps that key for itself.

## Next and previous

`>` and `<` (or the buttons) step through the list you started from, in the order
shown: all the search results, or the row you clicked in. The next one also starts
by itself when a video ends. A pick from the sidebar is slotted in after the
current video, so `<` brings you back.

## How playback works

| Your file | What happens | Cost |
|---|---|---|
| mp4 / mov / m4v / webm with normal codecs | Played as it is, straight from disk | None |
| mkv (or mp4) with H.264 / HEVC inside | Repackaged on the fly; the video isn't re-encoded | Next to nothing |
| avi, wmv, flv, mpg, DV, odd codecs | Transcoded live by ffmpeg (VideoToolbox hardware encoder on a Mac) | Some CPU while playing |
| `d` pressed | Deinterlaced live (bwdif, double rate like mpv) | Some CPU while on |

The bottom-right badge in the player says which one you're getting. Seeking works
the same in all cases; jumping outside what's loaded restarts the stream at the
new spot in well under a second. If a file won't play in the browser,
**Open in mpv** hands it over at the same position.

## Keys

| Library | |
|---|---|
| Just start typing, or `/` | Search: case-insensitive substring on the path, like `find -ipath "*term*"`. Several words must all match, in any order. A library folder's full name finds the videos directly inside it. |
| `Enter` / `Shift`+`Enter` | Play the selected title / shuffle everything shown |
| Arrow keys | Move between titles |
| Hover | Muted preview of the real video (resumes where you left off) |
| Scroll up at the top | The top video fills the window, muted. Click it for full screen; scroll down or `Esc` to go back |
| `W` · `R` | Toggle watched · show in Finder |
| `Esc` | Clear search |

| Player (mpv's defaults) | |
|---|---|
| `Space` / `p` | Pause |
| `.` / `,` | Frame forward / back (pauses, like mpv) |
| `[` `]` · `{` `}` · `Backspace` | Speed ×1.1 · ×2 · reset |
| `d` | Toggle deinterlace |
| `m` · `9` `0` | Mute · volume |
| `v` · `j` · `c` | Captions on / off · English, original or both · style |
| `←` `→` · `↑` `↓` | Seek 5 s · 60 s (`Shift` for 1 s / 5 s) |
| `>` `<` / `Enter` | Next / previous in the list you started from |
| `s` · `a` | Show / hide similar videos · queue them all |
| `Ctrl`/`⌘`+`F` | Search without leaving the video |
| `b` / browser Back | Back to the video you came from, where you left it |
| `l` | A-B loop: press at the start, at the end, and again to clear it |
| `L` | Loop the whole video, until you press it again or close the player |
| `o` · `?` | Show position · show the list of keys |
| `f` · `q` / `Esc` | Fullscreen · close |
| Mouse | Click pause, double-click fullscreen, scroll up for fullscreen, keep scrolling down to go back to the page |

Watch history: titles you stop partway show up in **Continue watching** and
resume where you left off. Past about 92% they're marked watched (✓).

## Options

- **Port**: `HOMEREELS_PORT` (default 8765).
- **Auto-stop**: `"auto_quit"` in config.json (default on).
- **Encoder**: `"video_encoder"` in
  `~/Library/Application Support/HomeReels/config.json` (blank = VideoToolbox if
  available, else libx264).
- **mpv flags** for Open in mpv: `"mpv_extra_args"` in the same file.
- **App-style window**: in Safari, use File › Add to Dock.

## Files

```
Home Reels.command  double-click to run (Terminal window = server)
server.py            local server: scan, posters, direct/remux/transcode streams
captions.py          captions: one-time setup, language checks, translation
similar.py           similar videos: looks at frames, compares them
engine/              the image model and what runs it, with their licences
static/              the site and player (no external assets)
macos/build-app.sh   optional: builds Home Reels.app
macos/launcher.sh    what the app runs (opens the .command in Terminal)
```

Uninstall: delete the folder,
the app and `~/Library/Application Support/HomeReels/`.

## How it was tested

Version 3.7, before the rename, has been tested on a real Mac. The checks below were automated.

In a Linux sandbox with headless Chrome against 22 generated videos: mp4, mov,
webm, mkv (H.264 and HEVC), avi, flv, wmv and an interlaced tape. All 22 play,
in direct, remux or live-transcode mode as expected. I also tested seeking far
outside the buffer, frame stepping both ways, speed, mute, deinterlace on and
off, shuffle with next/previous, resume, Continue watching, and hover and hero
previews. No ffmpeg processes are left behind afterwards, and the page made
zero outside requests.

Captions were tested the same way in Firefox, with a video that switches between
seven languages. For the Mac engine I checked that every file downloads, matches its
fingerprint, is signed, and finds all its libraries.

Similar videos and next / previous were tested in Chrome with 107 short real-world clips
in 28 kinds of activity, under meaningless names. The top suggestion showed the
same activity 63% of the time (picking at random: 3%). A mirrored, shrunken
and converted copy was matched to its original.

None of the automated checks ran in Safari. If anything misbehaves, the badge in the player and
`HOMEREELS_DEBUG=1` will help pin it down.
