$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root

$targets = @('web/app.js', 'web/studio.js', 'server/app.py', 'server/renderer.py', 'Dockerfile')
foreach ($relative in $targets) {
    if (-not (Test-Path (Join-Path $root $relative))) {
        throw "File proyek tidak ditemukan: $relative. Extract installer di folder utama MotionForge."
    }
}

$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$backup = Join-Path $root "backup-before-codeanimation-v4-$stamp"
New-Item -ItemType Directory -Path $backup -Force | Out-Null
foreach ($relative in $targets) {
    $destination = Join-Path $backup $relative
    New-Item -ItemType Directory -Path (Split-Path -Parent $destination) -Force | Out-Null
    Copy-Item -LiteralPath (Join-Path $root $relative) -Destination $destination -Force
}

function Write-Utf8NoBom([string]$Path, [string]$Content) {
    [System.IO.File]::WriteAllText($Path, $Content, [System.Text.UTF8Encoding]::new($false))
}

function Replace-RegexOnce {
    param(
        [string]$RelativePath,
        [string]$Pattern,
        [string]$Replacement,
        [System.Text.RegularExpressions.RegexOptions]$Options = [System.Text.RegularExpressions.RegexOptions]::None
    )
    $path = Join-Path $root $RelativePath
    $content = [System.IO.File]::ReadAllText($path)
    $regex = [System.Text.RegularExpressions.Regex]::new($Pattern, $Options)
    $count = $regex.Matches($content).Count
    if ($count -ne 1) {
        throw "Anchor pada $RelativePath harus muncul tepat 1 kali, ditemukan $count. File lokal berbeda dari basis patch."
    }
    $replacementValue = $Replacement
    # Pertahankan line ending yang ikut tertelan oleh pola regex. Tanpa ini,
    # baris sesudah blok pengganti dapat menempel (contoh: context.route + page =).
    $replacementScript = {
        param($match)
        $value = [string]$replacementValue
        if ($match.Value.EndsWith("`r`n") -and -not $value.EndsWith("`n")) {
            $value += "`r`n"
        } elseif ($match.Value.EndsWith("`n") -and -not $value.EndsWith("`n")) {
            $value += "`n"
        }
        return $value
    }
    $replacementScript = $replacementScript.GetNewClosure()
    $evaluator = [System.Text.RegularExpressions.MatchEvaluator]$replacementScript
    $updated = $regex.Replace($content, $evaluator, 1)
    Write-Utf8NoBom $path $updated
}

function Replace-RegexAll {
    param(
        [string]$RelativePath,
        [string]$Pattern,
        [string]$Replacement,
        [int]$ExpectedCount,
        [System.Text.RegularExpressions.RegexOptions]$Options = [System.Text.RegularExpressions.RegexOptions]::None
    )
    $path = Join-Path $root $RelativePath
    $content = [System.IO.File]::ReadAllText($path)
    $regex = [System.Text.RegularExpressions.Regex]::new($Pattern, $Options)
    $count = $regex.Matches($content).Count
    if ($count -ne $ExpectedCount) {
        throw "Anchor pada $RelativePath harus muncul $ExpectedCount kali, ditemukan $count. File lokal berbeda dari basis patch."
    }
    $replacementValue = $Replacement
    # Terapkan perlindungan line ending yang sama untuk penggantian banyak anchor.
    $replacementScript = {
        param($match)
        $value = [string]$replacementValue
        if ($match.Value.EndsWith("`r`n") -and -not $value.EndsWith("`n")) {
            $value += "`r`n"
        } elseif ($match.Value.EndsWith("`n") -and -not $value.EndsWith("`n")) {
            $value += "`n"
        }
        return $value
    }
    $replacementScript = $replacementScript.GetNewClosure()
    $evaluator = [System.Text.RegularExpressions.MatchEvaluator]$replacementScript
    $updated = $regex.Replace($content, $evaluator)
    Write-Utf8NoBom $path $updated
}

