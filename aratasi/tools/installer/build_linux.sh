#!/usr/bin/env bash
# Build aratasi inside Rocky Linux 8, the system Blender's libraries are made for, so that the result also runs on
# older distributions. /work holds src, optix and ccache; the program is put in /work/install.
set -euo pipefail

dnf -y -q install dnf-plugins-core epel-release
dnf config-manager --set-enabled powertools
dnf -y -q install gcc-toolset-14-gcc gcc-toolset-14-gcc-c++ make glibc-devel git git-lfs cmake ninja-build ccache patch \
    which python3.11 libX11-devel libXxf86vm-devel libXcursor-devel libXi-devel libXrandr-devel libXinerama-devel \
    libXext-devel libXfixes-devel libXrender-devel libSM-devel libICE-devel libxkbcommon-devel wayland-devel \
    wayland-protocols-devel dbus-devel mesa-libGL-devel mesa-libGLU-devel mesa-libEGL-devel libXt-devel \
    pulseaudio-libs-devel pipewire-devel jack-audio-connection-kit-devel

set +u
# shellcheck disable=SC1091
source /opt/rh/gcc-toolset-14/enable
set -u
# The source belongs to the user outside the container.
git config --global --add safe.directory '*'
export CCACHE_DIR=/work/ccache CCACHE_MAXSIZE=3G

cmake -S /work/src -B /work/build -G Ninja -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX=/work/install \
    -DWITH_COMPILER_CCACHE=ON -DWITH_GHOST_WAYLAND_APP_ID=aratasi -DOPTIX_ROOT_DIR=/work/optix \
    -DWITH_JACK_DYNLOAD=ON -DWITH_PULSEAUDIO_DYNLOAD=ON -DWITH_PIPEWIRE_DYNLOAD=ON
# Stop now, not hours later, if the headers were not picked up.
grep -E '^OPTIX_INCLUDE_DIR:PATH=.*optix' /work/build/CMakeCache.txt
cmake --build /work/build --target install
ccache --show-stats
