$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest

$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$AppPath = Join-Path $ProjectRoot 'web\app.js'
$RendererPath = Join-Path $ProjectRoot 'server\renderer.py'
$DockerfilePath = Join-Path $ProjectRoot 'Dockerfile'

foreach ($required in @($AppPath, $RendererPath, $DockerfilePath)) {
    if (-not (Test-Path -LiteralPath $required -PathType Leaf)) {
        throw ("File proyek tidak ditemukan: {0}. Extract ZIP di folder utama MotionForge." -f $required)
    }
}

$BackupDir = Join-Path $ProjectRoot ('backup-before-threejs-' + (Get-Date -Format 'yyyyMMdd-HHmmss'))
New-Item -ItemType Directory -Path $BackupDir -Force | Out-Null
Copy-Item -LiteralPath $AppPath -Destination (Join-Path $BackupDir 'app.js') -Force
Copy-Item -LiteralPath $RendererPath -Destination (Join-Path $BackupDir 'renderer.py') -Force
Copy-Item -LiteralPath $DockerfilePath -Destination (Join-Path $BackupDir 'Dockerfile') -Force

function Replace-ExactlyOne {
    param(
        [Parameter(Mandatory = $true)][string]$Text,
        [Parameter(Mandatory = $true)][string]$Pattern,
        [Parameter(Mandatory = $true)][string]$Replacement,
        [Parameter(Mandatory = $true)][string]$Label
    )
    $rx = [regex]::new($Pattern)
    $found = $rx.Matches($Text)
    if ($found.Count -ne 1) {
        throw ("Anchor {0} harus ditemukan tepat 1 kali, ditemukan {1}. File lokal berbeda; patch dibatalkan." -f $Label, $found.Count)
    }
    return $rx.Replace($Text, $Replacement, 1)
}

