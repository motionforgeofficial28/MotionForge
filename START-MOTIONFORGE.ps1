[CmdletBinding()]
param(
    [switch]$FromTask
)

$ErrorActionPreference = 'Stop'
$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$LogDirectory = Join-Path $ProjectRoot 'logs'
$LogFile = Join-Path $LogDirectory 'motionforge-startup.log'
New-Item -ItemType Directory -Path $LogDirectory -Force | Out-Null

function Write-Log {
    param(
        [Parameter(Mandatory = $true)][string]$Message,
        [ValidateSet('INFO', 'WARN', 'ERROR')][string]$Level = 'INFO'
    )
    $line = '{0} [{1}] {2}' -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'), $Level, $Message
    Add-Content -LiteralPath $LogFile -Value $line -Encoding UTF8
    Write-Host $line
}

function Test-IsAdministrator {
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    $principal = New-Object Security.Principal.WindowsPrincipal($identity)
    return $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}

function Find-TailscaleExe {
    $command = Get-Command 'tailscale.exe' -ErrorAction SilentlyContinue
    if ($command) { return $command.Source }
    $candidates = @(
        (Join-Path $env:ProgramFiles 'Tailscale\tailscale.exe'),
        (Join-Path ${env:ProgramFiles(x86)} 'Tailscale\tailscale.exe')
    )
    foreach ($candidate in $candidates) {
        if ($candidate -and (Test-Path -LiteralPath $candidate)) { return $candidate }
    }
    throw 'Tailscale CLI tidak ditemukan. Install Tailscale untuk Windows terlebih dahulu.'
}

function Find-DockerExe {
    $command = Get-Command 'docker.exe' -ErrorAction SilentlyContinue
    if ($command) { return $command.Source }
    $candidates = @(
        (Join-Path $env:ProgramFiles 'Docker\Docker\resources\bin\docker.exe'),
        (Join-Path $env:LOCALAPPDATA 'Programs\DockerDesktop\resources\bin\docker.exe')
    )
    foreach ($candidate in $candidates) {
        if (Test-Path -LiteralPath $candidate) { return $candidate }
    }
    throw 'Docker CLI tidak ditemukan. Install Docker Desktop dan aktifkan WSL 2 engine.'
}

function Invoke-NativeChecked {
    param(
        [Parameter(Mandatory = $true)][string]$FilePath,
        [Parameter(Mandatory = $true)][string[]]$Arguments,
        [Parameter(Mandatory = $true)][string]$Description
    )
    $output = & $FilePath @Arguments 2>&1
    $exitCode = $LASTEXITCODE
    foreach ($line in $output) {
        if ($null -ne $line -and "$line".Trim()) { Write-Log "$line" }
    }
    if ($exitCode -ne 0) {
        throw "$Description gagal (exit code $exitCode). Lihat log: $LogFile"
    }
}

