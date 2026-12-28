# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

# Speech with the voices of Windows, on this computer: nothing is sent anywhere. Run by speech.py.
# $Order is a JSON file. Without text in it, the voices are listed; else its text is spoken into the file "out".
param([string]$Order, [string]$Answer)
$ErrorActionPreference = 'Stop'
$utf8 = New-Object Text.UTF8Encoding $false
try {
    Add-Type -AssemblyName System.Runtime.WindowsRuntime
    [void][Windows.Media.SpeechSynthesis.SpeechSynthesizer, Windows.Media, ContentType = WindowsRuntime]
    $all = [Windows.Media.SpeechSynthesis.SpeechSynthesizer]::AllVoices
    $want = [IO.File]::ReadAllText($Order, $utf8) | ConvertFrom-Json
    if (-not $want.text) {
        $voices = @($all | ForEach-Object { @{ name = $_.DisplayName; language = $_.Language; gender = "$($_.Gender)" } })
        [IO.File]::WriteAllText($Answer, (@{ voices = $voices } | ConvertTo-Json -Depth 4 -Compress), $utf8)
        exit 0
    }
    $wait = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
        $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
    $speaker = New-Object Windows.Media.SpeechSynthesis.SpeechSynthesizer
    $speaker.Voice = $all | Where-Object { $_.DisplayName -eq $want.voice } | Select-Object -First 1
    $speaker.Options.IncludeWordBoundaryMetadata = $true
    $speaker.Options.SpeakingRate = [double]$want.rate
    $job = $wait.MakeGenericMethod([Windows.Media.SpeechSynthesis.SpeechSynthesisStream]).Invoke($null, @($speaker.SynthesizeTextToStreamAsync([string]$want.text)))
    [void]$job.Wait(-1)
    $stream = $job.Result
    $words = New-Object System.Collections.ArrayList
    foreach ($track in $stream.TimedMetadataTracks) {
        foreach ($cue in $track.Cues) { [void]$words.Add(@($cue.StartTime.TotalSeconds, $cue.StartPositionInInput, $cue.EndPositionInInput)) }
    }
    $from = [System.IO.WindowsRuntimeStreamExtensions]::AsStreamForRead($stream)
    $file = [IO.File]::Create([string]$want.out)
    $from.CopyTo($file)
    $file.Close()
    [IO.File]::WriteAllText($Answer, (@{ words = @($words) } | ConvertTo-Json -Depth 4 -Compress), $utf8)
}
catch {
    [IO.File]::WriteAllText($Answer, (@{ error = "$($_.Exception.Message)" } | ConvertTo-Json -Compress), $utf8)
    exit 1
}