try {
    # 1) Preview CSP: izinkan hanya paket Three.js versi terkunci dan Google Fonts.
    $previewCsp = @'
    const cspMeta = `<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline' https://cdn.jsdelivr.net/npm/three@0.160.0/; style-src 'unsafe-inline' https://fonts.googleapis.com; img-src data: blob:; font-src data: blob: https://fonts.gstatic.com; media-src data: blob:; connect-src 'none'; frame-src 'none'; child-src 'none'; object-src 'none'; worker-src 'none'; manifest-src 'none'; base-uri 'none'; form-action 'none';">`;
'@
    Replace-RegexOnce 'web/app.js' '^[ \t]*const cspMeta = .*?;[ \t]*\r?$' $previewCsp ([System.Text.RegularExpressions.RegexOptions]::Multiline)

    # 2) Bridge tombol Preview agar dapat pause/resume engine MF pada dokumen CodeAnimation.
    $previewBridge = @'
    const clearBridge = `<script>
      (() => {
        const mf = window.MF;
        if (!mf || !mf.S || typeof mf.start !== 'function') return;
        const state = mf.S;
        const nativeRaf = window.requestAnimationFrame.bind(window);
        let lastLoop = null;
        let pauseAfterStart = true;
        window.requestAnimationFrame = (callback) => nativeRaf((timestamp) => {
          lastLoop = callback;
          callback(timestamp);
        });
        const scheduleLoop = () => {
          if (typeof lastLoop === 'function') nativeRaf((timestamp) => lastLoop(timestamp));
        };
        const restart = () => {
          if (!state.ready) { pauseAfterStart = false; return; }
          state.playing = false;
          state.hidAt = 0;
          state.t0 = performance.now();
          state.frame = 0;
          state.done = false;
          state.ms = [];
          state.last = 0;
          try { mf.H.renderFrame(0); } catch (error) { mf.fail(error); return; }
          state.playing = true;
          scheduleLoop();
        };
        const pause = () => {
          if (!state.ready) { pauseAfterStart = true; return; }
          if (state.playing) {
            state.playing = false;
            state.hidAt = performance.now();
          }
        };
        const play = () => {
          if (!state.ready) { pauseAfterStart = false; return; }
          if (state.done) { restart(); return; }
          if (state.hidAt) {
            state.t0 += performance.now() - state.hidAt;
            state.hidAt = 0;
          }
          if (!state.playing) {
            state.playing = true;
            scheduleLoop();
          }
        };
        const originalStart = mf.start.bind(mf);
        mf.start = (...args) => {
          originalStart(...args);
          if (pauseAfterStart) {
            state.playing = false;
            state.hidAt = performance.now();
            pauseAfterStart = false;
          }
        };
        window.__motionForgePreviewControl = (action) => {
          if (action === 'pause') pause();
          else if (action === 'play') play();
          else if (action === 'restart') restart();
        };
      })();
    <\/script>`;
    if (/<script\s+type=["']module["']/i.test(source) && /window\.MF\s*=/.test(source)) {
      source = source.replace(/<script\s+type=["']module["']/i, `${clearBridge}<script type="module"`);
    }
    const controller = `<script>
'@
    Replace-RegexOnce 'web/app.js' '    const controller = `<script>' $previewBridge ([System.Text.RegularExpressions.RegexOptions]::None)

    $setMotionBlock = @'
        const setMotion = (action) => {
          if (typeof window.__motionForgePreviewControl === 'function') {
            try { window.__motionForgePreviewControl(action); } catch (_) {}
          }
          document.getAnimations({subtree:true}).forEach((animation) => {
            try { action === 'play' ? animation.play() : animation.pause(); } catch (_) {}
          });
        };
'@
    $oldSetMotion = @'
        const setMotion = (action) => {
          document.getAnimations({subtree:true}).forEach((animation) => {
            try { action === 'play' ? animation.play() : animation.pause(); } catch (_) {}
          });
        };
'@
    Replace-RegexOnce 'web/app.js' '        const setMotion = \(action\) => \{\s*document\.getAnimations\(\{subtree:true\}\)\.forEach\(\(animation\) => \{\s*try \{ action === ''play'' \? animation\.play\(\) : animation\.pause\(\); \} catch \(_\) \{\}\s*\}\);\s*\};' $setMotionBlock ([System.Text.RegularExpressions.RegexOptions]::Singleline)

    # 3) Kenali dokumen MotionForge Clear dan ambil durasi meta tanpa mengubah sumber HTML.
    $clearDetector = @'
  function getMotionForgeClearProfile(source) {
    const isClear = /window\.MF\s*=\s*\(\(\)\s*=>/.test(source) &&
      /function\s+buildCameraX\s*\(/.test(source) &&
      /MF\.H\.renderFrame/.test(source) &&
      /<script\b[^>]*type=["']module["']/i.test(source);
    if (!isClear) return null;
    const match = source.match(/\bconst\s+META\s*=\s*\{[\s\S]{0,2400}?\bdur\s*:\s*(\d+(?:\.\d+)?)/);
    return { duration: match ? Number(match[1]) : NaN };
  }

  function sendPreviewCommand(action) {
'@
    Replace-RegexOnce 'web/app.js' '(?m)^  function sendPreviewCommand\(action\) \{' $clearDetector ([System.Text.RegularExpressions.RegexOptions]::None)

    # Preview format Clear mengikuti durasi META.dur dan rasio 9:16, supaya kontrol Play tidak berhenti di durasi default.
    $previewProfilePatch = @'
    const code = $('#htmlCode').value.trim();
    const clearProfile = getMotionForgeClearProfile(code);
    if (clearProfile && Number.isFinite(clearProfile.duration) && clearProfile.duration > 0 && clearProfile.duration <= 600) {
      $('#durationInput').value = clearProfile.duration.toFixed(2);
      setPreviewAspect('portrait');
    }
'@
    Replace-RegexOnce 'web/app.js' '(?m)^    const code = \$\(''#htmlCode''\)\.value\.trim\(\);\r?$' $previewProfilePatch ([System.Text.RegularExpressions.RegexOptions]::None)

    # Perbarui keterangan keamanan di dua bahasa.
    Replace-RegexOnce 'web/app.js' "securityNotice: 'The pinned Three\.js 0\.160\.0 module is enabled; other external network requests remain blocked\.'," "securityNotice: 'Three.js 0.160.0, add-ons, and JetBrains Mono are supported; other external requests remain blocked.'," ([System.Text.RegularExpressions.RegexOptions]::None)
    Replace-RegexOnce 'web/app.js' "securityNotice: 'Modul Three\.js 0\.160\.0 diizinkan; permintaan jaringan eksternal lainnya tetap diblokir\.'," "securityNotice: 'Three.js 0.160.0, add-ons, dan JetBrains Mono didukung; permintaan eksternal lainnya tetap diblokir.'," ([System.Text.RegularExpressions.RegexOptions]::None)

    # Paksa preset video sesuai meta prompt: 1080x1920, 60 FPS, durasi META.dur, tanpa soundtrack tambahan.
    $profileValidation = @'
    const clearProfile = getMotionForgeClearProfile(html);
    if (!clearProfile && !validateSettings(true)) return;
    if (clearProfile) {
      if (!Number.isFinite(clearProfile.duration) || clearProfile.duration <= 0 || clearProfile.duration > 600) {
        showToast(language === 'id' ? 'META.dur tidak valid. Durasi CodeAnimation harus 0–600 detik.' : 'META.dur is invalid. CodeAnimation duration must be 0–600 seconds.', true);
        return;
      }
      setRenderOrientation('portrait');
      $('#resolutionSelect').value = '1080';
      $('#fpsSelect').value = '60';
      $('#durationInput').value = clearProfile.duration.toFixed(2);
      $('#videoFadeIn').value = '0';
      $('#videoFadeOut').value = '0';
      $('#audioFadeIn').value = '0';
      $('#audioFadeOut').value = '0';
      $('#volumeRange').value = '100';
      $('#volumeValue').value = '100%';
      useAudioDuration = false;
      $('#followAudioBtn').classList.remove('selected');
    }
'@
    Replace-RegexOnce 'web/app.js' '(?m)^    if \(!validateSettings\(true\)\) return;\r?$' $profileValidation ([System.Text.RegularExpressions.RegexOptions]::None)

    # Tambahkan deteksi pada Quick Preview dan nonaktifkan mode 5s/720p untuk dokumen yang harus identik.
    $quickPreviewGuard = @'
    const clearProfile = motionForge.isMotionForgeClearDocument(html);
    if (clearProfile) {
      motionForge.showToast(language === 'id'
        ? 'Quick Preview tidak dipakai untuk CodeAnimation agar format 1080×1920 @ 60 FPS tetap utuh. Gunakan Render MP4.'
        : 'Quick Preview is disabled for CodeAnimation to preserve 1080×1920 at 60 FPS. Use Render MP4.', true);
      return;
    }

    const token = motionForge.getTurnstileToken();
'@
    Replace-RegexOnce 'web/studio.js' '(?m)^    const token = motionForge\.getTurnstileToken\(\);\r?$' $quickPreviewGuard ([System.Text.RegularExpressions.RegexOptions]::None)
    Replace-RegexOnce 'web/app.js' '(?m)^    getLanguage: \(\) => language,\r?$' "    getLanguage: () => language,`r`n    isMotionForgeClearDocument: (source) => Boolean(getMotionForgeClearProfile(source))," ([System.Text.RegularExpressions.RegexOptions]::None)

    # Hanya render reguler yang tidak boleh menyertakan MP3 untuk format Clear; quick preview selalu non-Clear.
    Replace-RegexAll 'web/app.js' "if \(selectedAudio\) form\.append\('soundtrack', selectedAudio, selectedAudio\.name\);" "if (selectedAudio && !clearProfile) form.append('soundtrack', selectedAudio, selectedAudio.name);" 1

    # 4) API: jadikan aturan format khusus berlaku meski request dikirim langsung, bukan dari UI.
    Replace-RegexOnce 'server/app.py' '(?m)^import math\r?$' "import math`r`nimport re" ([System.Text.RegularExpressions.RegexOptions]::None)
    $apiHelpers = @'

def _is_motionforge_clear_document(source_html: str) -> bool:
    return bool(
        re.search(r"window\s*\.\s*MF\s*=\s*\(\s*\(\s*\)\s*=>", source_html)
        and re.search(r"function\s+buildCameraX\s*\(", source_html)
        and re.search(r"MF\.H\.renderFrame", source_html)
        and re.search(r"<script\b[^>]*type=[\"']module[\"']", source_html, re.IGNORECASE)
    )


def _motionforge_clear_duration(source_html: str) -> float | None:
    match = re.search(r"\bconst\s+META\s*=\s*\{[\s\S]{0,2400}?\bdur\s*:\s*(\d+(?:\.\d+)?)", source_html)
    return float(match.group(1)) if match else None


class PriorityUpdate(BaseModel):
'@
    Replace-RegexOnce 'server/app.py' '(?m)^class PriorityUpdate\(BaseModel\):\r?$' $apiHelpers ([System.Text.RegularExpressions.RegexOptions]::None)

    $apiProfile = @'
    motionforge_clear = _is_motionforge_clear_document(html)
    if motionforge_clear:
        if preview_only:
            raise HTTPException(status_code=422, detail="CodeAnimation menggunakan render penuh 1080×1920 @ 60 FPS; Quick Preview tidak didukung.")
        clear_duration = _motionforge_clear_duration(html)
        if clear_duration is None or not (0 < clear_duration <= MAX_DURATION_SECONDS):
            raise HTTPException(status_code=422, detail="META.dur pada HTML CodeAnimation tidak valid atau melebihi 600 detik.")
        parsed.orientation = "portrait"
        parsed.resolution = "1080"
        parsed.fps = 60
        parsed.duration = clear_duration
        parsed.use_audio_duration = False
        parsed.video_fade_in = 0
        parsed.video_fade_out = 0
        parsed.audio_volume = 100
        parsed.audio_fade_in = 0
        parsed.audio_fade_out = 0
    if parsed.resolution not in RESOLUTIONS:
'@
    Replace-RegexOnce 'server/app.py' '(?m)^    if parsed\.resolution not in RESOLUTIONS:\r?$' $apiProfile ([System.Text.RegularExpressions.RegexOptions]::None)
    Replace-RegexOnce 'server/app.py' '(?m)^        if soundtrack and soundtrack\.filename:\r?$' '        if soundtrack and soundtrack.filename and not motionforge_clear:' ([System.Text.RegularExpressions.RegexOptions]::None)
    Replace-RegexOnce 'server/app.py' '(?m)^        elif parsed\.use_audio_duration:\r?$' "        elif motionforge_clear and soundtrack:`r`n            await soundtrack.close()`r`n        elif parsed.use_audio_duration:" ([System.Text.RegularExpressions.RegexOptions]::None)

    # 5) Renderer: CSP, modul Three.js lokal, font lokal, dan clock per-frame deterministik.
    $rendererHelpers = @'
# MOTIONFORGE_RENDER_CSP_V1
_RENDER_CSP_CONTENT = (
    "default-src 'none'; "
    "script-src 'unsafe-inline' https://cdn.jsdelivr.net/npm/three@0.160.0/; "
    "style-src 'unsafe-inline' https://fonts.googleapis.com; "
    "img-src data: blob:; "
    "font-src data: blob: https://fonts.gstatic.com; "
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

THREE_CDN_PREFIX = "/npm/three@0.160.0/"
THREE_VENDOR_ROOT = Path(__file__).resolve().parent / "vendor" / "three-0.160.0" / "package"
_JETBRAINS_LOCAL_CSS = """
@font-face{font-family:'JetBrains Mono';font-style:normal;font-weight:400;src:local('JetBrains Mono'),local('JetBrains Mono Regular');}
@font-face{font-family:'JetBrains Mono';font-style:normal;font-weight:600;src:local('JetBrains Mono SemiBold');}
@font-face{font-family:'JetBrains Mono';font-style:normal;font-weight:700;src:local('JetBrains Mono Bold');}
@font-face{font-family:'JetBrains Mono';font-style:italic;font-weight:400;src:local('JetBrains Mono Italic');}
"""


def _is_motionforge_clear_document(source_html: str) -> bool:
    return bool(
        re.search(r"window\s*\.\s*MF\s*=\s*\(\s*\(\s*\)\s*=>", source_html)
        and re.search(r"function\s+buildCameraX\s*\(", source_html)
        and re.search(r"MF\.H\.renderFrame", source_html)
        and re.search(r"<script\b[^>]*type=[\"']module[\"']", source_html, re.IGNORECASE)
    )


def _motionforge_clear_duration(source_html: str) -> float | None:
    match = re.search(r"\bconst\s+META\s*=\s*\{[\s\S]{0,2400}?\bdur\s*:\s*(\d+(?:\.\d+)?)", source_html)
    return float(match.group(1)) if match else None


def _prepare_motionforge_clear_document(source_html: str) -> str:
    """Translate the prompt's six pinned +esm imports to the offline Three.js package."""
    core_esm = "https://cdn.jsdelivr.net/npm/three@0.160.0/+esm"
    core_raw = "https://cdn.jsdelivr.net/npm/three@0.160.0/build/three.module.js"
    source_html = source_html.replace(core_esm, core_raw)
    source_html = re.sub(
        r"https://cdn\.jsdelivr\.net/npm/three@0\.160\.0/(examples/jsm/[^\"'\s]+?)/\+esm",
        r"https://cdn.jsdelivr.net/npm/three@0.160.0/\1",
        source_html,
    )
    if not re.search(r"<script\s+type=[\"']importmap[\"']", source_html, re.IGNORECASE):
        import_map = (
            '<script type="importmap">{"imports":{'
            '"three":"https://cdn.jsdelivr.net/npm/three@0.160.0/build/three.module.js",'
            '"three/addons/":"https://cdn.jsdelivr.net/npm/three@0.160.0/examples/jsm/"'
            '}}</script>'
        )
        head = re.search(r"<head\b[^>]*>", source_html, re.IGNORECASE)
        if head:
            source_html = source_html[:head.end()] + import_map + source_html[head.end():]
        else:
            source_html = import_map + source_html

    # Browser preview tetap memakai jam normal. Hanya proses render MP4 yang memakai jam virtual ini.
    clock_script = r"""<script>
(() => {
  let virtualNow = 0;
  let nextHandle = 1;
  const callbacks = new Map();
  const now = () => virtualNow;
  try { Object.defineProperty(Performance.prototype, 'now', { configurable: true, value: now }); }
  catch (_) { try { Object.defineProperty(performance, 'now', { configurable: true, value: now }); } catch (_) {} }
  window.requestAnimationFrame = (callback) => {
    const handle = nextHandle++;
    callbacks.set(handle, callback);
    return handle;
  };
  window.cancelAnimationFrame = (handle) => callbacks.delete(handle);
  Object.defineProperty(window, '__motionforgeAdvanceFrame', {
    configurable: false,
    value: (milliseconds) => {
      virtualNow = Number(milliseconds) || 0;
      const current = Array.from(callbacks.values());
      callbacks.clear();
      for (const callback of current) callback(virtualNow);
      return current.length;
    }
  });
})();
</script>"""
    head = re.search(r"<head\b[^>]*>", source_html, re.IGNORECASE)
    if head:
        source_html = source_html[:head.end()] + clock_script + source_html[head.end():]
    else:
        source_html = clock_script + source_html
    return source_html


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
    Replace-RegexOnce 'server/renderer.py' '# MOTIONFORGE_RENDER_CSP_V1.*?(?=def render_video\()' $rendererHelpers ([System.Text.RegularExpressions.RegexOptions]::Singleline)

    $rendererStart = @'
    source_html = html_path.read_text(encoding="utf-8")
    motionforge_clear = _is_motionforge_clear_document(source_html)
    if motionforge_clear:
        clear_duration = _motionforge_clear_duration(source_html)
        if clear_duration is None or not (0 < clear_duration <= 600):
            raise RuntimeError("META.dur pada HTML CodeAnimation tidak valid atau melebihi 600 detik.")
        settings = dict(settings)
        settings.update({
            "orientation": "portrait", "resolution": "1080", "fps": 60,
            "duration": clear_duration, "use_audio_duration": False,
            "video_fade_in": 0, "video_fade_out": 0,
            "audio_fade_in": 0, "audio_fade_out": 0, "audio_volume": 100,
        })
        audio_path = None
        source_html = _prepare_motionforge_clear_document(source_html)
    resolution = str(settings["resolution"])
'@
    Replace-RegexOnce 'server/renderer.py' '(?m)^    resolution = str\(settings\["resolution"\]\)\r?$' $rendererStart ([System.Text.RegularExpressions.RegexOptions]::None)
    $frameCountPatch = @'
    frame_count = (math.floor(duration * fps + 0.5) + 1) if motionforge_clear else math.ceil(duration * fps)
    encoded_duration = frame_count / fps if motionforge_clear else duration
'@
    Replace-RegexOnce 'server/renderer.py' '(?m)^    frame_count = math\.ceil\(duration \* fps\)\r?$' $frameCountPatch ([System.Text.RegularExpressions.RegexOptions]::None)

    $networkBlock = @'
            from urllib.parse import unquote, urlsplit

            vendor_root = THREE_VENDOR_ROOT.resolve()

            def block_network(route):
                try:
                    parsed = urlsplit(route.request.url)
                    scheme = (parsed.scheme or "").lower()
                    host = (parsed.hostname or "").lower()
                    path = parsed.path or ""
                    if scheme in {"data", "blob", "about"}:
                        route.continue_()
                        return
                    if motionforge_clear and scheme == "https" and host == "cdn.jsdelivr.net" and path.startswith(THREE_CDN_PREFIX):
                        relative = unquote(path[len(THREE_CDN_PREFIX):])
                        candidate = (vendor_root / relative).resolve()
                        if vendor_root not in candidate.parents or not candidate.is_file() or candidate.suffix.lower() != ".js":
                            route.abort("blockedbyclient")
                            return
                        route.fulfill(
                            path=str(candidate),
                            content_type="application/javascript; charset=utf-8",
                            headers={"Access-Control-Allow-Origin": "*"},
                        )
                        return
                    if motionforge_clear and scheme == "https" and host == "fonts.googleapis.com" and path == "/css2" and "JetBrains" in parsed.query:
                        route.fulfill(
                            body=_JETBRAINS_LOCAL_CSS,
                            content_type="text/css; charset=utf-8",
                            headers={"Access-Control-Allow-Origin": "*"},
                        )
                        return
                    route.abort("blockedbyclient")
                except Exception:
                    route.abort("blockedbyclient")

            context.route("**/*", block_network)
'@
    Replace-RegexOnce 'server/renderer.py' '            THREE_MODULE_URL = .*?            context\.route\("\*\*/\*", block_network\)\r?\n' $networkBlock ([System.Text.RegularExpressions.RegexOptions]::Singleline)

    Replace-RegexOnce 'server/renderer.py' 'source_html = _inject_render_csp\(html_path\.read_text\(encoding="utf-8"\)\)' 'source_html = _inject_render_csp(source_html)' ([System.Text.RegularExpressions.RegexOptions]::None)

    $waitBlock = @'
            if motionforge_clear:
                try:
                    page.wait_for_function(
                        "() => Boolean(window.MF && window.MF.S && window.MF.S.ready && window.MF.S.playing && typeof window.__motionforgeAdvanceFrame === 'function') || Boolean(document.getElementById('mf-err'))",
                        polling=100,
                        timeout=60000,
                    )
                except PlaywrightTimeoutError as exc:
                    raise RuntimeError("Persiapan CodeAnimation melebihi 60 detik. Periksa WebGL2, shader, dan font JetBrains Mono.") from exc
                ready = page.evaluate("() => Boolean(window.MF && window.MF.S && window.MF.S.ready && window.MF.S.playing && typeof window.__motionforgeAdvanceFrame === 'function')")
                if not ready:
                    error_text = ""
                    if page.locator("#mf-err").count():
                        error_text = page.locator("#mf-err").inner_text(timeout=1000)
                    raise RuntimeError(error_text or "CodeAnimation gagal menyiapkan WebGL2 atau pustaka Three.js.")
            else:
                page.wait_for_timeout(250)
'@
    Replace-RegexOnce 'server/renderer.py' '(?m)^            page\.wait_for_timeout\(250\)\r?$' $waitBlock ([System.Text.RegularExpressions.RegexOptions]::None)

    $animationReset = @'
            if not motionforge_clear:
                try:
                    page.evaluate("""() => {
                        document.getAnimations({subtree: true}).forEach(animation => {
                            try { animation.pause(); animation.currentTime = 0; } catch (_) {}
                        });
                    }""")
                except Exception:
                    if cancel_check:
                        cancel_check()
                    raise
'@
    Replace-RegexOnce 'server/renderer.py' '            try:\r?\n                page\.evaluate\("""\(\) => \{\s*document\.getAnimations\(\{subtree: true\}\)\.forEach\(animation => \{\s*try \{ animation\.pause\(\); animation\.currentTime = 0; \} catch \(_\) \{\}\s*\}\);\s*\}"""\)\r?\n            except Exception:\r?\n                if cancel_check:\r?\n                    cancel_check\(\)\r?\n                raise' $animationReset ([System.Text.RegularExpressions.RegexOptions]::Singleline)

    # Catatan: blok ini menggantikan isi try yang sudah ada; indentasi harus 4 spasi lebih dalam.
    $frameStep = @'
                        if motionforge_clear:
                            frame_state = page.evaluate("""(timestamp) => {
                                window.__motionforgeAdvanceFrame(timestamp);
                                return {
                                    busy: Boolean(window.MF && window.MF.S && window.MF.S.busy),
                                    error: Boolean(document.getElementById('mf-err'))
                                };
                            }""", (frame_index / fps) * 1000.0 + (0.01 if frame_index else 0.0))
                            if frame_state.get("error"):
                                raise RuntimeError(page.locator("#mf-err").inner_text(timeout=1000))
                            if frame_state.get("busy"):
                                page.wait_for_function(
                                    "() => !window.MF || !window.MF.S || !window.MF.S.busy || Boolean(document.getElementById('mf-err'))",
                                    polling=25,
                                    timeout=30000,
                                )
                                if page.locator("#mf-err").count():
                                    raise RuntimeError(page.locator("#mf-err").inner_text(timeout=1000))
                        else:
                            page.evaluate("""(timestamp) => {
                                document.getAnimations({subtree: true}).forEach(animation => {
                                    try { animation.currentTime = timestamp; } catch (_) {}
                                });
                            }""", timestamp_ms)
'@
    Replace-RegexOnce 'server/renderer.py' '                        page\.evaluate\("""\(timestamp\) => \{\s*document\.getAnimations\(\{subtree: true\}\)\.forEach\(animation => \{\s*try \{ animation\.currentTime = timestamp; \} catch \(_\) \{\}\s*\}\);\s*\}""", timestamp_ms\)' $frameStep ([System.Text.RegularExpressions.RegexOptions]::Singleline)
    Replace-RegexAll 'server/renderer.py' '"-t", f"\{duration:\.3f\}"' '"-t", f"{encoded_duration:.3f}"' 2 ([System.Text.RegularExpressions.RegexOptions]::None)

    # 6) Docker image: paket Three.js lengkap + font JetBrains tersedia saat worker offline.
    Replace-RegexOnce 'Dockerfile' 'fonts-liberation libatomic1' 'fonts-liberation fonts-jetbrains-mono fontconfig libatomic1' ([System.Text.RegularExpressions.RegexOptions]::None)
    $vendorBuild = @'
RUN mkdir -p /app/server/vendor/three-0.160.0 \
    && python -c "import base64,hashlib,io,pathlib,tarfile,urllib.request; url='https://registry.npmjs.org/three/-/three-0.160.0.tgz'; data=urllib.request.urlopen(url,timeout=120).read(); expected='sha512-DLU8lc0zNIPkM7rH5/e1Ks1Z8tWCGRq6g8mPowdDJpw1CFBJMU7UoJjC6PefXW7z//SSl0b2+GCw14LB+uDhng=='; actual='sha512-'+base64.b64encode(hashlib.sha512(data).digest()).decode('ascii'); assert actual == expected, 'Three.js package integrity check failed'; root=pathlib.Path('/app/server/vendor/three-0.160.0'); root.mkdir(parents=True,exist_ok=True); archive=tarfile.open(fileobj=io.BytesIO(data),mode='r:gz'); archive.extractall(path=root,filter='data')"
RUN python -c "import hashlib,pathlib,subprocess,urllib.request; url='https://deb.debian.org/debian/pool/main/f/fonts-cascadia-code/fonts-cascadia-code_2407.24-1_all.deb'; data=urllib.request.urlopen(url,timeout=120).read(); expected='4b2e172088c773f401b72f3def1239f875219277ab682b11e89d77de7e7fd792'; actual=hashlib.sha256(data).hexdigest(); assert actual == expected, 'Cascadia Code font package integrity check failed'; path=pathlib.Path('/tmp/fonts-cascadia-code.deb'); path.write_bytes(data); subprocess.run(['dpkg-deb','-x',str(path),'/'],check=True); path.unlink()" \
    && fc-cache -f
'@
    Replace-RegexOnce 'Dockerfile' 'RUN mkdir -p /app/server/vendor\s*\\\r?\n\s*&& python -c "[^\r\n]*three\.module\.js[^\r\n]*"' $vendorBuild ([System.Text.RegularExpressions.RegexOptions]::Singleline)

    # 7) Verifikasi sintaks bila runtime tersedia.
    $node = Get-Command node -ErrorAction SilentlyContinue
    if ($node) {
        & node --check (Join-Path $root 'web/app.js')
        if ($LASTEXITCODE -ne 0) { throw 'Pemeriksaan sintaks web/app.js gagal.' }
        & node --check (Join-Path $root 'web/studio.js')
        if ($LASTEXITCODE -ne 0) { throw 'Pemeriksaan sintaks web/studio.js gagal.' }
    }
    $python = Get-Command python -ErrorAction SilentlyContinue
    if ($python) {
        & python -c "import ast,pathlib; [ast.parse(pathlib.Path(p).read_text(encoding='utf-8')) for p in ['server/app.py','server/renderer.py']]"
        if ($LASTEXITCODE -ne 0) { throw 'Pemeriksaan sintaks Python gagal.' }
    }
    Write-Host 'Patch CodeAnimation v4 berhasil dipasang.' -ForegroundColor Green
    Write-Host "Backup: $backup"
    Write-Host 'Perubahan: preview Three.js +esm, add-ons postprocessing, JetBrains Mono, format 1080x1920/60 FPS, dan jam render deterministik.'
}
catch {
    Write-Warning 'Pemasangan patch gagal. Memulihkan file dari backup...'
    foreach ($relative in $targets) {
        $source = Join-Path $backup $relative
        if (Test-Path $source) { Copy-Item -LiteralPath $source -Destination (Join-Path $root $relative) -Force }
    }
    Write-Warning "Backup aman tersimpan di: $backup"
    throw
}
