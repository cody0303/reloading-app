#!/bin/sh
# Puts one-tap buttons for the spotter on the phone's home screen. Run once: sh shortcuts.sh
# Then install the Termux:Widget app from F-Droid and add its widget to the home screen.
here="$(cd "$(dirname "$0")" && pwd)"
mkdir -p "$HOME/.shortcuts"
for pair in "Spotter:go.sh" "Spotter-IPCamera:ip.sh" "Spotter-Update:update.sh"; do
    name="${pair%%:*}"; script="${pair##*:}"
    printf '#!/bin/sh\nexec sh "%s/%s"\n' "$here" "$script" > "$HOME/.shortcuts/$name"
    chmod +x "$HOME/.shortcuts/$name"
done
echo "Made Spotter, Spotter-IPCamera and Spotter-Update in ~/.shortcuts."
echo "Next: install Termux:Widget from F-Droid, then add its widget to your home screen."
