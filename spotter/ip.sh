#!/bin/sh
# Starts the spotter on the Android IP Camera app's snapshot address. Start the app's server first, and lock its focus.
# To get the latest version first, run: sh update.sh
#   sh ip.sh                 run
#   sh ip.sh keep            also save every still in ~/spotter-stills (full-size pictures, several MB each: delete them after)
#   sh ip.sh URL [keep]      a different address, e.g. http://USER:PASSWORD@127.0.0.1:4444/video/snapshot
cd "$(dirname "$0")" || exit 1
command -v termux-wake-lock >/dev/null && termux-wake-lock        # keep the phone awake while this runs
URL="http://127.0.0.1:4444/video/snapshot"
case "$1" in
    ""|keep) ;;
    *) URL="$1"; shift ;;
esac
if [ "$1" = "keep" ]; then
    exec python server.py --camera "$URL" --keep "$HOME/spotter-stills"
fi
exec python server.py --camera "$URL"
