# MotionForge public HTML sandbox hardening.
# Keeps inline animation scripts working while isolating submitted HTML from the site.
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$rendererPath = Join-Path $projectRoot 'server/renderer.py'
$frontendPath = Join-Path $projectRoot 'web/app.js'
$targets = @($rendererPath, $frontendPath)
foreach ($target in $targets) {
    if (-not (Test-Path -LiteralPath $target -PathType Leaf)) {
        throw "File proyek tidak ditemukan: $target. Jalankan installer dari folder utama MotionForge."
    }
}

$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$backupRoot = Join-Path $projectRoot "backup-before-html-sandbox-$stamp"
New-Item -ItemType Directory -Path $backupRoot -Force | Out-Null
Copy-Item -LiteralPath $rendererPath -Destination (Join-Path $backupRoot 'renderer.py')
Copy-Item -LiteralPath $frontendPath -Destination (Join-Path $backupRoot 'app.js')
$utf8NoBom = [System.Text.UTF8Encoding]::new($false)

function Replace-Once {
    param(
        [string]$Content,
        [string]$Pattern,
        [string]$Replacement,
        [string]$Label,
        [System.Text.RegularExpressions.RegexOptions]$Options = [System.Text.RegularExpressions.RegexOptions]::None
    )
    $found = [System.Text.RegularExpressions.Regex]::Matches($Content, $Pattern, $Options)
    if ($found.Count -ne 1) {
        throw "Pola $Label harus ditemukan tepat 1 kali, ditemukan $($found.Count). Tidak ada perubahan yang diteruskan."
    }
    $m = $found[0]
    return $Content.Substring(0, $m.Index) + $Replacement + $Content.Substring($m.Index + $m.Length)
}

