$ErrorActionPreference = 'Stop'

$root = $PSScriptRoot
$installerPath = Join-Path $root 'Apply-MotionForge-CodeAnimation-v4.ps1'
if (-not (Test-Path -LiteralPath $installerPath -PathType Leaf)) {
    throw 'Apply-MotionForge-CodeAnimation-v4.ps1 tidak ditemukan. Extract ZIP Fix 3 ke folder utama MotionForge.'
}

$utf8NoBom = New-Object System.Text.UTF8Encoding($false)
$installerText = [System.IO.File]::ReadAllText($installerPath)
$backupPath = $installerPath + '.before-fix3.bak'
if (-not (Test-Path -LiteralPath $backupPath)) {
    [System.IO.File]::WriteAllText($backupPath, $installerText, $utf8NoBom)
}

# Perbaiki escape underscore yang tidak valid bagi .NET Regex.
$installerText = $installerText.Replace('\_', '_')

$marker = '# MOTIONFORGE_V4_FIX3_RENDERER_NEWLINE_REPAIR'
if (-not $installerText.Contains($marker)) {
    # Sisipkan normalisasi renderer tepat sebelum pemeriksaan ast.parse.
    $astMatches = [System.Text.RegularExpressions.Regex]::Matches(
        $installerText,
        '(?m)^[^\r\n]*ast\.parse[^\r\n]*$'
    )
    if ($astMatches.Count -ne 1) {
        throw "Tidak dapat menemukan satu baris pemeriksaan ast.parse di installer (ditemukan: $($astMatches.Count)). Installer tidak dijalankan dan file project tidak diubah."
    }

    $repairBlock = @'
# MOTIONFORGE_V4_FIX3_RENDERER_NEWLINE_REPAIR
$rendererFixPath = Join-Path $PSScriptRoot 'server\renderer.py'
if (Test-Path -LiteralPath $rendererFixPath -PathType Leaf) {
    $rendererFixText = [System.IO.File]::ReadAllText($rendererFixPath)
    $rendererJoinPattern = 'context\.route\("\*\*/\*",\s*block_network\)[ \t]+page = context\.new_page\(\)'
    $rendererJoinReplacement = 'context.route("**/*", block_network)' + [Environment]::NewLine + '            page = context.new_page()'
    $rendererFixText = [System.Text.RegularExpressions.Regex]::Replace($rendererFixText, $rendererJoinPattern, $rendererJoinReplacement)
    [System.IO.File]::WriteAllText($rendererFixPath, $rendererFixText, (New-Object System.Text.UTF8Encoding($false)))
}
'@

    $insertAt = $astMatches[0].Index
    $installerText = $installerText.Insert($insertAt, $repairBlock + [Environment]::NewLine)
}

[System.IO.File]::WriteAllText($installerPath, $installerText, $utf8NoBom)
Write-Host 'Perbaikan installer Fix 3 diterapkan.' -ForegroundColor Green
Write-Host 'Backup installer: Apply-MotionForge-CodeAnimation-v4.ps1.before-fix3.bak'
Write-Host 'Menjalankan installer utama...'

$windowsPowerShell = Join-Path $PSHOME 'powershell.exe'
if (-not (Test-Path -LiteralPath $windowsPowerShell -PathType Leaf)) {
    throw 'Windows PowerShell tidak ditemukan di folder PSHOME. Jalankan file ini menggunakan perintah powershell.exe.'
}

& $windowsPowerShell -NoProfile -ExecutionPolicy Bypass -File $installerPath
$installerExitCode = $LASTEXITCODE
if ($null -eq $installerExitCode) { $installerExitCode = 0 }
exit $installerExitCode
