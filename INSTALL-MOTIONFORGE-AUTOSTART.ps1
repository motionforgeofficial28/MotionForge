$ErrorActionPreference = 'Stop'
$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$StartScript = Join-Path $ProjectRoot 'START-MOTIONFORGE.ps1'
$TaskName = 'MotionForge AutoStart'

function Test-IsAdministrator {
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    $principal = New-Object Security.Principal.WindowsPrincipal($identity)
    return $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}

if (-not (Test-IsAdministrator)) {
    Write-Host 'Meminta hak Administrator...' -ForegroundColor Yellow
    Start-Process -FilePath 'powershell.exe' -ArgumentList ('-NoProfile -ExecutionPolicy Bypass -File "{0}"' -f $PSCommandPath) -Verb RunAs
    exit 0
}

if (-not (Test-Path -LiteralPath $StartScript)) { throw 'START-MOTIONFORGE.ps1 tidak ditemukan.' }
if (-not (Test-Path -LiteralPath (Join-Path $ProjectRoot '.env'))) {
    throw 'File .env belum ada. Salin .env.example menjadi .env dan isi Turnstile sebelum memasang autostart.'
}

$tailscaleCommand = Get-Command 'tailscale.exe' -ErrorAction SilentlyContinue
if ($tailscaleCommand) {
    $tailscalePath = $tailscaleCommand.Source
} else {
    $candidate = Join-Path $env:ProgramFiles 'Tailscale\tailscale.exe'
    if (Test-Path -LiteralPath $candidate) { $tailscalePath = $candidate }
}
if (-not $tailscalePath) {
    throw 'Tailscale CLI tidak ditemukan. Install Tailscale, login, lalu jalankan script ini kembali.'
}

$service = Get-Service -Name 'Tailscale' -ErrorAction SilentlyContinue
if (-not $service) { throw 'Windows service Tailscale tidak ditemukan.' }
Set-Service -Name 'Tailscale' -StartupType Automatic
if ($service.Status -ne 'Running') { Start-Service -Name 'Tailscale' }

Write-Host 'Mengaktifkan Tailscale Unattended Mode...' -ForegroundColor Cyan
& $tailscalePath set --unattended=true
if ($LASTEXITCODE -ne 0) {
    throw 'Gagal mengaktifkan Tailscale unattended. Pastikan Tailscale sudah login dan jalankan script sebagai Administrator.'
}

$identityName = [Security.Principal.WindowsIdentity]::GetCurrent().Name
$powerShellExe = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
$argumentLine = '-NoProfile -NonInteractive -ExecutionPolicy Bypass -File "{0}" -FromTask' -f $StartScript
$action = New-ScheduledTaskAction -Execute $powerShellExe -Argument $argumentLine -WorkingDirectory $ProjectRoot
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $identityName
$principal = New-ScheduledTaskPrincipal -UserId $identityName -LogonType Interactive -RunLevel Highest
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Minutes 20)
$task = New-ScheduledTask -Action $action -Trigger $trigger -Principal $principal -Settings $settings -Description 'Starts Docker Desktop, MotionForge containers, and Tailscale Funnel after the configured Windows user signs in.'
Register-ScheduledTask -TaskName $TaskName -InputObject $task -Force | Out-Null

Write-Host ''
Write-Host 'Autostart MotionForge berhasil dipasang.' -ForegroundColor Green
Write-Host ('Task: ' + $TaskName)
Write-Host ('Trigger: saat user ' + $identityName + ' login')
Write-Host ''
Write-Host 'PENTING:' -ForegroundColor Yellow
Write-Host '1. Pastikan Docker Desktop sudah memakai Linux containers + WSL 2.'
Write-Host '2. Launcher akan membuka Docker Desktop dan menunggu Docker Engine siap.'
Write-Host '3. Jalankan START-MOTIONFORGE.ps1 sekali secara manual sebagai Administrator untuk setup/otorisasi Funnel pertama kali.'
Write-Host '4. Setelah itu, task akan menjalankan MotionForge otomatis setiap kali user Windows ini login.'
Write-Host ''
Write-Host 'Catatan: Docker Desktop berbasis WSL 2 tidak otomatis menjalankan engine sebelum user login. Tailscale Unattended dapat tetap aktif saat belum login; API MotionForge baru hidup setelah user login dan Docker Desktop berjalan.' -ForegroundColor Yellow