try {
    if (-not (Test-IsAdministrator)) {
        Write-Log 'Meminta hak Administrator untuk mengelola Tailscale Funnel dan Docker.' 'WARN'
        $scriptPath = $PSCommandPath
        $argumentLine = '-NoProfile -ExecutionPolicy Bypass -File "{0}"' -f $scriptPath
        if ($FromTask) { $argumentLine += ' -FromTask' }
        Start-Process -FilePath 'powershell.exe' -ArgumentList $argumentLine -Verb RunAs
        exit 0
    }

    Write-Log 'Memulai MotionForge.'
    Set-Location -LiteralPath $ProjectRoot

    if (-not (Test-Path -LiteralPath (Join-Path $ProjectRoot '.env'))) {
        throw 'File .env tidak ditemukan. Salin .env.example menjadi .env dan isi konfigurasi terlebih dahulu.'
    }
    if (-not (Test-Path -LiteralPath (Join-Path $ProjectRoot 'docker-compose.yml'))) {
        throw 'docker-compose.yml tidak ditemukan. Pastikan script berada di root folder MotionForge.'
    }

    # Tailscale on Windows is a Windows service. Unattended mode should be enabled once
    # through INSTALL-MOTIONFORGE-AUTOSTART.ps1 (or tailscale set --unattended=true).
    $tailscaleExe = Find-TailscaleExe
    $tailscaleService = Get-Service -Name 'Tailscale' -ErrorAction SilentlyContinue
    if (-not $tailscaleService) {
        throw 'Windows service Tailscale tidak ditemukan. Install dan login ke Tailscale terlebih dahulu.'
    }
    if ($tailscaleService.Status -ne 'Running') {
        Write-Log 'Menyalakan Windows service Tailscale.'
        Start-Service -Name 'Tailscale'
        $tailscaleService.WaitForStatus('Running', [TimeSpan]::FromSeconds(30))
    }

    $tsIp = & $tailscaleExe ip -4 2>&1
    $tsExit = $LASTEXITCODE
    if ($tsExit -ne 0 -or -not (($tsIp | Out-String).Trim())) {
        throw 'Tailscale belum login/terhubung. Buka Tailscale, login, lalu jalankan ulang START-MOTIONFORGE.'
    }
    Write-Log ('Tailscale aktif dengan IPv4: ' + (($tsIp | Out-String).Trim()))

    $dockerExe = Find-DockerExe
    $desktopCandidates = @(
        (Join-Path $env:ProgramFiles 'Docker\Docker\Docker Desktop.exe'),
        (Join-Path $env:LOCALAPPDATA 'Programs\DockerDesktop\Docker Desktop.exe'),
        (Join-Path $env:LOCALAPPDATA 'Programs\Docker\Docker\Docker Desktop.exe')
    )
    $desktopExe = $desktopCandidates | Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1
    $desktopProcess = Get-Process -Name 'Docker Desktop' -ErrorAction SilentlyContinue
    if (-not $desktopProcess -and $desktopExe) {
        Write-Log 'Menjalankan Docker Desktop.'
        Start-Process -FilePath $desktopExe | Out-Null
    }

    Write-Log 'Menunggu Docker Engine/WSL2 siap (maksimal 6 menit).'
    $dockerReady = $false
    for ($attempt = 1; $attempt -le 72; $attempt++) {
        $null = & $dockerExe info 2>&1
        if ($LASTEXITCODE -eq 0) {
            $dockerReady = $true
            break
        }
        Start-Sleep -Seconds 5
    }
    if (-not $dockerReady) {
        throw 'Docker Engine belum siap setelah 4 menit. Pastikan Docker Desktop memakai Linux containers + WSL 2. Cek Docker Desktop dan log startup.'
    }
    Write-Log 'Docker Engine sudah siap.'

    Write-Log 'Menyalakan container API dan worker MotionForge.'
    Invoke-NativeChecked -FilePath $dockerExe -Arguments @('compose', 'up', '-d') -Description 'docker compose up -d'

    Write-Log 'Menunggu API health check di http://127.0.0.1:3000/api/health (maksimal 3 menit).'
    $apiReady = $false
    for ($attempt = 1; $attempt -le 60; $attempt++) {
        try {
            $health = Invoke-RestMethod -Uri 'http://127.0.0.1:3000/api/health' -Method Get -TimeoutSec 4
            if ($health.ok -eq $true) {
                $apiReady = $true
                break
            }
        } catch {
            # API may need a little time while the containers initialize.
        }
        Start-Sleep -Seconds 3
    }
    if (-not $apiReady) {
        throw 'API belum sehat. Jalankan: docker compose logs --tail 150 motionforge-api dan motionforge-worker.'
    }
    Write-Log 'API MotionForge sehat.'

    # Funnel's --bg configuration persists across Tailscale restarts and machine reboots.
    Write-Log 'Memastikan Tailscale Funnel mengarah ke API lokal port 3000.'
    Invoke-NativeChecked -FilePath $tailscaleExe -Arguments @('funnel', '--bg', '3000') -Description 'tailscale funnel --bg 3000'
    $funnelStatus = & $tailscaleExe funnel status 2>&1
    foreach ($line in $funnelStatus) {
        if ($null -ne $line -and "$line".Trim()) { Write-Log "$line" }
    }

    Write-Log 'MotionForge berhasil dijalankan. API lokal: http://127.0.0.1:3000'
    Write-Log 'URL Funnel dapat dilihat melalui: tailscale funnel status'
    exit 0
}
catch {
    Write-Log $_.Exception.Message 'ERROR'
    Write-Host ''
    Write-Host 'MotionForge belum berhasil dijalankan. Periksa log:' -ForegroundColor Yellow
    Write-Host $LogFile -ForegroundColor Yellow
    if (-not $FromTask) { Read-Host 'Tekan Enter untuk menutup' | Out-Null }
    exit 1
}