try {
    $renderer = [System.IO.File]::ReadAllText($rendererPath)
    $frontend = [System.IO.File]::ReadAllText($frontendPath)
    $renderer = $renderer.Replace("`r`n", "`n")
    $frontend = $frontend.Replace("`r`n", "`n")

    if ($renderer.Contains('MOTIONFORGE_RENDER_CSP_V1') -or $frontend.Contains('MOTIONFORGE_PREVIEW_CSP_V1')) {
        throw 'Proteksi HTML sudah terpasang. Tidak perlu menjalankan patch ini dua kali.'
    }

    $renderer = Replace-Once $renderer '(?m)^import os$' "import os`nimport re" 'import re pada renderer'

    $helper = @'
# MOTIONFORGE_RENDER_CSP_V1
_RENDER_CSP_CONTENT = (
    "default-src 'none'; "
    "script-src 'unsafe-inline'; "
    "style-src 'unsafe-inline'; "
    "img-src data: blob:; "
    "font-src data: blob:; "
    "media-src data: blob:; "
    "connect-src 'none'; "
    "frame-src 'none'; "
    "child-src 'none'; "
    "object-src 'none'; "
    "worker-src 'none'; "
    "manifest-src 'none'; "
    "base-uri 'none'; "
    "form-action 'none'"
)


def _inject_render_csp(source_html: str) -> str:
    """Apply a restrictive policy before any submitted markup or script runs."""
    meta = f'<meta http-equiv="Content-Security-Policy" content="{_RENDER_CSP_CONTENT}">'
    head = re.search(r"<head\b[^>]*>", source_html, flags=re.IGNORECASE)
    if head:
        return source_html[:head.end()] + meta + source_html[head.end():]
    html = re.search(r"<html\b[^>]*>", source_html, flags=re.IGNORECASE)
    if html:
        return source_html[:html.end()] + f"<head>{meta}</head>" + source_html[html.end():]
    doctype = re.match(r"\s*<!doctype\s+html[^>]*>", source_html, flags=re.IGNORECASE)
    if doctype:
        return source_html[:doctype.end()] + meta + source_html[doctype.end():]
    return meta + source_html


'@
    $renderer = Replace-Once $renderer '(?m)^def render_video\($' ($helper + 'def render_video(') 'helper CSP renderer'

    $networkPattern = '(?m)^            def block_network\(route\):\n                url = route\.request\.url\.lower\(\)\n                if url\.startswith\(\("http://", "https://", "ws://", "wss://", "file://"\)\):\n                    route\.abort\("blockedbyclient"\)\n                else:\n                    route\.continue_\(\)'
    $newNetwork = @'
            def block_network(route):
                url = route.request.url.lower()
                scheme = url.split(":", 1)[0] if ":" in url else ""
                if scheme in {"data", "blob", "about"}:
                    route.continue_()
                else:
                    route.abort("blockedbyclient")
'@
    $newNetwork = $newNetwork.TrimEnd([char[]]@([char]13, [char]10))
    $renderer = Replace-Once $renderer $networkPattern $newNetwork 'network allowlist renderer'

    $renderer = Replace-Once $renderer 'source_html = html_path\.read_text\(encoding="utf-8"\)' 'source_html = _inject_render_csp(html_path.read_text(encoding="utf-8"))' 'CSP source injection'

    $pageGuards = @'
page.on("dialog", lambda dialog: dialog.dismiss())
            page.on("popup", lambda popup: popup.close())
            page.on("download", lambda download: download.cancel())
            page.add_init_script("""(() => {
                try { Object.defineProperty(window, 'open', { value: () => null, configurable: false }); } catch (_) {}
                try { Object.defineProperty(navigator, 'sendBeacon', { value: () => false, configurable: false }); } catch (_) {}
            })();""")
'@
    $renderer = Replace-Once $renderer 'page\.on\("dialog", lambda dialog: dialog\.dismiss\(\)\)' $pageGuards 'popup and download restrictions'

    $previewInsert = @'
    // MOTIONFORGE_PREVIEW_CSP_V1: the submitted document stays inside the sandboxed preview.
    const cspMeta = "<meta http-equiv=\"Content-Security-Policy\" content=\"default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data: blob:; font-src data: blob:; media-src data: blob:; connect-src 'none'; frame-src 'none'; child-src 'none'; object-src 'none'; worker-src 'none'; manifest-src 'none'; base-uri 'none'; form-action 'none'\">";
    const headTag = /<head\b[^>]*>/i;
    const htmlTag = /<html\b[^>]*>/i;
    if (headTag.test(source)) source = source.replace(headTag, (match) => match + cspMeta);
    else if (htmlTag.test(source)) source = source.replace(htmlTag, (match) => match + '<head>' + cspMeta + '</head>');
    else source = cspMeta + source;
'@
    $frontend = Replace-Once $frontend '(?m)^  function wrappedPreviewDocument\(source\) \{$' ("  function wrappedPreviewDocument(source) {`n" + $previewInsert) 'preview CSP insertion'

    $linkGuards = @'
addEventListener('load', () => setMotion('pause'));
        // Links remain inert in the preview. Forms and frames are blocked by CSP and iframe sandbox.
        document.addEventListener('click', (event) => {
          const link = event.target && event.target.closest ? event.target.closest('a[href]') : null;
          if (link) event.preventDefault();
        }, true);
'@
    $frontend = Replace-Once $frontend 'addEventListener\(''load'', \(\) => setMotion\(''pause''\)\);' $linkGuards 'preview link blocking'

    # Write atomically with Windows-friendly CRLF line endings.
    $rendererOut = $renderer -replace "(?<!`r)`n", "`r`n"
    $frontendOut = $frontend -replace "(?<!`r)`n", "`r`n"
    $rendererTemp = "$rendererPath.sandbox.tmp"
    $frontendTemp = "$frontendPath.sandbox.tmp"
    [System.IO.File]::WriteAllText($rendererTemp, $rendererOut, $utf8NoBom)
    [System.IO.File]::WriteAllText($frontendTemp, $frontendOut, $utf8NoBom)
    Move-Item -LiteralPath $rendererTemp -Destination $rendererPath -Force
    Move-Item -LiteralPath $frontendTemp -Destination $frontendPath -Force

    Write-Host ''
    Write-Host 'Proteksi HTML MotionForge berhasil dipasang.' -ForegroundColor Green
    Write-Host 'HTML tetap dapat menjalankan animasi inline, tetapi tidak dapat memuat frame/objek, mengirim form, membuat koneksi, membuka popup, atau menavigasi keluar dari preview.'
    Write-Host "Backup: $backupRoot"
    Write-Host 'Catatan: panel visual tetap dapat dirender sebagai konten video, tetapi terisolasi dari UI MotionForge.' -ForegroundColor Yellow
}
catch {
    Copy-Item -LiteralPath (Join-Path $backupRoot 'renderer.py') -Destination $rendererPath -Force
    Copy-Item -LiteralPath (Join-Path $backupRoot 'app.js') -Destination $frontendPath -Force
    Write-Warning 'Patch gagal. File asli dipulihkan dari backup.'
    Write-Host "Backup: $backupRoot" -ForegroundColor Yellow
    throw
}
