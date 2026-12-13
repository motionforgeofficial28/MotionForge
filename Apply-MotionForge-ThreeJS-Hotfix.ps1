$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest

$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$AppPath = Join-Path $ProjectRoot 'web\app.js'
if (-not (Test-Path -LiteralPath $AppPath -PathType Leaf)) {
    throw 'web/app.js tidak ditemukan. Extract ZIP di folder utama MotionForge.'
}

$BackupDir = Join-Path $ProjectRoot ('backup-before-threejs-hotfix-' + (Get-Date -Format 'yyyyMMdd-HHmmss'))
New-Item -ItemType Directory -Path $BackupDir -Force | Out-Null
Copy-Item -LiteralPath $AppPath -Destination (Join-Path $BackupDir 'app.js') -Force

try {
    $app = [System.IO.File]::ReadAllText($AppPath)
    # Match the single CSP declaration inside wrappedPreviewDocument, including the malformed quote from the prior patch.
    $pattern = '(?m)^(?<indent>[ \t]*)const cspMeta\s*=\s*"<meta http-equiv=.*Content-Security-Policy.*$'
    $rx = [regex]::new($pattern)
    $matches = $rx.Matches($app)
    if ($matches.Count -ne 1) {
        throw ("Deklarasi CSP preview harus ditemukan tepat 1 kali, ditemukan {0}. File app.js tidak cocok; dibatalkan." -f $matches.Count)
    }

    $correctLine = 'const cspMeta = "<meta http-equiv=\"Content-Security-Policy\" content=\"default-src ''none''; script-src ''unsafe-inline'' https://cdn.jsdelivr.net/npm/three@0.160.0/build/three.module.js; style-src ''unsafe-inline''; img-src data: blob:; font-src data: blob:; media-src data: blob:; connect-src ''none''; frame-src ''none''; child-src ''none''; object-src ''none''; worker-src ''none''; manifest-src ''none''; base-uri ''none''; form-action ''none''\">";'
    $evaluator = [System.Text.RegularExpressions.MatchEvaluator]{
        param($m)
        return $m.Groups['indent'].Value + $correctLine
    }
    $app = $rx.Replace($app, $evaluator, 1)
    [System.IO.File]::WriteAllText($AppPath, $app, [System.Text.UTF8Encoding]::new($false))

    # Validate the complete frontend bundle before keeping the change.
    $node = Get-Command node -ErrorAction SilentlyContinue
    if ($node) {
        & $node.Source --check $AppPath
        if ($LASTEXITCODE -ne 0) {
            throw 'Pemeriksaan sintaks JavaScript gagal. File dipulihkan dari backup.'
        }
        Write-Host 'Pemeriksaan sintaks JavaScript: OK' -ForegroundColor Green
    } else {
        Write-Warning 'Node.js tidak ditemukan; pemeriksaan sintaks otomatis dilewati.'
    }

    Write-Host ''
    Write-Host 'Hotfix berhasil: JavaScript utama kembali valid.' -ForegroundColor Green
    Write-Host 'Preview, tombol render, upload MP3, dan event UI dapat diinisialisasi kembali.' -ForegroundColor Cyan
    Write-Host 'Dukungan Three.js 0.160.0 tetap diizinkan melalui CSP.' -ForegroundColor Cyan
    Write-Host ("Backup: {0}" -f $BackupDir) -ForegroundColor Yellow
}
catch {
    Write-Warning 'Hotfix gagal. Memulihkan web/app.js dari backup.'
    Copy-Item -LiteralPath (Join-Path $BackupDir 'app.js') -Destination $AppPath -Force
    Write-Warning ("Backup aman tersimpan di: {0}" -f $BackupDir)
    throw
}