try {
    $app = [System.IO.File]::ReadAllText($AppPath)
    $renderer = [System.IO.File]::ReadAllText($RendererPath)
    $dockerfile = [System.IO.File]::ReadAllText($DockerfilePath)

    # Preview: allow the exact pinned Three.js module URL only.
    $previewCsp = @'
const cspMeta = "<meta http-equiv=\"Content-Security-Policy\" content=\"default-src 'none'; script-src 'unsafe-inline' https://cdn.jsdelivr.net/npm/three@0.160.0/build/three.module.js; style-src 'unsafe-inline'; img-src data: blob:; font-src data: blob:; media-src data: blob:; connect-src 'none'; frame-src 'none'; child-src 'none'; object-src 'none'; worker-src 'none'; manifest-src 'none'; base-uri 'none'; form-action 'none'">";
'@
    $previewCsp = $previewCsp.TrimEnd()
    $app = Replace-ExactlyOne -Text $app -Pattern '(?m)^([ \t]*)const cspMeta\s*=\s*".*Content-Security-Policy.*";\s*$' -Replacement ('$1' + $previewCsp) -Label 'Preview CSP di web/app.js'

    # Update both language versions of the public security notice if both are present.
    $noticePattern = "securityNotice:\s*'[^']*'"
    $noticeRx = [regex]::new($noticePattern)
    $noticeMatches = $noticeRx.Matches($app)
    if ($noticeMatches.Count -eq 2) {
        $script:noticeIndex = 0
        $noticeEvaluator = [System.Text.RegularExpressions.MatchEvaluator]{
            param($m)
            $script:noticeIndex++
            if ($script:noticeIndex -eq 1) {
                return "securityNotice: 'The pinned Three.js 0.160.0 module is enabled; other external network requests remain blocked.'"
            }
            return "securityNotice: 'Modul Three.js 0.160.0 diizinkan; permintaan jaringan eksternal lainnya tetap diblokir.'"
        }
        $app = $noticeRx.Replace($app, $noticeEvaluator)
    } else {
        Write-Warning 'Teks securityNotice tidak ditemukan dalam format yang dikenal; teks UI dibiarkan apa adanya.'
    }

    # Render CSP must authorize the exact same URL; runtime route fulfils it from a local, verified file.
    $oldScriptCsp = '    "script-src ''unsafe-inline''; "'
    $newScriptCsp = '    "script-src ''unsafe-inline'' https://cdn.jsdelivr.net/npm/three@0.160.0/build/three.module.js; "'
    $renderer = Replace-ExactlyOne -Text $renderer -Pattern ([regex]::Escape($oldScriptCsp)) -Replacement $newScriptCsp -Label 'Render CSP di server/renderer.py'

    $routePattern = '(?ms)^            def block_network\(route\):\r?\n.*?^            context\.route\("\*\*/\*", block_network\)'
    $newRouteBlock = @'
            THREE_MODULE_URL = "https://cdn.jsdelivr.net/npm/three@0.160.0/build/three.module.js"
            THREE_MODULE_FILE = Path(__file__).resolve().parent / "vendor" / "three.module.js"

            def block_network(route):
                from urllib.parse import urlsplit
                try:
                    parsed = urlsplit(route.request.url)
                    scheme = (parsed.scheme or "").lower()
                    host = (parsed.hostname or "").lower()
                    path = parsed.path or ""
                    is_three_module = (
                        scheme == "https"
                        and host == "cdn.jsdelivr.net"
                        and parsed.port in (None, 443)
                        and parsed.username is None
                        and parsed.password is None
                        and path == "/npm/three@0.160.0/build/three.module.js"
                    )
                    if is_three_module:
                        if THREE_MODULE_FILE.is_file():
                            route.fulfill(
                                path=str(THREE_MODULE_FILE),
                                content_type="application/javascript; charset=utf-8",
                                headers={"Access-Control-Allow-Origin": "*"},
                            )
                        else:
                            route.abort("failed")
                    elif scheme in {"data", "blob", "about"}:
                        route.continue_()
                    else:
                        route.abort("blockedbyclient")
                except Exception:
                    route.abort("blockedbyclient")

            context.route("**/*", block_network)
'@
    $newRouteBlock = $newRouteBlock.TrimEnd()
    $renderer = Replace-ExactlyOne -Text $renderer -Pattern $routePattern -Replacement $newRouteBlock -Label 'Network route filter di server/renderer.py'

    # Enable WebGL in headless Chromium using its software renderer.
    $oldBrowserOptions = '            browser_options = {"headless": True, "args": ["--disable-dev-shm-usage"]}'
    $newBrowserOptions = @'
            browser_options = {
                "headless": True,
                "args": [
                    "--disable-dev-shm-usage",
                    "--enable-webgl",
                    "--use-gl=angle",
                    "--use-angle=swiftshader",
                    "--enable-unsafe-swiftshader",
                ],
            }
'@
    $newBrowserOptions = $newBrowserOptions.TrimEnd()
    $renderer = Replace-ExactlyOne -Text $renderer -Pattern ([regex]::Escape($oldBrowserOptions)) -Replacement $newBrowserOptions -Label 'Chromium WebGL options di server/renderer.py'

    # The worker has network_mode:none. Download the pinned module during image build and verify SRI.
    $dockerAnchor = 'COPY server /app/server'
    $vendorBuildStep = @'
RUN mkdir -p /app/server/vendor \
    && python -c "import base64,hashlib,pathlib,urllib.request; url='https://cdn.jsdelivr.net/npm/three@0.160.0/build/three.module.js'; data=urllib.request.urlopen(url,timeout=60).read(); expected='sha384-61S/Nu32S3E5+n+KpCOTb2eRYps6fVKm+9Gz1QBvSePFthb46f063Aa/qe/lykFZ'; actual='sha384-'+base64.b64encode(hashlib.sha384(data).digest()).decode('ascii'); assert actual == expected, 'Three.js integrity check failed'; pathlib.Path('/app/server/vendor/three.module.js').write_bytes(data)"
'@
    $vendorBuildStep = $vendorBuildStep.TrimEnd()
    $dockerfile = Replace-ExactlyOne -Text $dockerfile -Pattern ('(?m)^' + [regex]::Escape($dockerAnchor) + '\s*$') -Replacement ($dockerAnchor + "`r`n" + $vendorBuildStep) -Label 'COPY server di Dockerfile'

    [System.IO.File]::WriteAllText($AppPath, $app, [System.Text.UTF8Encoding]::new($false))
    [System.IO.File]::WriteAllText($RendererPath, $renderer, [System.Text.UTF8Encoding]::new($false))
    [System.IO.File]::WriteAllText($DockerfilePath, $dockerfile, [System.Text.UTF8Encoding]::new($false))

    Write-Host ''
    Write-Host 'Three.js 0.160.0 berhasil diaktifkan untuk preview dan render.' -ForegroundColor Green
    Write-Host 'Worker tetap offline saat runtime; modul Three.js dipenuhi dari salinan lokal terverifikasi.' -ForegroundColor Cyan
    Write-Host ("Backup: {0}" -f $BackupDir) -ForegroundColor Yellow
}
catch {
    Write-Warning 'Pemasangan gagal. Memulihkan file dari backup.'
    Copy-Item -LiteralPath (Join-Path $BackupDir 'app.js') -Destination $AppPath -Force
    Copy-Item -LiteralPath (Join-Path $BackupDir 'renderer.py') -Destination $RendererPath -Force
    Copy-Item -LiteralPath (Join-Path $BackupDir 'Dockerfile') -Destination $DockerfilePath -Force
    Write-Warning ("Backup aman tersimpan di: {0}" -f $BackupDir)
    throw
}
