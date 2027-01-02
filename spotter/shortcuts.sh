#!/bin/sh
# Puts one-tap buttons for the spotter on the phone's home screen. Run by update.sh, or alone: sh shortcuts.sh
# Install the Termux:Widget app from F-Droid once, and add its widget to the home screen.
here="$(cd "$(dirname "$0")" && pwd)"
mkdir -p "$HOME/.shortcuts"
rm -f "$HOME"/.shortcuts/Spotter*
for pair in "Spotter:ip.sh" "Spotter-Quick:ip.sh quick" "Spotter-Stream:ip.sh stream" "Spotter-Stream-Quick:ip.sh stream quick" "Spotter-Update:update.sh"; do
    name="${pair%%:*}"; cmd="${pair#*:}"
    case "$cmd" in
        *" "*) printf '#!/bin/sh\nexec sh "%s/%s" %s\n' "$here" "${cmd%% *}" "${cmd#* }" > "$HOME/.shortcuts/$name" ;;
        *) printf '#!/bin/sh\nexec sh "%s/%s"\n' "$here" "$cmd" > "$HOME/.shortcuts/$name" ;;
    esac
    chmod +x "$HOME/.shortcuts/$name"
done
echo "Home screen buttons: $(ls "$HOME/.shortcuts" | grep '^Spotter' | tr '\n' ' ')"
