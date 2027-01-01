#!/usr/bin/env bash
# Usage: package_mac.sh <built folder> <output folder>
# Turns the built Blender.app into aratasi.app and puts it in a disk image.
set -euo pipefail

install=$(cd "$1" && pwd)
mkdir -p "$2"
out=$(cd "$2" && pwd)
here=$(cd "$(dirname "$0")" && pwd)
repo=$(cd "$here/../../.." && pwd)
version=$(sed -n 's/.*ARATASI_VERSION_STRING "\([^"]*\)".*/\1/p' "$repo/source/blender/blenkernel/BKE_aratasi_version.h")
commit=$(git -C "$repo" rev-parse HEAD)
if [ "${GITHUB_REF_TYPE:-}" = tag ] && [ "$GITHUB_REF_NAME" != "v$version" ]; then
    echo "The tag says $GITHUB_REF_NAME, but this is version $version"
    exit 1
fi
stage=$(mktemp -d)
app="$stage/dmg/aratasi.app"
mkdir -p "$stage/dmg"

ditto "$install/Blender.app" "$app"
echo "programs in the bundle:"
ls "$app/Contents/MacOS"
mv "$app/Contents/MacOS/Blender" "$app/Contents/MacOS/aratasi"
# Finder previews of .blend files are left to Blender.
rm -rf "$app/Contents/PlugIns"
resources="$app/Contents/Resources"
cp "$repo/aratasi/branding/png/aratasi.icns" "$resources/aratasi.icns"
rm -f "$resources/Assets.car" "$resources/blender_icon_legacy.icns" "$resources/Blender_Legacy_Document_Icon.icns"
python3 "$here/mac_info.py" "$app/Contents/Info.plist" "$version"
printf 'aratasi %s\nSource code of this build:\nhttps://github.com/%s/tree/%s\n' \
    "$version" "${GITHUB_REPOSITORY:-Esodi/aratasi}" "$commit" > "$resources/SOURCE.txt"

# Surfaces and skies that come along. They are not in the source code. Before signing, which covers every file.
python3 "$here/../library_pack.py" fetch "$resources/5.2/scripts/startup/ui_aratasi/assets/library/files"

# Not signed with an Apple Developer ID. The free "ad-hoc" signature is what Apple silicon needs to run it at all.
codesign --force --deep --sign - "$app"
codesign --verify --deep --strict "$app"

ln -s /Applications "$stage/dmg/Applications"
cp "$here/mac_first_open.txt" "$stage/dmg/Read me first.txt"
hdiutil create -volname aratasi -srcfolder "$stage/dmg" -ov -format ULFO "$out/aratasi-$version-macos-arm64.dmg"
ls -l "$out"
