#!/bin/sh
# Starts the spotter on the phone's camera (Termux:API). To get the latest version first, run: sh update.sh
#   sh go.sh         run
#   sh go.sh keep    also save every still in ~/spotter-stills (full-size pictures, several MB each: delete them after)
cd "$(dirname "$0")" || exit 1
command -v termux-wake-lock >/dev/null && termux-wake-lock        # keep the phone awake while this runs
if [ "$1" = "keep" ]; then
    exec python server.py --termux-camera --keep "$HOME/spotter-stills"
fi
exec python server.py --termux-camera
