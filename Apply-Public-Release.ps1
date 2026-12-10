$ErrorActionPreference = 'Stop'

$projectRoot = (Get-Location).Path
$webDir = Join-Path $projectRoot 'web'
$appJsPath = Join-Path $webDir 'app.js'
$indexPath = Join-Path $webDir 'index.html'
$appPyPath = Join-Path $projectRoot 'server\app.py'
$workerPyPath = Join-Path $projectRoot 'server\worker.py'
$publicJsPath = Join-Path $webDir 'public-release.js'

$requiredPaths = @($appJsPath, $indexPath, $appPyPath, $workerPyPath, $publicJsPath)
foreach ($path in $requiredPaths) {
    if (-not (Test-Path -LiteralPath $path -PathType Leaf)) {
        throw "File project tidak ditemukan: $path. Extract ZIP ke folder utama MotionForge, bukan ke dalam folder web."
    }
}

function Replace-Text {
    param(
        [string]$Text,
        [string]$Old,
        [string]$New,
        [string]$Description
    )
    if ($Text.Contains($Old)) { return $Text.Replace($Old, $New) }
    if ($Text.Contains($New)) { return $Text }
    throw "Tidak dapat menerapkan perubahan '$Description'. File sumber berbeda dari versi yang diharapkan. Tidak ada file yang ditulis."
}

function Write-Utf8NoBom {
    param([string]$Path, [string]$Content)
    [System.IO.File]::WriteAllText($Path, $Content, ([System.Text.UTF8Encoding]::new($false)))
}

# Remove infrastructure-specific wording from strings displayed to visitors.
$appJs = [System.IO.File]::ReadAllText($appJsPath)
$replacements = @(
    @{ Old = "connecting: 'Connecting', connected: 'Render server online', disconnected: 'Server unavailable',"; New = "connecting: 'Checking availability', connected: 'Render engine available', disconnected: 'Render engine offline',"; Name = 'English engine status' },
    @{ Old = "localRender: 'Home-server rendering', noInstall: 'No desktop app required',"; New = "localRender: 'MP4 video creation', noInstall: 'No desktop app required',"; Name = 'English public label' },
    @{ Old = "renderNote: 'Rendered on your configured home server.', renderQueue: 'Render queue', queueSubtitle: 'Jobs are processed one at a time.',"; New = "renderNote: 'Estimated time adapts to your output settings.', renderQueue: 'Render queue', queueSubtitle: 'Jobs are processed in queue order.',"; Name = 'English render note' },
    @{ Old = "singleWorker: 'Single render worker'"; New = "singleWorker: 'Sequential rendering'"; Name = 'English queue label' },
    @{ Old = "securityNotice: 'For safety, external network requests inside submitted HTML are blocked during server rendering. Embed assets directly in your HTML.'"; New = "securityNotice: 'External network requests from submitted HTML are blocked during rendering. Embed assets directly in your HTML.'"; Name = 'English security notice' },
    @{ Old = "downloaded: 'Downloaded · removed from server'"; New = "downloaded: 'Downloaded · temporary file cleared'"; Name = 'English download status' },
    @{ Old = "badApi: 'Set API_BASE_URL in web/config.js to your Tailscale Funnel URL.'"; New = "badApi: 'Rendering is currently unavailable. Please try again later.'"; Name = 'English API message' },
    @{ Old = "serverConfigMissing: 'The server is online, but the public API URL is not configured.'"; New = "serverConfigMissing: 'Rendering is currently unavailable. Please try again later.'"; Name = 'English config message' },
    @{ Old = "renderWaiting: 'Waiting for the render worker…'"; New = "renderWaiting: 'Waiting for your render to start…'"; Name = 'English waiting message' },
    @{ Old = "connecting: 'Menghubungkan', connected: 'Server render aktif', disconnected: 'Server tidak tersedia',"; New = "connecting: 'Memeriksa ketersediaan', connected: 'Engine render tersedia', disconnected: 'Engine render sedang off',"; Name = 'Indonesian engine status' },
    @{ Old = "localRender: 'Render di home server', noInstall: 'Tanpa aplikasi desktop',"; New = "localRender: 'Pembuatan video MP4', noInstall: 'Tanpa aplikasi desktop',"; Name = 'Indonesian public label' },
    @{ Old = "renderNote: 'Diproses di home server yang lu konfigurasi.', renderQueue: 'Antrean render', queueSubtitle: 'Job diproses satu per satu.',"; New = "renderNote: 'Estimasi waktu disesuaikan dengan pengaturan video.', renderQueue: 'Antrean render', queueSubtitle: 'Job diproses sesuai urutan antrean.',"; Name = 'Indonesian render note' },
    @{ Old = "singleWorker: 'Satu worker render'"; New = "singleWorker: 'Pemrosesan berurutan'"; Name = 'Indonesian queue label' },
    @{ Old = "securityNotice: 'Demi keamanan, request jaringan eksternal dari HTML akan diblokir saat render di server. Sematkan aset langsung di HTML.'"; New = "securityNotice: 'Permintaan jaringan eksternal dari HTML yang dikirim diblokir selama proses render. Sematkan aset langsung di HTML.'"; Name = 'Indonesian security notice' },
    @{ Old = "downloaded: 'Terunduh · dihapus dari server'"; New = "downloaded: 'Terunduh · file sementara dibersihkan'"; Name = 'Indonesian download status' },
    @{ Old = "badApi: 'Atur API_BASE_URL di web/config.js ke URL Tailscale Funnel lu.'"; New = "badApi: 'Layanan render sedang tidak tersedia. Silakan coba lagi nanti.'"; Name = 'Indonesian API message' },
    @{ Old = "serverConfigMissing: 'Server aktif, tetapi URL API publik belum dikonfigurasi.'"; New = "serverConfigMissing: 'Layanan render sedang tidak tersedia. Silakan coba lagi nanti.'"; Name = 'Indonesian config message' },
    @{ Old = "renderWaiting: 'Menunggu worker render…'"; New = "renderWaiting: 'Menunggu giliran render…'"; Name = 'Indonesian waiting message' },
    @{ Old = "showToast(language === 'id' ? 'Download dimulai. File akan dihapus dari server setelah terkirim.' : 'Download started. The server removes the file after transfer.');"; New = "showToast(language === 'id' ? 'Download dimulai. File sementara akan dibersihkan setelah terkirim.' : 'Download started. Your temporary file will be cleared after transfer.');"; Name = 'Download toast' }
)
foreach ($item in $replacements) {
    $appJs = Replace-Text $appJs $item.Old $item.New $item.Name
}

