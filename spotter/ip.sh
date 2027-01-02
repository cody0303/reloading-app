#!/bin/sh
# Opens the Android IP Camera app, waits for its snapshot address, then starts the spotter. The spotter locks the focus itself.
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
# Open the camera app if we can. Its server may still need starting inside the app, so wait for it to answer.
am start -a android.intent.action.MAIN -c android.intent.category.LAUNCHER -p com.github.digitallyrefined.androidipcamera >/dev/null 2>&1
echo "Waiting for the camera app ($URL). If it doesn't start by itself, open it and start its server."
n=0
until python -c "import sys,ssl,urllib.request as u; u.urlopen(sys.argv[1],timeout=3,context=ssl._create_unverified_context())" "$URL" >/dev/null 2>&1; do
    n=$((n+1)); [ "$n" -ge 40 ] && { echo "No answer after 2 minutes. Starting anyway; it keeps trying."; break; }
    sleep 3
done
if [ "$1" = "keep" ]; then
    exec python server.py --camera "$URL" --keep "$HOME/spotter-stills"
fi
exec python server.py --camera "$URL"
