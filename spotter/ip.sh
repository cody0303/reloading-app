#!/bin/sh
# Waits for the Android IP Camera app's snapshot address (open the app and start its server), then starts the spotter.
# The spotter locks the focus itself. To get the latest version first, run: sh update.sh
#   sh ip.sh                     stills, one at a time
#   sh ip.sh stream              the camera's video instead: the newest frame, less waiting
#   sh ip.sh quick               a shot shows one look sooner, with a few more false hits
#   sh ip.sh keep                also save every still in ~/spotter-stills (several MB each: delete them after)
#   sh ip.sh URL                 another snapshot address, e.g. http://USER:PASSWORD@127.0.0.1:4444/video/snapshot
# The words combine: sh ip.sh stream quick
cd "$(dirname "$0")" || exit 1
command -v termux-wake-lock >/dev/null && termux-wake-lock        # keep the phone awake while this runs
URL="http://127.0.0.1:4444/video/snapshot"
stream=""; quick=""; keep=""
for a in "$@"; do
    case "$a" in
        stream) stream=1 ;;
        quick) quick=1 ;;
        keep) keep=1 ;;
        *) URL="$a" ;;
    esac
done
echo "Open the camera app and start its server. Waiting for $URL ..."
n=0
until python -c "import sys,ssl,urllib.request as u; u.urlopen(sys.argv[1],timeout=3,context=ssl._create_unverified_context())" "$URL" >/dev/null 2>&1; do
    n=$((n+1)); [ "$n" -ge 40 ] && { echo "No answer after 2 minutes. Starting anyway; it keeps trying."; break; }
    sleep 3
done
if [ -n "$stream" ]; then set -- --stream "${URL%/video/snapshot}/video/mjpeg"; else set -- --camera "$URL"; fi
[ -n "$quick" ] && set -- "$@" --confirm 1
[ -n "$keep" ] && set -- "$@" --keep "$HOME/spotter-stills"
exec python server.py "$@"