# Register the new public UI script after the existing app bundle.
$index = [System.IO.File]::ReadAllText($indexPath)
$oldScript = '<script defer src="./app.js"></script>'
$newScript = $oldScript + "`r`n  <script defer src=`"./public-release.js`"></script>"
$index = Replace-Text $index $oldScript $newScript 'public UI script reference'

# Add a worker heartbeat so API health means the render engine is actually ready.
$appPy = [System.IO.File]::ReadAllText($appPyPath)
$appPy = Replace-Text $appPy '_worker_task: asyncio.Task | None = None' "_worker_task: asyncio.Task | None = None`r`n_heartbeat_task: asyncio.Task | None = None" 'worker heartbeat task reference'

$heartbeatTableOld = '        connection.execute("CREATE INDEX IF NOT EXISTS idx_jobs_expiry ON jobs(expires_at)")'
$heartbeatTableNew = @'
        connection.execute("CREATE INDEX IF NOT EXISTS idx_jobs_expiry ON jobs(expires_at)")
        connection.execute("""
            CREATE TABLE IF NOT EXISTS worker_heartbeat (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                last_seen REAL NOT NULL
            )
        """)
'@
$appPy = Replace-Text $appPy $heartbeatTableOld $heartbeatTableNew 'worker heartbeat table'

$workerLoopMarker = 'async def worker_loop() -> None:'
$workerLoopWithHeartbeat = @'
def touch_worker_heartbeat() -> None:
    with db() as connection:
        connection.execute(
            "INSERT INTO worker_heartbeat (id, last_seen) VALUES (1, ?) "
            "ON CONFLICT(id) DO UPDATE SET last_seen = excluded.last_seen",
            (time.time(),),
        )


async def worker_heartbeat_loop() -> None:
    while True:
        await asyncio.to_thread(touch_worker_heartbeat)
        await asyncio.sleep(2)


async def worker_loop() -> None:
'@
$appPy = Replace-Text $appPy $workerLoopMarker $workerLoopWithHeartbeat 'worker heartbeat loop'

$startupHealthOld = @'
@app.on_event("startup")
async def startup() -> None:
    global _worker_task
    init_db()
    if RUN_WORKER:
        _worker_task = asyncio.create_task(worker_loop())


@app.on_event("shutdown")
async def shutdown() -> None:
    global _worker_task
    if _worker_task:
        _worker_task.cancel()
        try:
            await _worker_task
        except asyncio.CancelledError:
            pass


@app.get("/api/health")
async def health():
    return {"ok": True, "service": "MotionForge Render API"}
'@
$startupHealthNew = @'
@app.on_event("startup")
async def startup() -> None:
    global _worker_task, _heartbeat_task
    init_db()
    if RUN_WORKER:
        _worker_task = asyncio.create_task(worker_loop())
        _heartbeat_task = asyncio.create_task(worker_heartbeat_loop())


@app.on_event("shutdown")
async def shutdown() -> None:
    global _worker_task, _heartbeat_task
    for task in (_worker_task, _heartbeat_task):
        if task:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass


@app.get("/api/health")
async def health():
    try:
        with db() as connection:
            row = connection.execute(
                "SELECT last_seen FROM worker_heartbeat WHERE id = 1"
            ).fetchone()
        last_seen = float(row["last_seen"]) if row else 0.0
    except sqlite3.Error:
        last_seen = 0.0

    render_ready = bool(last_seen and (time.time() - last_seen) <= 8)
    if not render_ready:
        return JSONResponse({"ok": False, "render_ready": False}, status_code=503)
    return {"ok": True, "render_ready": True}
'@
$appPy = Replace-Text $appPy $startupHealthOld $startupHealthNew 'render readiness health endpoint'

# Run the heartbeat concurrently with the isolated render loop.
$workerPy = [System.IO.File]::ReadAllText($workerPyPath)
$workerPy = Replace-Text $workerPy 'from .app import init_db, worker_loop' 'from .app import init_db, worker_heartbeat_loop, worker_loop' 'worker heartbeat import'
$workerPy = Replace-Text $workerPy '    await worker_loop()' '    await asyncio.gather(worker_loop(), worker_heartbeat_loop())' 'worker heartbeat runner'

# Commit staged updates only after every expected source marker has been validated.
Write-Utf8NoBom $appJsPath $appJs
Write-Utf8NoBom $indexPath $index
Write-Utf8NoBom $appPyPath $appPy
Write-Utf8NoBom $workerPyPath $workerPy

Write-Host ''
Write-Host 'MotionForge public release update berhasil diterapkan.' -ForegroundColor Green
Write-Host 'File yang berubah: web/app.js, web/index.html, server/app.py, server/worker.py.'
Write-Host 'File baru: web/public-release.js.'
Write-Host 'Langkah berikutnya: rebuild Docker API + worker, lalu commit/push perubahan ke GitHub.'
