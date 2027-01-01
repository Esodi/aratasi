#!/usr/bin/env bash
# Usage: package_linux.sh <built folder> <output folder>
# Makes a .deb (Debian, Ubuntu, Mint) and a .tar.xz (any distribution) of a built aratasi.
set -euo pipefail

install=$(realpath "$1")
mkdir -p "$2"
out=$(realpath "$2")
here=$(cd "$(dirname "$0")" && pwd)
repo=$(cd "$here/../../.." && pwd)
version=$(sed -n 's/.*ARATASI_VERSION_STRING "\([^"]*\)".*/\1/p' "$repo/source/blender/blenkernel/BKE_aratasi_version.h")
commit=$(git -C "$repo" rev-parse HEAD)
if [ "${GITHUB_REF_TYPE:-}" = tag ] && [ "$GITHUB_REF_NAME" != "v$version" ]; then
    echo "The tag says $GITHUB_REF_NAME, but this is version $version"
    exit 1
fi
name="aratasi-$version-linux-x64"
stage=$(mktemp -d)
app="$stage/$name"

cp -a "$install" "$app"
echo "built:"
ls "$app"
mv "$app/blender" "$app/aratasi"
# Blender's menu entry and helper scripts give way to aratasi's.
rm -f "$app"/blender.desktop "$app"/blender.svg "$app"/blender-symbolic.svg "$app"/blender-launcher \
    "$app"/blender-softwaregl "$app"/blender-thumbnailer "$app"/blender-system-info.sh
cp "$repo/release/freedesktop/icons/scalable/apps/blender.svg" "$app/aratasi.svg"
cp "$here/aratasi.desktop" "$app/aratasi.desktop"
printf 'aratasi %s\nSource code of this build:\nhttps://github.com/%s/tree/%s\n' \
    "$version" "${GITHUB_REPOSITORY:-Esodi/aratasi}" "$commit" > "$app/SOURCE.txt"
# Surfaces and skies that come along. They are not in the source code.
python3 "$here/../library_pack.py" fetch "$app/5.2/scripts/startup/ui_aratasi/assets/library/files"
cp "$here/linux_install.sh" "$app/install.sh"
chmod +x "$app/install.sh"

XZ_OPT=-T0 tar -C "$stage" --owner=0 --group=0 -cJf "$out/$name.tar.xz" "$name"

root="$stage/deb"
mkdir -p "$root/DEBIAN" "$root/opt" "$root/usr/bin" "$root/usr/share/applications" \
    "$root/usr/share/icons/hicolor/scalable/apps"
cp -a "$app" "$root/opt/aratasi"
rm "$root/opt/aratasi/install.sh" "$root/opt/aratasi/aratasi.desktop" "$root/opt/aratasi/aratasi.svg"
ln -s /opt/aratasi/aratasi "$root/usr/bin/aratasi"
cp "$here/aratasi.desktop" "$root/usr/share/applications/aratasi.desktop"
cp "$app/aratasi.svg" "$root/usr/share/icons/hicolor/scalable/apps/aratasi.svg"
cat > "$root/DEBIAN/control" <<EOF
Package: aratasi
Version: $version
Section: graphics
Priority: optional
Architecture: amd64
Installed-Size: $(du -sk "$root/opt" | cut -f1)
Depends: libc6 (>= 2.28), libx11-6, libxi6, libxxf86vm1, libxfixes3, libxrender1, libxext6, libxkbcommon0, libsm6, libice6, libgl1, libegl1
Recommends: libdecor-0-0, libwayland-client0, libvulkan1
Maintainer: Xplosion Studio <88398075+Esodi@users.noreply.github.com>
Homepage: https://github.com/Esodi/aratasi
Description: free 3D creation suite with a built-in AI assistant
 Model, sculpt, paint, animate and render. Based on Blender.
EOF
install -m 755 "$here/linux_prerm.sh" "$root/DEBIAN/prerm"
dpkg-deb --root-owner-group -Zxz --build "$root" "$out/$name.deb"
ls -l "$out"
