#!/bin/sh
# Waits for the Android IP Camera app's snapshot address (open the app and start its server), then starts the spotter.
# The spotter locks the focus itself.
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
# Android doesn't let Termux open other apps here, so the camera app has to be started by hand; wait for its server.
echo "Open the camera app and start its server. Waiting for $URL ..."
n=0
until python -c "import sys,ssl,urllib.request as u; u.urlopen(sys.argv[1],timeout=3,context=ssl._create_unverified_context())" "$URL" >/dev/null 2>&1; do
    n=$((n+1)); [ "$n" -ge 40 ] && { echo "No answer after 2 minutes. Starting anyway; it keeps trying."; break; }
    sleep 3
done
if [ "$1" = "keep" ]; then
    exec python server.py --camera "$URL" --keep "$HOME/spotter-stills"
fi
exec python server.py --camera "$URL"
