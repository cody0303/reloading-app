#!/bin/sh
# Gets the latest spotter from GitHub (needs internet, so do it at home) and refreshes the home screen buttons.
# All of it sits in braces so the shell has read the whole script before git replaces it.
{
    cd "$(dirname "$0")" || exit 1
    git pull --ff-only || exit 1
    sh shortcuts.sh
    echo "Up to date. Start it from the home screen, or with: sh $(pwd)/ip.sh"
    exit 0
}
