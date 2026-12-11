$ErrorActionPreference = 'Stop'

$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$indexPath = Join-Path $root 'web\index.html'
$cssSource = Join-Path $root 'web\panel-layout.css'

if (-not (Test-Path -LiteralPath $indexPath -PathType Leaf)) {
    throw 'web\index.html tidak ditemukan. Extract ZIP ini di folder utama MotionForge (folder yang berisi folder web).'
}
if (-not (Test-Path -LiteralPath $cssSource -PathType Leaf)) {
    throw 'web\panel-layout.css tidak ditemukan. Extract ulang ZIP patch.'
}

$html = [System.IO.File]::ReadAllText($indexPath)
if ($html.Contains('class="studio-dashboard"')) {
    Write-Host 'Layout panel sudah terpasang. Tidak ada file yang diubah.' -ForegroundColor Yellow
    exit 0
}

$monitorMarker = '          <section class="panel monitor-panel" id="monitorPanel">'
$noticeMarker = '          <section class="notice-card">'
$asideCloseMarker = '        </aside>'
$workspaceCloseMarker = '      </section>'

$monitorStart = $html.IndexOf($monitorMarker, [System.StringComparison]::Ordinal)
$noticeStart = if ($monitorStart -ge 0) { $html.IndexOf($noticeMarker, $monitorStart, [System.StringComparison]::Ordinal) } else { -1 }
$asideCloseStart = if ($noticeStart -ge 0) { $html.IndexOf($asideCloseMarker, $noticeStart, [System.StringComparison]::Ordinal) } else { -1 }
$workspaceCloseStart = if ($asideCloseStart -ge 0) { $html.IndexOf($workspaceCloseMarker, $asideCloseStart, [System.StringComparison]::Ordinal) } else { -1 }

if ($monitorStart -lt 0 -or $noticeStart -lt 0 -or $asideCloseStart -lt 0 -or $workspaceCloseStart -lt 0) {
    throw 'Struktur web/index.html tidak cocok dengan versi MotionForge yang diharapkan. File asli tidak diubah.'
}

$styleMarker = '<link rel="stylesheet" href="./styles.css?v=20261211-studio">'
if (-not $html.Contains($styleMarker)) {
    throw 'Tag stylesheet styles.css tidak ditemukan. File asli tidak diubah.'
}

$workspaceCloseEnd = $workspaceCloseStart + $workspaceCloseMarker.Length
$prefix = $html.Substring(0, $monitorStart).TrimEnd()
$operationPanels = $html.Substring($monitorStart, $noticeStart - $monitorStart).TrimEnd()
$noticePanel = $html.Substring($noticeStart, $asideCloseStart - $noticeStart).TrimEnd()
$tail = $html.Substring($workspaceCloseEnd)

$dashboardBlock = @"

        </aside>
      </section>

      <section class="studio-dashboard" aria-labelledby="operationsTitle">
        <div class="dashboard-section-heading">
          <div>
            <div class="dashboard-section-kicker">RENDER OPERATIONS</div>
            <h2 id="operationsTitle">Render operations</h2>
            <p>Monitor worker health, manage queued jobs and review recent render activity.</p>
          </div>
        </div>
        <div class="studio-dashboard-grid">
$operationPanels
        </div>
$noticePanel
      </section>
"@

$newHtml = $prefix + $dashboardBlock + $tail
$newHtml = $newHtml.Replace($styleMarker, $styleMarker + "`r`n  <link rel=""stylesheet"" href=""./panel-layout.css?v=20261211-layout"">")

$backupDir = Join-Path $root ('backups\ui-layout-' + (Get-Date -Format 'yyyyMMdd-HHmmss'))
New-Item -ItemType Directory -Path $backupDir -Force | Out-Null
Copy-Item -LiteralPath $indexPath -Destination (Join-Path $backupDir 'index.html')

$encoding = New-Object System.Text.UTF8Encoding -ArgumentList $false
[System.IO.File]::WriteAllText($indexPath, $newHtml, $encoding)

Write-Host ''
Write-Host 'MotionForge panel layout berhasil dipasang.' -ForegroundColor Green
Write-Host 'Backup index.html:' (Join-Path $backupDir 'index.html')
Write-Host 'File baru: web\panel-layout.css'
Write-Host 'Tidak ada file backend, database, Docker volume, atau data render yang diubah.'
