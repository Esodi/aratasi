# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""Usage: mac_info.py <Info.plist> <version>. Names the app aratasi instead of Blender."""

import plistlib
import sys

path, version = sys.argv[1:]
with open(path, "rb") as handle:
    info = plistlib.load(handle)

info.update(
    CFBundleExecutable="aratasi",
    CFBundleName="aratasi",
    CFBundleDisplayName="aratasi",
    CFBundleIdentifier="io.github.esodi.aratasi",
    CFBundleIconFile="aratasi.icns",
    CFBundleGetInfoString="aratasi " + version,
    CFBundleShortVersionString=version,
    CFBundleVersion=version,
)
# The newer icon lives in Assets.car, which is Blender's and is left out.
info.pop("CFBundleIconName", None)

for document in info.get("CFBundleDocumentTypes", []):
    document["CFBundleTypeName"] = ".blend File"
    document["CFBundleTypeIconFile"] = "aratasi.icns"
    document.pop("CFBundleTypeIconSystemGenerated", None)
    # aratasi can open .blend files without taking them from Blender.
    document.pop("LSIsAppleDefaultForType", None)
    document["LSHandlerRank"] = "Alternate"

# The .blend type is Blender's: aratasi only says it knows it.
types = info.pop("UTExportedTypeDeclarations", [])
for declared in types:
    declared["UTTypeDescription"] = ".blend File"
    declared.pop("UTTypeIcons", None)
info["UTImportedTypeDeclarations"] = types

for key, value in list(info.items()):
    if key.endswith("UsageDescription"):
        info[key] = value.replace("A Blender extension", "An add-on")
info["NSMicrophoneUsageDescription"] = "To record your voice for your film when you ask for it. Add-ons may use it too."

with open(path, "wb") as handle:
    plistlib.dump(info, handle)
