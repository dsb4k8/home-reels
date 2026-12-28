# Home Reels

A private, Netflix-style home for the videos already on your computer. Browse your
folders as rows of posters, type a few letters to find the one on the tip of your
tongue, and play it right there with [mpv](https://mpv.io)'s keys.

It runs entirely on your own machine. There's no account, no uploading and no tracking.

![The home page: a featured video above rows of posters](screenshots/home.png)

## What it does

- **Finds things fast.** Just start typing. Search looks at file and folder names,
  and several words can go in any order.
- **Plays almost anything.** mp4, mov, webm, mkv, avi, wmv, flv and more. What a browser
  can't play is converted on the fly, without changing your files.
- **Keeps mpv's keys.** Step frame by frame, change speed, deinterlace, loop a section.
- **Previews on hover.** Rest the mouse on a poster and the real video plays, muted.
- **Suggests similar videos** by what's in the picture, not by title.
- **Captions speech and translates it to English**, even when the language changes
  partway through.
- **Remembers where you stopped**, so you can pick a video up again later.

![The player, with similar videos in the sidebar](screenshots/player.png)

## See it in action

**Similar videos.** A circuit board, a 3D printer, a coffee and a stir-fry each bring up
their own kind first. The clips have plain numbers for names, so the matches come only
from the pictures.

![Opening four different clips, each with similar ones listed beside it](screenshots/similar-videos.gif)

**Play these.** One switch turns the similar videos into a playlist.

![Playing through a row of origami clips](screenshots/play-similar.gif)

**mpv's keys.** Half speed, one frame at a time, deinterlace and mute.

![A hummingbird slowed down and stepped frame by frame](screenshots/player-keys.gif)

**Browsing.** Rest the mouse on a poster to preview it, or scroll through everything.

![Previewing posters and scrolling through the library](screenshots/library.gif)

The clips are by [these Flickr users](screenshots/CREDITS.md), shared under CC BY 2.0.

## Install

You need Python 3 and [ffmpeg](https://ffmpeg.org). The download is about 100 MB,
because the image model behind similar videos is included.

### Linux Mint, Ubuntu or Debian (64-bit Intel or AMD)

```sh
git clone https://github.com/dsb4k8/home-reels.git
cd home-reels
bash linux/build-deb.sh
sudo apt-get install ./linux/home-reels-3.8.deb
```

This also installs ffmpeg if it's missing. Then open **Home Reels** from your
applications menu.

### Mac

```sh
brew install ffmpeg python
git clone https://github.com/dsb4k8/home-reels.git
cd home-reels
bash "Home Reels.command"
```

Next time, double-click **Home Reels.command** in Finder. If macOS says it can't be
opened, see [the Mac guide](macos/README.md#setup).

### Windows

Windows hasn't been tested, and there's no Windows installer.

### Then

Your browser opens Home Reels. Click **Add a folder…** and choose where your videos are.

A terminal window opens too, and it stays open while Home Reels runs. To turn
everything off, close that window, close the browser tab or press the power button.
Nothing keeps running in the background.

## The keys to know

| Key | What it does |
|---|---|
| `Space` | Pause |
| `.` `,` | One frame forward / back |
| `[` `]` | Slower / faster (`Backspace` resets) |
| `←` `→` | Back / forward 5 seconds |
| `>` `<` | Next / previous video |
| `m` · `d` | Mute · deinterlace |
| `v` | Captions |
| `s` | Show or hide similar videos |
| `f` | Fullscreen |

Press `?` in the library for the rest.

## Privacy

- **Only your computer can reach it.** It listens on `127.0.0.1`, not on your network,
  and it blocks requests from other websites.
- **It makes one kind of outside request, and only if you ask.** The first time you use
  captions, it offers to download the speech model (0.9 GB). After that, captions work
  offline.
- **Your videos are never changed, copied or uploaded.** It saves small posters, your
  folder list, your watch history, any captions you make and a few numbers for finding
  similar videos. All of that stays in one folder you can delete.

The [Mac guide](macos/README.md#privacy-and-security) explains the protections in detail.

## Good to know

- Captions are made by a machine, so expect mistakes, especially with names, singing and
  people talking over each other. Translation is into English only.
- Similar videos need macOS 13.4 or later, or 64-bit Intel or AMD Linux. Everything else
  works without them.
- Older formats such as avi and wmv use some processor time while they play.

## More

- Full guides: [Mac](macos/README.md) · [Linux](linux/README.md)
- [How the history of this repository was made](HISTORY.md)

Home Reels itself is plain Python and JavaScript, with no packages to install for the
basics. It relies on [ffmpeg](https://ffmpeg.org) for video, OpenAI's
[CLIP](https://github.com/openai/CLIP) and [ONNX Runtime](https://onnxruntime.ai) for
similar videos, and [Whisper](https://github.com/openai/whisper) through
[sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx) for captions.

## License

[MIT](LICENSE). The bundled model and libraries in [engine/](engine) keep their own
licences, which are in that folder. The video clips in the demos belong to their makers
and are [credited here](screenshots/CREDITS.md).
