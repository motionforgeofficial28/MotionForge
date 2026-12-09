$ErrorActionPreference = 'Stop'
$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path

function Test-IsAdministrator {
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    $principal = New-Object Security.Principal.WindowsPrincipal($identity)
    return $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}

if (-not (Test-IsAdministrator)) {
    Start-Process -FilePath 'powershell.exe' -ArgumentList ('-NoProfile -ExecutionPolicy Bypass -File "{0}"' -f $PSCommandPath) -Verb RunAs
    exit 0
}

Set-Location -LiteralPath $ProjectRoot
$tailscale = Get-Command 'tailscale.exe' -ErrorAction SilentlyContinue
if (-not $tailscale) {
    $candidate = Join-Path $env:ProgramFiles 'Tailscale\tailscale.exe'
    if (Test-Path -LiteralPath $candidate) { $tailscalePath = $candidate }
} else {
    $tailscalePath = $tailscale.Source
}

if ($tailscalePath) {
    Write-Host 'Menonaktifkan endpoint Funnel publik...' -ForegroundColor Yellow
    & $tailscalePath funnel --bg --https=443 off
    if ($LASTEXITCODE -ne 0) {
        Write-Warning 'Funnel tidak berhasil dimatikan. Periksa: tailscale funnel status'
    }
}

$docker = Get-Command 'docker.exe' -ErrorAction SilentlyContinue
if (-not $docker) { throw 'Docker CLI tidak ditemukan.' }
Write-Host 'Menghentikan container MotionForge...' -ForegroundColor Yellow
& $docker.Source compose down
if ($LASTEXITCODE -ne 0) { throw 'docker compose down gagal.' }
Write-Host 'MotionForge dihentikan. Tailscale tetap aktif, tetapi Funnel sudah dimatikan.' -ForegroundColor Green
