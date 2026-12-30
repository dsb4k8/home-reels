# Home Reels

Home Reels is a private, Netflix-style home for the videos already on your computer. It
turns your folders into rows of posters, finds a video from a few letters of its name, and
plays it in your browser using the same keybindings as [mpv](https://mpv.io), a
keyboard-driven video player.

Everything runs on your own machine, with no account, no cloud services, no uploads, and
no tracking.

![The home page: a featured video above rows of posters](screenshots/home.png)

## Install

### Mac

1. **[Download Home Reels for Mac](https://github.com/dsb4k8/home-reels/releases/latest/download/Home-Reels-Mac.zip)**.
2. In your Downloads folder, double-click **Home-Reels-Mac.zip** to unzip it (Safari may
   have done this already). Open **Home-Reels-Mac.dmg** and drag **Home Reels** onto the
   **Applications** folder next to it.
3. Open **Home Reels** from Applications. macOS will say it can't open the app, because
   I don't pay for an Apple developer account. Click **Done**, then open
   **System Settings > Privacy & Security**, scroll down and click **Open Anyway**. You will
   only need to do this once per version.

It works on Apple silicon and Intel Macs with macOS 11 or later.

### Linux Mint, Ubuntu or Debian

1. **[Download Home Reels for Linux](https://github.com/dsb4k8/home-reels/releases/latest/download/Home-Reels-Linux.deb)**
   (for 64-bit Intel or AMD computers).
2. Double-click the downloaded file, click **Install** and enter your password.
3. Open **Home Reels** from your applications menu.

If the installer window stops with an error, open a terminal, paste this and press Enter:

```sh
sudo apt-get install ~/Downloads/Home-Reels-Linux.deb
```

### Windows

There's no Windows version yet.

### Selecting your video directory

Home Reels opens in your web browser. Click **Add a folder…** to choose which directories
videos will be shown from. Nested folders are included in the selection, and you can add
more than one.

To turn it off, press the power button at the top of the page. If you only close the
browser tab, Home Reels stops by itself about a minute later. On Linux, a terminal window
remains open while Home Reels runs, and closing it turns everything off.

## Why I built it

I had a huge local archive of home videos from the last few decades, spread across
countless nested folders on my computer. Finding one to play was a huge point of
friction: navigating the sprawling directories by hand could take up to 5 minutes.

Searching by name only went so far. Some of the videos still had the default titles they
were saved with, like `MOV_0042.mp4`, which say nothing about what's in them. This is what
motivated the idea for a video player that could locate and suggest videos by content
similarity, based on the video frames themselves.

Home Reels is my attempt to solve this locally, without any of my videos leaving my
computer.

## Features

### Finding videos

- **It finds videos locally as you type.** Each word can match any part of a file or folder
  name, in any order, so `lis 2009` finds `2009/Trip to Lisbon.mp4`. The full list is
  already loaded in the page, so results update with every letter.
- **It previews videos when you hover over them.** Rest the mouse on a poster and the real
  video plays, muted. Previews are streamed from the original file, so only one small
  poster is stored per video.
- **It suggests similar videos** by comparing their frames, not their titles. The first
  demo below shows how.

### Playback

- **It plays almost any video file.** Browsers only understand some video
  formats, so playback modes are chosen dynamically and include: simply playing the file
  as it is, remuxing it (playing the same video in a new container), or transcoding it
  (re-encoding it live with ffmpeg). Home Reels picks the lightest one that works for
  each file. That covers mp4, mov, webm, mkv, avi, wmv, flv and more, without changing the
  original or saving a converted copy.
- **It captions speech and translates it to English.** OpenAI's Whisper, a speech
  recognition model, runs on your computer. It detects the language again for each stretch
  of speech, so it can follow a video that switches languages partway through.
- **It remembers where you stopped.** Your position is saved every few seconds, and
  unfinished videos wait in a "Continue watching" row on the home page.

### Controls

- **It keeps mpv's keybindings.** I was already using mpv to watch these videos, so I kept
  its keys for stepping through a video one frame at a time, changing the speed,
  deinterlacing old footage and looping a section or the whole video.
- **It goes in and out of a video as you scroll.** Scroll up at the top of the home page
  and the featured video fills the window. Click it to open it in the player, or scroll
  down to return to the page.
- **It takes you back to the video you came from.** Each video you open adds a step to the
  browser's history, so the Back button returns you to the last one, at the spot where you
  left it.

![The player, with similar videos in the sidebar](screenshots/player.png)

## See it in action

**Similar videos.** As you can see, the videos in this demo are generically titled.
Instead of relying on titles, Home Reels extracts frames locally and compares them as
embeddings (numerical summaries of what's in each frame). That way, similar videos can
still be found even when they lack the useful metadata needed for a targeted search.

![Opening four different clips, each with similar ones listed beside it](screenshots/similar-videos.gif)

[CLIP](https://github.com/openai/CLIP), an image model that comes with Home Reels, turns
up to 12 frames from each video into vector representations. Each frame is represented by
a sequence of 512 numbers, and these sequences are compared to determine how similar two
videos are. The first pass compares the overall look of every video, and the second
compares the closest candidates frame by frame, so a shared scene counts wherever it
appears. Each video is processed once, in the background, and only the numbers are kept
(about 8 KB per video).

**Playing similar videos in a row.** The "Queue all" switch turns the similar videos into
a playlist that starts after the current video. The list normally changes with every video
you open, but it holds still while the switch is on.

![Queueing similar origami clips, then going to the next two and back one](screenshots/play-similar.gif)

**Controlling playback with mpv's keybindings.** This clip is paused, stepped back and
forward one frame at a time, slowed to quarter speed, then looped over a single second.
Deinterlacing (`d`) removes the comb-like lines that older camcorder footage can show on a
modern screen, and ffmpeg does it live.

![A blue jay stepped frame by frame, slowed down and looped, with each key shown as it is pressed](screenshots/player-keys.gif)

**Scrolling in and out of a video.** The featured video carries on from the same frame when
it opens in the player. To make that work, the player loads the video behind the preview
and waits until both are at the same moment before it fades in.

![The featured video filling the window, opening in the player and shrinking back](screenshots/scroll.gif)

**Browsing the library.** When you don't know what you're looking for, you can scroll
through the rows and rest the mouse on any poster to preview it. The preview starts a
fifth of the way in, or where you left off.

![Previewing posters and scrolling through the library](screenshots/library.gif)

The clips are by [these Flickr users](screenshots/CREDITS.md), shared under CC BY 2.0.

## Keybindings

These are the ones you'll use most while a video is playing. All of them match mpv's
defaults except `s` and `b`, which mpv uses for screenshots and debanding. Press `?` at
any time for the full list, even while a video is playing.

| Key | What it does |
|---|---|
| `Space` | Pause or resume |
| `.` `,` | Step one frame forward / back |
| `[` `]` | Play slower / faster (`Backspace` returns to normal speed) |
| `←` `→` | Jump back / forward 5 seconds |
| `>` `<` | Go to the next / previous video |
| `b` | Go back to the video you came from |
| `m` | Mute or unmute |
| `d` | Turn deinterlacing on or off |
| `l` | Loop a section: press at the start, at the end, and again to stop |
| `L` | Loop the whole video, or stop looping it |
| `v` | Turn captions on or off |
| `s` | Show or hide similar videos |
| `f` | Enter or leave full screen |

## Privacy

- **Only your computer can reach it.** It listens on `127.0.0.1`, the address a computer
  uses to talk to itself, so nothing else on your network can connect. A new secret key at
  each launch keeps other websites you visit from using it.
- **It only goes online if you ask.** Captions need a one-time download of the speech
  model and its engine (0.9 GB), and each file is checked against a known fingerprint (a
  SHA-256 hash). After that, captions work offline.
- **Your videos are never changed, copied or uploaded.** It saves small posters, your
  folder list, your watch history, any captions you make and the embeddings used to find
  similar videos. All of that stays in one folder you can delete.

The [Mac guide](macos/README.md#privacy-and-security) explains the protections in detail.

## Good to know

- Captions are made by a speech model, so expect mistakes, especially with names, singing
  and people talking over each other. English is the only language it can translate into.
- Similar videos are a best guess. With the 79 demo clips, covering 19 subjects, the top
  suggestion was the same subject for 73 of them. The misses included a piano matched with
  a guitar, and a flower matched with a butterfly on flowers.
- Similar videos need macOS 13.4 or later, or 64-bit Intel or AMD Linux. Everything else
  works without them.
- Older formats such as avi and wmv use more of your processor, because they have to be
  transcoded live.

## Run it from the source code

You don't need this to use Home Reels, only to change it or look inside. It needs Python 3
and [ffmpeg](https://ffmpeg.org). The clone is about 140 MB, mostly the image model behind
similar videos and the demo GIFs on this page.

```sh
git clone --depth 1 https://github.com/dsb4k8/home-reels.git
cd home-reels
python3 server.py --open
```

On a Mac, `brew install ffmpeg python` installs both. To build the downloads yourself, run
`bash linux/build-deb.sh` on Linux or `bash macos/build-dmg.sh` on a Mac.

## More

- The full guides for [Mac](macos/README.md) and [Linux](linux/README.md) cover setup
  and explain each feature in more detail.
- [HISTORY.md](HISTORY.md) explains how the history of this repository was made.

Home Reels itself is plain Python and JavaScript, so the basics don't need any extra
packages. It relies on [ffmpeg](https://ffmpeg.org) for video,
[CLIP](https://github.com/openai/CLIP) and [ONNX Runtime](https://onnxruntime.ai) (the
engine that runs CLIP) for similar videos, and
[Whisper](https://github.com/openai/whisper) through
[sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx) for captions.

## License

[MIT](LICENSE). The bundled model and libraries in [engine/](engine) keep their own
licences, which are in that folder. The video clips in the demos belong to their makers
and are [credited here](screenshots/CREDITS.md).
