# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

# Turns pages of a PDF into pictures with what Windows brings along. The order is a JSON file: path, pages (from 1), long (dots on the longer side), out (a folder).
# The answer is a JSON file: count, sizes of the pages in points, files.
param([string]$Order, [string]$Answer)
$ErrorActionPreference = 'Stop'
try {
    $wanted = Get-Content -Raw -Encoding UTF8 $Order | ConvertFrom-Json
    Add-Type -AssemblyName System.Runtime.WindowsRuntime
    [Windows.Data.Pdf.PdfDocument, Windows.Data.Pdf, ContentType = WindowsRuntime] | Out-Null
    [Windows.Storage.StorageFile, Windows.Storage, ContentType = WindowsRuntime] | Out-Null
    [Windows.Storage.Streams.InMemoryRandomAccessStream, Windows.Storage.Streams, ContentType = WindowsRuntime] | Out-Null
    $tasks = [System.WindowsRuntimeSystemExtensions].GetMethods()
    $withResult = $tasks | Where-Object { $_.Name -eq 'AsTask' -and $_.IsGenericMethod -and $_.GetGenericArguments().Count -eq 1 -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' } | Select-Object -First 1
    $without = $tasks | Where-Object { $_.Name -eq 'AsTask' -and -not $_.IsGenericMethod -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncAction' } | Select-Object -First 1
    function Wait-Result($operation, [Type]$kind) { $task = $withResult.MakeGenericMethod($kind).Invoke($null, @($operation)); $task.Wait(); $task.Result }
    function Wait-Done($action) { $without.Invoke($null, @($action)).Wait() }

    $file = Wait-Result ([Windows.Storage.StorageFile]::GetFileFromPathAsync($wanted.path)) ([Windows.Storage.StorageFile])
    $document = Wait-Result ([Windows.Data.Pdf.PdfDocument]::LoadFromFileAsync($file)) ([Windows.Data.Pdf.PdfDocument])
    $files = @(); $sizes = @()
    foreach ($number in $wanted.pages) {
        if ($number -lt 1 -or $number -gt $document.PageCount) { continue }
        $page = $document.GetPage([uint32]($number - 1))
        $sizes += , @([double]$page.Size.Width, [double]$page.Size.Height)
        $options = New-Object Windows.Data.Pdf.PdfPageRenderOptions
        if ($page.Size.Height -gt $page.Size.Width) { $options.DestinationHeight = [uint32]$wanted.long } else { $options.DestinationWidth = [uint32]$wanted.long }
        $stream = New-Object Windows.Storage.Streams.InMemoryRandomAccessStream
        Wait-Done ($page.RenderToStreamAsync($stream, $options))
        $reader = [System.IO.WindowsRuntimeStreamExtensions]::AsStreamForRead($stream.GetInputStreamAt(0))
        $target = Join-Path $wanted.out ("page_{0}.png" -f $number)
        $writer = [System.IO.File]::Create($target)
        $reader.CopyTo($writer); $writer.Close(); $reader.Close(); $stream.Dispose(); $page.Dispose()
        $files += $target
    }
    @{ count = [int]$document.PageCount; files = @($files); sizes = @($sizes) } | ConvertTo-Json -Depth 4 | Out-File -Encoding utf8 $Answer
} catch {
    @{ error = "$($_.Exception.GetBaseException().Message)" } | ConvertTo-Json | Out-File -Encoding utf8 $Answer
}
