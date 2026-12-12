$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
$indexPath = Join-Path $root 'web/index.html'
$stylesPath = Join-Path $root 'web/styles.css'

if (!(Test-Path -LiteralPath $indexPath -PathType Leaf)) { throw 'File web/index.html tidak ditemukan. Extract ZIP ke folder utama proyek MotionForge.' }
if (!(Test-Path -LiteralPath $stylesPath -PathType Leaf)) { throw 'File web/styles.css tidak ditemukan. Extract ZIP ke folder utama proyek MotionForge.' }

$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$backupDir = Join-Path $root "backup-before-language-ui-fix-$stamp"
New-Item -ItemType Directory -Path $backupDir -Force | Out-Null
Copy-Item -LiteralPath $indexPath -Destination (Join-Path $backupDir 'index.html')
Copy-Item -LiteralPath $stylesPath -Destination (Join-Path $backupDir 'styles.css')

try {
    $html = [System.IO.File]::ReadAllText($indexPath, [System.Text.Encoding]::UTF8)
    $css  = [System.IO.File]::ReadAllText($stylesPath, [System.Text.Encoding]::UTF8)

    # Update favicon link without depending on attribute order or URL currently in use.
    $faviconPattern = '(?is)<link\b(?=[^>]*\brel\s*=\s*["'']icon["''])[^>]*>'
    $faviconRegex = [regex]::new($faviconPattern)
    $faviconReplacement = '<link rel="icon" type="image/png" href="https://raw.githubusercontent.com/motionforgeofficial28/MotionForge/refs/heads/main/Logo/Favicon.png">'
    if ($faviconRegex.IsMatch($html)) {
        $html = $faviconRegex.Replace($html, $faviconReplacement, 1)
    } else {
        $headPattern = '(?is)<head\b[^>]*>'
        if (-not [regex]::IsMatch($html, $headPattern)) { throw 'Tag <head> tidak ditemukan di web/index.html.' }
        $html = [regex]::Replace($html, $headPattern, ('$0' + "`r`n  " + $faviconReplacement), 1)
    }

    # Replace only the language control wrapper; keep the existing languageSelect ID/options
    # so the current app.js change handler and saved preference continue to work unchanged.
    $languagePattern = '(?is)<label\b(?=[^>]*\bclass\s*=\s*["'']language-select-wrap["''])[^>]*>.*?</label>'
    $languageRegex = [regex]::new($languagePattern)
    $languageReplacement = @'
<label class="language-select-wrap" aria-label="Interface language">
          <span class="language-icon" aria-hidden="true">
            <svg viewBox="0 0 24 24" focusable="false" aria-hidden="true">
              <circle cx="12" cy="12" r="9"></circle>
              <path d="M3 12h18M12 3a15 15 0 0 1 0 18M12 3a15 15 0 0 0 0 18"></path>
            </svg>
          </span>
          <span class="language-select-copy">
            <span class="language-eyebrow">LANGUAGE</span>
            <select id="languageSelect" class="language-select" aria-label="Select interface language">
              <option value="en">English</option>
              <option value="id">Bahasa Indonesia</option>
            </select>
          </span>
          <span class="language-chevron" aria-hidden="true">⌄</span>
        </label>
'@

    if ($languageRegex.IsMatch($html)) {
        $html = $languageRegex.Replace($html, $languageReplacement.TrimEnd(), 1)
    } elseif ($html -match 'language-select-copy') {
        # Already upgraded; allow a safe re-run.
    } else {
        throw 'Kontrol bahasa tidak ditemukan di web/index.html. Tidak ada file proyek yang diubah.'
    }

    # Change stylesheet cache key so static hosting does not keep serving the old CSS.
    $html = [regex]::Replace($html, '(?i)(href=["'']\./styles\.css)\?v=[^"'']*(["''])', ('$1?v=20261212-language-ui$2'), 1)

    $cssMarker = '/* MOTIONFORGE_LANGUAGE_PICKER_POLISH_V1 */'
    if (-not $css.Contains($cssMarker)) {
        $languageCss = @'

/* MOTIONFORGE_LANGUAGE_PICKER_POLISH_V1 */
.language-select-wrap {
  min-width: 166px;
  min-height: 43px;
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 5px 10px 5px 9px;
  border: 1px solid rgba(137, 158, 187, .24);
  border-radius: 10px;
  background: linear-gradient(145deg, rgba(29, 40, 56, .94), rgba(16, 24, 36, .96));
  color: #c9d5e4;
  box-shadow: inset 0 1px 0 rgba(255,255,255,.025), 0 5px 18px rgba(0,0,0,.12);
  transition: border-color .16s ease, background .16s ease, box-shadow .16s ease;
  cursor: pointer;
}
.language-select-wrap:hover,
.language-select-wrap:focus-within {
  border-color: rgba(169, 239, 103, .48);
  background: linear-gradient(145deg, rgba(34, 48, 63, .98), rgba(18, 29, 40, .98));
  box-shadow: 0 0 0 3px rgba(169, 239, 103, .055);
}
.language-icon {
  width: 29px;
  height: 29px;
  flex: 0 0 29px;
  display: grid;
  place-items: center;
  border: 1px solid rgba(139, 169, 255, .22);
  border-radius: 8px;
  color: #b8caff;
  background: rgba(139, 169, 255, .085);
}
.language-icon svg {
  width: 16px;
  height: 16px;
  fill: none;
  stroke: currentColor;
  stroke-width: 1.5;
  stroke-linecap: round;
  stroke-linejoin: round;
}
.language-select-copy {
  min-width: 0;
  flex: 1;
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 2px;
}
.language-eyebrow {
  color: #71839a;
  font-size: 7px;
  font-weight: 800;
  letter-spacing: 1.15px;
  line-height: 1;
}
.language-select {
  width: 100%;
  min-width: 0;
  padding: 0 2px 0 0;
  appearance: none;
  -webkit-appearance: none;
  border: 0;
  outline: 0;
  background: transparent;
  color: #e1eaf5;
  font: 600 10px/1.35 var(--font);
  cursor: pointer;
}
.language-select option {
  background: #141a25;
  color: #eef3fa;
}
.language-chevron {
  flex: 0 0 auto;
  margin: -5px 1px 0 0;
  color: #8194ac;
  font-size: 15px;
  line-height: 1;
  pointer-events: none;
}
@media (max-width: 600px) {
  .topbar-right { gap: 9px; }
  .language-select-wrap {
    min-width: 142px;
    min-height: 39px;
    gap: 7px;
    padding: 4px 8px;
    border-radius: 9px;
  }
  .language-icon {
    width: 26px;
    height: 26px;
    flex-basis: 26px;
  }
  .language-icon svg { width: 15px; height: 15px; }
  .language-eyebrow { font-size: 6px; }
  .language-select { font-size: 9px; }
}
@media (max-width: 360px) {
  .language-select-wrap { min-width: 126px; }
  .language-eyebrow { display: none; }
  .language-select-copy { justify-content: center; }
}
'@
        $css = $css.TrimEnd() + $languageCss + "`r`n"
    }

    # Save as UTF-8 without BOM for consistent static hosting.
    $utf8NoBom = [System.Text.UTF8Encoding]::new($false)
    [System.IO.File]::WriteAllText($indexPath, $html, $utf8NoBom)
    [System.IO.File]::WriteAllText($stylesPath, $css, $utf8NoBom)

    Write-Host ''
    Write-Host 'Patch language UI berhasil dipasang.' -ForegroundColor Green
    Write-Host 'Favicon diperbarui dan pemilih bahasa dirapikan.' -ForegroundColor Green
    Write-Host 'JavaScript terjemahan tidak diubah.' -ForegroundColor Green
    Write-Host "Backup: $backupDir" -ForegroundColor Cyan
} catch {
    Write-Warning 'Pemasangan patch gagal. Memulihkan file dari backup.'
    Copy-Item -LiteralPath (Join-Path $backupDir 'index.html') -Destination $indexPath -Force
    Copy-Item -LiteralPath (Join-Path $backupDir 'styles.css') -Destination $stylesPath -Force
    Write-Warning "Backup aman tersimpan di: $backupDir"
    throw
}
