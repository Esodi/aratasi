#!/usr/bin/env bash
# Makes the disk image of aratasi on a Mac with Apple silicon. In an empty folder with plenty of room:
#
#   git clone --depth 1 https://github.com/Esodi/aratasi.git src
#   bash src/aratasi/tools/installer/build_mac.sh
#
# The result is in "out" beside src. After a stop, the same command goes on from there. GitHub runs the same steps one by one:
# build_mac.sh <tools|libraries|build|package|check>...
set -euo pipefail

here=$(cd "$(dirname "$0")" && pwd)
src=$(cd "$here/../../.." && pwd)
work=$(dirname "$src")
export GIT_LFS_SKIP_SMUDGE=1

tools() {
    if [ "$(uname -sm)" != "Darwin arm64" ]; then echo "This needs a Mac with Apple silicon (M1 or newer)."; exit 1; fi
    if ! xcode-select -p > /dev/null 2>&1; then echo "Apple's developer tools are missing. Run: xcode-select --install"; exit 1; fi
    missing=""
    for tool in cmake ninja git-lfs ccache; do command -v "$tool" > /dev/null || missing="$missing $tool"; done
    if [ -n "$missing" ]; then echo "Missing:$missing. With Homebrew (https://brew.sh): brew install$missing"; exit 1; fi
    xcodebuild -version 2> /dev/null || clang --version | head -1
    df -h "$work"
}

libraries() {
    cd "$src"
    git lfs install --local > /dev/null
    python3 build_files/utils/make_update.py --no-blender
    # The GitHub fork holds no LFS objects; make_update added this fallback.
    git lfs pull lfs-fallback
    df -h "$work"
}

build() {
    export CCACHE_DIR="$work/ccache" CCACHE_MAXSIZE=3G
    cmake -S "$src" -B "$work/build" -G Ninja -DCMAKE_BUILD_TYPE=Release "-DCMAKE_INSTALL_PREFIX=$work/install" -DWITH_COMPILER_CCACHE=ON
    cmake --build "$work/build" --target install
    ccache --show-stats
}

package() {
    bash "$here/package_mac.sh" "$work/install" "$work/out"
}

check() {  # Open the disk image and run what is in it, without a window and with one.
    mount=$(mktemp -d)
    copy=$(mktemp -d)
    hdiutil attach "$work"/out/*.dmg -mountpoint "$mount" -nobrowse -quiet
    cp -R "$mount/aratasi.app" "$copy/"
    hdiutil detach "$mount" -quiet
    "$copy/aratasi.app/Contents/MacOS/aratasi" --background --factory-startup --python-exit-code 1 --python "$here/smoke.py"
    mkdir -p "$work/shots"
    "$copy/aratasi.app/Contents/MacOS/aratasi" --window-geometry 0 0 1600 1000 --factory-startup --python-exit-code 1 \
        --python "$here/window.py" -- "$work/shots/mac" > "$copy/window.log" 2>&1 &
    program=$!
    for _ in $(seq 60); do  # A Mac has no "timeout".
        kill -0 $program 2> /dev/null || break
        sleep 2
    done
    kill $program 2> /dev/null && echo "it did not end by itself"
    cat "$copy/window.log"
    grep -q "^window drawn" "$copy/window.log"
    rm -rf "$copy"
}

[ $# -gt 0 ] || set -- tools libraries build package check
for step in "$@"; do
    echo "== $step"
    ( "$step" )
done
if [ -d "$work/out" ]; then ls -l "$work/out"; fi
