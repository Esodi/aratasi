# Run an aratasi test with a Blender or aratasi build, without touching your own settings.
#
#   .\run.ps1 -Exe C:\path\to\blender.exe -Test test_actions.py            (no window)
#   .\run.ps1 -Exe C:\path\to\blender.exe -Test test_screens.py -Window    (opens a window)
#
# The scripts are taken from this repository, so a build does not need to contain them.
param(
    [Parameter(Mandatory = $true)][string]$Exe,
    [Parameter(Mandatory = $true)][string]$Test,
    [switch]$Window,
    [int]$Width = 1600,
    [int]$Height = 940,
    [string]$UserDir = (Join-Path $env:TEMP "aratasi_test_user"),
    [string]$Out = (Join-Path $env:TEMP "aratasi_test_out")
)

$repo = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
if (Test-Path -LiteralPath $UserDir) {
    Remove-Item -LiteralPath $UserDir -Recurse -Force
}
New-Item -ItemType Directory -Force $UserDir, $Out | Out-Null

$env:BLENDER_USER_RESOURCES = $UserDir
# The program leaves quit.blend, for Recover Last Session, in the temporary folder: not in yours.
$env:TEMP = $env:TMP = Join-Path $UserDir "temp"
New-Item -ItemType Directory -Force $env:TEMP | Out-Null
# A copy of aratasi's own folder only: the repository's other scripts would take the place of the
# build's, and some of their data files are not downloaded (Git LFS).
$scripts = Join-Path $UserDir "aratasi_scripts"
New-Item -ItemType Directory -Force (Join-Path $scripts "startup") | Out-Null
foreach ($name in "ui_aratasi", "aratasi_words") {
    Copy-Item -Recurse (Join-Path $repo "scripts\startup\$name") (Join-Path $scripts "startup")
}
$env:BLENDER_SYSTEM_SCRIPTS = $scripts
# A build that already contains aratasi must not load the folder twice.
$builtin = Get-ChildItem -Path (Join-Path (Split-Path -Parent $Exe) "*\scripts\startup\ui_aratasi") -ErrorAction SilentlyContinue
if ($builtin) { Remove-Item Env:BLENDER_SYSTEM_SCRIPTS }

# The outer @() matters: without it a single item becomes a string, and splatting a string passes its letters.
$mode = @(if ($Window) { "--window-geometry", "0", "0", "$Width", "$Height", "--enable-event-simulate" } else { "--background" })
$output = & $Exe @mode --factory-startup --python-exit-code 1 --python (Join-Path $PSScriptRoot $Test) -- $Out 2>&1 |
    Out-String -Width 4000
$code = $LASTEXITCODE
$output
# An error while drawing is only printed, it does not stop the program.
if ($output -match "Traceback \(most recent call last\)") {
    "FAIL a Python traceback was printed"
    $code = 1
}
"exit code: $code"
exit $code
