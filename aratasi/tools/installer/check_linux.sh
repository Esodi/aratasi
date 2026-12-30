#!/usr/bin/env bash
# Usage: check_linux.sh <deb|tar> <folder with the packages> <folder for pictures>
# Run in an empty container as root: installs aratasi the way a person would, runs it with and without a window, and takes it away again.
set -euo pipefail

kind=$1
out=$2
shots=$3
here=$(cd "$(dirname "$0")" && pwd)
# shellcheck disable=SC1091
system=$(. /etc/os-release && echo "$ID-$VERSION_ID")
export LIBGL_ALWAYS_SOFTWARE=1

run() {  # As somebody who never had aratasi. "run_with_window" the same, on a screen that nobody sees.
    HOME=$(mktemp -d) "$@"
}

try() {
    # Every library the program cannot find, all at once.
    missing=$(ldd "$(readlink -f "$(command -v "$1")")" | grep "not found" || true)
    if [ -n "$missing" ]; then echo "$missing"; exit 1; fi
    run "$1" --background --factory-startup --python-exit-code 1 --python "$here/smoke.py"
    mkdir -p "$shots"
    run timeout 300 xvfb-run -a -s "-screen 0 1600x1000x24" "$1" --window-geometry 0 0 1600 1000 --factory-startup \
        --python-exit-code 1 --python "$here/window.py" -- "$shots/$system" 2>&1 | tee /tmp/window.log
    grep -q "^window drawn" /tmp/window.log
}

if [ "$kind" = deb ]; then
    export DEBIAN_FRONTEND=noninteractive
    apt-get update -qq
    apt-get install -y -qq "$out"/*.deb > /dev/null
    # Only for looking at it. A desktop has a screen and a graphics driver of its own.
    apt-get install -y -qq xvfb xauth x11-utils x11-apps xdotool libgl1-mesa-dri desktop-file-utils > /dev/null
    desktop-file-validate /usr/share/applications/aratasi.desktop
    cat /opt/aratasi/SOURCE.txt
    try aratasi
    apt-get remove -y -qq aratasi > /dev/null
    if [ -e /opt/aratasi ] || [ -e /usr/bin/aratasi ] || [ -e /usr/share/applications/aratasi.desktop ]; then
        echo "something is left after removing it"
        find /opt/aratasi | tail -20
        exit 1
    fi
else
    dnf -y -q install tar xz findutils which desktop-file-utils xorg-x11-server-Xvfb xwininfo xwd xdotool mesa-dri-drivers mesa-libGL mesa-libEGL \
        libX11 libXi libXxf86vm libXfixes libXrender libXext libxkbcommon libSM libICE > /dev/null
    place="/home/somebody/My Programs"  # With a space, as folders have.
    mkdir -p "$place"
    tar -C "$place" -xf "$out"/*.tar.xz
    folder=$(echo "$place"/aratasi-*)
    cat "$folder/SOURCE.txt"
    HOME=/home/somebody "$folder/install.sh"
    entry=/home/somebody/.local/share/applications/aratasi.desktop
    desktop-file-validate "$entry"
    grep "^Exec=" "$entry"
    grep -qF "Exec=\"$folder/aratasi\" %f" "$entry"
    try "$folder/aratasi"
    HOME=/home/somebody "$folder/install.sh" --remove
    if [ -e "$entry" ]; then echo "the menu entry is still there"; exit 1; fi
fi
echo "$system: installed, ran, opened its window and was taken away again"
