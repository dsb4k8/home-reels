# Home Studio on Linux Mint

The same private player as on the Mac, packaged as a normal Mint app.

## Install

1. Copy **home-studio.deb** to the Mint machine and double-click it.
2. Click **Install** and enter your password. Mint adds anything missing
   (ffmpeg and a few small tools) from its own software sources; that is the
   only step that needs the internet.

Or in a terminal: `sudo apt install ~/Downloads/home-studio.deb`

## Start it

Open the Mint menu, type **Home Studio**, press Enter. A terminal window opens
(that window *is* the server) and the site opens in your default browser.

For a double-click icon, right-click Home Studio in the menu and choose
**Add to desktop** (or **Add to panel**).

The first time, click **Add a folder…** and choose your video folder. Add as many
as you like; they're remembered.

## Turn it off

Any of these stops everything: the power button on the site, closing the
terminal window, Ctrl+C in it, or closing the browser tab (it stops about a
minute later). It never starts at login and never runs in the background.

To check: `ss -ltn | grep 8765` prints nothing.

## Privacy

Same as the Mac version: it listens on 127.0.0.1 only, makes no outside requests,
other websites can't use it, and your videos are never changed. The package only
copies files. It has no install scripts and adds no service. Everything it runs is
readable in `/usr/share/home-studio/`.

The folder list, small posters and watch history are in
`~/.local/share/homestudio/`, readable only by you.

## Uninstall

`sudo apt remove home-studio`, then delete `~/.local/share/homestudio/` if you
want the history and posters gone too.

## Notes

- Conversion of avi, wmv, flv and similar files uses the processor (x264), not
  the graphics card. mp4, webm and most mkv files don't need converting.
- **Open in mpv** appears if mpv is installed: `sudo apt install mpv`.
- Rebuild the package from source with `bash linux/build-deb.sh`.

## How it was tested

On Ubuntu 24.04, which Mint 22 is built on, in a sandbox: installed from the
.deb, started from its menu entry and by opening the icon in Nemo (Mint's file
manager), picked a folder, and played mp4, mkv (H.264 and HEVC), webm, avi, wmv,
flv and an interlaced tape in Firefox with the mpv keys. Closing the terminal
window, Ctrl+C and closing the tab each stopped the server and every ffmpeg.
The server also ran on Python 3.8 and 3.10, the versions in Mint 20 and 21.

**Not yet run on a real Mint machine**, so the Cinnamon menu, its "Add to
desktop" item and Mint's own package installer window are untested.
