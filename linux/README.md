# Home Reels on Linux Mint

The same private player as on the Mac, packaged as a normal Mint app.

## Install

1. Download **home-reels-3.16.deb** from the [latest release](https://github.com/dsb4k8/home-reels/releases/latest)
   and double-click it. To build it yourself instead, run `bash linux/build-deb.sh`,
   which puts it in `linux/`.
2. Click **Install** and enter your password. Mint adds anything missing
   (ffmpeg and a few small tools) from its own software sources; that is the
   only step that needs the internet.

Or in a terminal, from the folder it is in: `sudo apt-get install ./home-reels-3.16.deb`. Use this if
Mint's installer window stops with an error.

### Coming from Home Studio

This app was called Home Studio up to version 3.7. Turn it off, then install as above:
the new package takes the old one's place, and the first start keeps your folders, watch
history and caption download. If you had an icon on your desktop or panel, add it again.

## Start it

Open the Mint menu, type **Home Reels**, press Enter. A terminal window opens
(that window *is* the server) and the site opens in your default browser.

For a double-click icon, right-click Home Reels in the menu and choose
**Add to desktop** (or **Add to panel**).

The first time, click **Add a folder…** and choose your video folder. Add as many
as you like; they're remembered.

## Captions and translation

Press **CC** in the player (or `v`). Two small buttons appear next to it:

| Button | Key | What it does |
|---|---|---|
| **CC** | `v` | Captions on / off |
| **Aa** | `c` | Style: white on black, black on white, black or white with no background. The button shows the current one. |
| **EN** | `j` | Text: English, the original language, both, or the video's own subtitles if it has any |

- **One-time setup.** The first time, it offers a 0.9 GB download (about 0.6 GB
  on disk afterwards): the Whisper speech model from GitHub and its engine,
  sherpa-onnx, from PyPI. Nothing is fetched until you click Download, and each
  file is checked against a fixed fingerprint. It carries on if it's cut off.
- **Offline after that.** Listening and translating happen on this computer.
- **Language is detected again for every stretch of speech**, not once per video,
  so an English "Okay!" before a Spanish video, or a video that keeps switching,
  comes out right. Speech is translated to English only; that's what the model can do.
- Captions are made a few minutes ahead while you watch, starting where you are, and
  kept so a title is instant next time. Delete `~/.local/share/home-reels/captions/titles/`
  to forget them, or the whole `captions/` folder to remove the model too.
- The speech engine is a separate low-priority process, only running while captions
  need it. It uses up to 4 cores and about 1 GB of memory. If your computer
  can't keep up, it switches to a smaller, less accurate model by itself.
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
  `~/.local/share/home-reels/`. Delete it to start over, or set `"similar": false` in
  `config.json` there to turn it off.

## Search while watching

A magnifying glass sits at the top right and comes and goes with the title. Rest the
mouse on it and a search field slides open (or press `Ctrl`+`F`). Matches drop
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

## Turn it off

Any of these stops everything: the power button on the site, closing the
terminal window, Ctrl+C in it, or closing the browser tab (it stops about a
minute later). It never starts at login and never runs in the background.

To check: `ss -ltn | grep 8765` prints nothing.

## Privacy

Same as the Mac version: it listens on 127.0.0.1 only, makes no outside requests
(except the caption download, if you click it), other websites can't use it, and your videos are never changed. The package only
copies files. It has no install scripts and adds no service. Everything it runs is
readable in `/usr/share/home-reels/`.

The folder list, small posters and watch history are in
`~/.local/share/home-reels/`, readable only by you.

## Uninstall

`sudo apt remove home-reels`, then delete `~/.local/share/home-reels/` if you
want the history and posters gone too.

## Notes

- Conversion of avi, wmv, flv and similar files uses the processor (x264), not
  the graphics card. mp4, webm and most mkv files don't need converting.
- **Open in mpv** appears if mpv is installed: `sudo apt install mpv`.
- Rebuild the package from source with `bash linux/build-deb.sh`.

## How it was tested

Captions: in Firefox, with a 53-second video that starts with one English word and
then moves through Spanish, French, English, German, Japanese, Russian, Chinese and
back. Most of that speech was computer-generated and clearer than real recordings.

Similar videos and next / previous: in Chrome only, with 107 short real-world clips.

On Ubuntu 24.04, which Mint 22 is built on, in a sandbox: installed from the
.deb, started from its menu entry and by opening the icon in Nemo (Mint's file
manager), picked a folder, and played mp4, mkv (H.264 and HEVC), webm, avi, wmv,
flv and an interlaced tape in Firefox with the mpv keys. Closing the terminal
window, Ctrl+C and closing the tab each stopped the server and every ffmpeg.
The server also ran on Python 3.8 and 3.10, the versions in Mint 20 and 21.

Version 3.7, before the rename, also runs on a real Linux Mint machine.
