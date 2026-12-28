#!/bin/sh
# Adds aratasi to your applications menu, from wherever this folder is. "./install.sh --remove" takes it out again.
set -e
here=$(cd "$(dirname "$0")" && pwd)
data="${XDG_DATA_HOME:-$HOME/.local/share}"
entry="$data/applications/aratasi.desktop"
icon="$data/icons/hicolor/scalable/apps/aratasi.svg"

if [ "$1" = "--remove" ]; then
    rm -f "$entry" "$icon"
    echo "aratasi is out of your applications menu."
    exit 0
fi

mkdir -p "$data/applications" "$data/icons/hicolor/scalable/apps"
cp "$here/aratasi.svg" "$icon"
sed "s|^Exec=aratasi|Exec=\"$here/aratasi\"|" "$here/aratasi.desktop" > "$entry"
echo "aratasi is in your applications menu. Keep this folder where it is."
