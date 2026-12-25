#!/bin/bash
# Home Reels.app: opens a Terminal window running Home Reels.command.
# Nothing runs in the background: that window is the server. Close it, press
# Ctrl+C, use the power button in the site, or just close the tab (it stops
# about a minute later) and everything stops.
HERE="$(cd "$(dirname "$0")" && pwd)"
exec open -a Terminal "$HERE/../Resources/app/Home Reels.command"
