#!/bin/sh
# Gets the latest spotter from GitHub. Needs internet, so do it at home, then run it with: sh go.sh
cd "$(dirname "$0")" || exit 1
git pull --ff-only && echo "Up to date. Start it with: sh $(pwd)/go.sh"
