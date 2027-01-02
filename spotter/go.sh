#!/bin/sh
# Update from GitHub (when there's internet), then start the spotter on the phone's camera.
#   sh go.sh         update and run
#   sh go.sh keep    also save every still in ~/spotter-stills (about 0.3 MB each, so delete them after)
cd "$(dirname "$0")" || exit 1
git pull --ff-only || echo "Couldn't update (no internet?). Running what's here."
if [ "$1" = "keep" ]; then
    exec python server.py --termux-camera --keep "$HOME/spotter-stills"
fi
exec python server.py --termux-camera
