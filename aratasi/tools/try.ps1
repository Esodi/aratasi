# Open aratasi on a Blender 5.2 program, using the scripts in this repository.
#
#   .\try.ps1 -Exe C:\path\to\blender-5.2\blender.exe
#
# Settings, themes and saved copies go in their own folder, so your own Blender is not touched.
# The window title, icon and splash picture still say Blender unless the program is an aratasi build.
param(
    [Parameter(Mandatory = $true)][string]$Exe,
    [string]$UserDir = (Join-Path $env:LOCALAPPDATA "aratasi-preview"),
    [Parameter(ValueFromRemainingArguments = $true)]$Rest
)

$repo = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$scripts = Join-Path $UserDir "scripts_from_source"
if (Test-Path -LiteralPath $scripts) {
    Remove-Item -LiteralPath $scripts -Recurse -Force
}
New-Item -ItemType Directory -Force (Join-Path $scripts "startup") | Out-Null
foreach ($name in "ui_aratasi", "aratasi_words") {
    Copy-Item -Recurse (Join-Path $repo "scripts\startup\$name") (Join-Path $scripts "startup")
}
# About and reports name the commit these scripts are of; a + means there are changes nobody has committed.
$commit = git -C $repo rev-parse --short=8 HEAD
if ($commit -match '^[0-9a-f]{8}$') {
    if (git -C $repo status --porcelain -- scripts/startup/ui_aratasi scripts/startup/aratasi_words) { $commit += "+" }
    [IO.File]::WriteAllText((Join-Path $scripts "startup\ui_aratasi\build_code.txt"), $commit)
}

$arguments = @($Rest | Where-Object { $_ })
$before = $env:BLENDER_USER_RESOURCES, $env:BLENDER_SYSTEM_SCRIPTS
try {
    $env:BLENDER_USER_RESOURCES = $UserDir
    # A build that already contains aratasi must not load the folder twice.
    $builtIn = Get-ChildItem -Path (Join-Path (Split-Path -Parent $Exe) "*\scripts\startup\ui_aratasi") -ErrorAction SilentlyContinue
    $env:BLENDER_SYSTEM_SCRIPTS = if ($builtIn) { $null } else { $scripts }
    & $Exe @arguments
}
finally {
    # Left set, they would also apply to a Blender started later from the same window.
    $env:BLENDER_USER_RESOURCES, $env:BLENDER_SYSTEM_SCRIPTS = $before
}
