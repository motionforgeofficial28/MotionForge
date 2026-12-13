(() => {
  const $ = (selector) => document.querySelector(selector);
  const $$ = (selector) => Array.from(document.querySelectorAll(selector));
  const apiBase = (window.MOTIONFORGE_CONFIG?.API_BASE_URL || '').replace(/\/$/, '');
  const exampleHtml = `<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
  * { box-sizing: border-box; }
  html, body { margin: 0; width: 100%; height: 100%; }
  body {
    display: grid; place-items: center; overflow: hidden;
    color: #f5f7fb; font-family: Inter, Arial, sans-serif;
    background: radial-gradient(circle at 50% 42%, #283e52 0, #121e2c 48%, #0b111a 100%);
  }
  .scene { position: relative; width: 100%; height: 100%; display: grid; place-items: center; }
  .orbit { position: absolute; width: min(55vw, 440px); aspect-ratio: 1; border: 1px solid rgba(183,212,233,.18); border-radius: 50%; animation: rotate 12s linear infinite; }
  .orbit:before { content: ''; position: absolute; width: 13px; height: 13px; left: 11%; top: 19%; border-radius: 50%; background: #b7ef7b; box-shadow: 0 0 24px #b7ef7b; }
  .core { width: min(29vw, 220px); aspect-ratio: 1; display: grid; place-items: center; border-radius: 50%; background: linear-gradient(145deg, #b9f17d, #6f9e79 66%, #426e74); color: #142318; font-size: clamp(22px, 4vw, 42px); font-weight: 800; letter-spacing: -3px; box-shadow: 0 0 80px rgba(169,239,103,.2), inset 0 2px 12px rgba(255,255,255,.32); animation: breathe 3.5s ease-in-out infinite; }
  .copy { position: absolute; bottom: 11%; text-align: center; }
  .copy small { display: block; color: #a5b8c9; font-size: 10px; letter-spacing: 3px; margin-bottom: 9px; }
  .copy strong { font-size: clamp(18px, 3vw, 29px); letter-spacing: -1px; }
  @keyframes rotate { to { transform: rotate(360deg); } }
  @keyframes breathe { 0%,100% { transform: scale(.94); } 50% { transform: scale(1.04); } }
</style>
</head>
<body>
  <main class="scene">
    <div class="orbit"></div>
    <div class="core">MF.</div>
    <div class="copy"><small>MOTION / DESIGN / FRAME</small><strong>Make every frame matter.</strong></div>
  </main>
</body>
</html>`;

  function readStorage(key, fallback) {
    try { return window.localStorage.getItem(key) ?? fallback; } catch (_) { return fallback; }
  }
  function writeStorage(key, value) {
    try { window.localStorage.setItem(key, value); } catch (_) { /* Storage can be unavailable in private/opaque contexts. */ }
  }
  function removeStorage(key) {
    try { window.localStorage.removeItem(key); } catch (_) { /* Storage is optional. */ }
  }

  const translations = {
    en: {
      connecting: 'Checking availability', connected: 'Render engine available', disconnected: 'Render engine offline',
      workspaceLabel: 'HTML MOTION WORKSPACE', headline: 'Bring your HTML to life.',
      intro: 'Build in the browser, preview the motion, then render a downloadable MP4.',
      localRender: 'MP4 video creation', noInstall: 'No desktop app required',
      codeTitle: 'HTML source', codeSubtitle: 'Paste a complete HTML document or a fragment.',
      loadExample: 'Load example', editorHint: 'HTML · CSS · JavaScript', clientSideEditor: 'Lightweight browser editor',
      previewTitle: 'Preview', previewSubtitle: 'Check timing and layout before rendering.', landscape: 'Landscape', portrait: 'Portrait',
      previewEmptyTitle: 'Your canvas is ready', previewEmptyCopy: 'Add HTML, then press Start preview.', updatingPreview: 'Updating preview…',
      reducedPreview: 'Live preview · browser resolution', start: 'Start', stop: 'Stop', restart: 'Restart', refreshPreview: 'Refresh preview',
      renderSettings: 'Render settings', renderSettingsSubtitle: 'Define your MP4 output.', orientation: 'Orientation', outputFrame: 'OUTPUT FRAME',
      resolution: 'Resolution', frameRate: 'Frame rate', duration: 'Duration', seconds: 'SECONDS', followAudio: 'Follow soundtrack',
      durationHint: 'Choose a duration between 1 and 600 seconds.', soundtrack: 'Soundtrack', optional: 'OPTIONAL', uploadMp3: 'Upload MP3 file',
      uploadHint: 'MP3 only · maximum 30 MB', browse: 'Browse', volume: 'Volume', audioFadeIn: 'Audio fade in', audioFadeOut: 'Audio fade out',
      videoFade: 'Video fade', fadeAnimation: 'ANIMATION', fadeIn: 'Fade in', fadeOut: 'Fade out', renderMp4: 'Render MP4',
      renderNote: 'Estimated time adapts to your output settings.', renderQueue: 'Render queue', queueSubtitle: 'Jobs are processed in queue order.',
      queueEmpty: 'No active render jobs.', singleWorker: 'Sequential rendering', autoCleanup: 'Temporary files are automatically deleted after 24 hours', localStorageTitle: 'Temporary file storage', localStorageCopy: 'Your MP4 is available for repeated downloads for 24 hours, then automatically deleted.',
      securityNotice: 'Three.js 0.160.0, add-ons, and JetBrains Mono are supported; other external requests remain blocked.',
      footerNote: 'Made for motion on every screen.', line: 'line', lines: 'lines',
      queued: 'Queued', rendering: 'Rendering', done: 'Ready to download', uploadingLocal: 'Preparing your MP4…', expiredLocal: 'The 24-hour temporary storage period has ended.', failed: 'Render failed', downloaded: 'Downloaded · still available for 24 hours', deleteResult: 'Delete result', deleteConfirm: 'Delete this render result? This cannot be undone.', expiresIn: 'Available for', storageUnavailable: 'This MP4 is no longer available.',
      queuePosition: 'Queue position', renderProgress: 'Render progress', downloadMp4: 'Download MP4',
      emptyCode: 'Add your HTML code first.', badApi: 'Rendering is currently unavailable. Please try again later.',
      uploadFirst: 'Upload an MP3 soundtrack first.', fileTooLarge: 'The MP3 exceeds the 30 MB upload limit.',
      onlyMp3: 'Please choose an MP3 file.', previewError: 'Could not update the preview.',
      renderSubmitted: 'Your render has been added to the queue.', renderFailed: 'Could not submit this render.',
      serverConfigMissing: 'Rendering is currently unavailable. Please try again later.',
      antiBotMissing: 'Anti-bot verification is required. Configure the public and secret Turnstile keys.',
      needTurnstile: 'Complete the anti-bot verification first.', durationRange: 'Duration must be between 1 and 600 seconds.',
      cancelJob: 'Cancel render', cancelling: 'Cancelling…', cancelled: 'Cancelled',
      prioritize: '↑ Prioritise', lowerPriority: '↓ Lower priority', priorityNormal: 'Normal', priorityHigh: 'High priority', priorityLow: 'Low priority',
      previewJob: 'Quick Preview', changePriorityError: 'Could not change queue priority.',
      fadeRange: 'Fade durations together cannot exceed the video duration.', frameLimit: 'This FPS and duration combination exceeds the rendering limits.',
      refreshPage: 'Refresh the page to submit another job after downloading.',
      mp4Ready: 'Your MP4 is ready. Download it within 24 hours.',
      renderWaiting: 'Waiting for your render to start…', previewStopped: 'Preview paused',
      fileReadError: 'The soundtrack file could not be read.',
    },
    id: {
      connecting: 'Memeriksa ketersediaan', connected: 'Engine render tersedia', disconnected: 'Engine render sedang off',
      workspaceLabel: 'RUANG KERJA HTML MOTION', headline: 'Hidupkan HTML lu.',
      intro: 'Tulis di browser, cek animasinya, lalu render menjadi MP4 yang bisa diunduh.',
      localRender: 'Pembuatan video MP4', noInstall: 'Tanpa aplikasi desktop',
      codeTitle: 'Source HTML', codeSubtitle: 'Tempel dokumen HTML lengkap atau potongan kode.',
      loadExample: 'Muat contoh', editorHint: 'HTML · CSS · JavaScript', clientSideEditor: 'Editor browser yang ringan',
      previewTitle: 'Preview', previewSubtitle: 'Periksa timing dan layout sebelum render.', landscape: 'Landscape', portrait: 'Potrait',
      previewEmptyTitle: 'Canvas siap digunakan', previewEmptyCopy: 'Masukkan HTML, lalu tekan Mulai preview.', updatingPreview: 'Memperbarui preview…',
      reducedPreview: 'Preview langsung · resolusi browser', start: 'Mulai', stop: 'Stop', restart: 'Ulangi', refreshPreview: 'Refresh preview',
      renderSettings: 'Pengaturan render', renderSettingsSubtitle: 'Atur hasil akhir MP4.', orientation: 'Orientasi', outputFrame: 'FRAME OUTPUT',
      resolution: 'Resolusi', frameRate: 'Frame rate', duration: 'Durasi', seconds: 'DETIK', followAudio: 'Ikuti soundtrack',
      durationHint: 'Atur durasi antara 1 sampai 600 detik.', soundtrack: 'Soundtrack', optional: 'OPSIONAL', uploadMp3: 'Upload file MP3',
      uploadHint: 'Hanya MP3 · maksimum 30 MB', browse: 'Pilih file', volume: 'Volume', audioFadeIn: 'Fade in audio', audioFadeOut: 'Fade out audio',
      videoFade: 'Fade video', fadeAnimation: 'ANIMASI', fadeIn: 'Fade in', fadeOut: 'Fade out', renderMp4: 'Render MP4',
      renderNote: 'Estimasi waktu disesuaikan dengan pengaturan video.', renderQueue: 'Antrean render', queueSubtitle: 'Job diproses sesuai urutan antrean.',
      queueEmpty: 'Belum ada render aktif.', singleWorker: 'Pemrosesan berurutan', autoCleanup: 'File sementara dihapus otomatis setelah 24 jam', localStorageTitle: 'Penyimpanan file sementara', localStorageCopy: 'MP4 bisa diunduh berulang kali selama 24 jam, lalu dihapus otomatis.',
      securityNotice: 'Three.js 0.160.0, add-ons, dan JetBrains Mono didukung; permintaan eksternal lainnya tetap diblokir.',
      footerNote: 'Dibuat untuk motion di setiap layar.', line: 'baris', lines: 'baris',
      queued: 'Dalam antrean', rendering: 'Sedang render', done: 'Siap diunduh', uploadingLocal: 'Menyiapkan MP4…', expiredLocal: 'Masa penyimpanan sementara 24 jam sudah berakhir.', failed: 'Render gagal', downloaded: 'Sudah diunduh · tetap tersedia selama 24 jam', deleteResult: 'Hapus hasil', deleteConfirm: 'Hapus hasil render ini? Tindakan ini tidak bisa dibatalkan.', expiresIn: 'Tersedia selama', storageUnavailable: 'File MP4 ini sudah tidak tersedia.',
      queuePosition: 'Posisi antrean', renderProgress: 'Progres render', downloadMp4: 'Download MP4',
      emptyCode: 'Masukkan kode HTML terlebih dahulu.', badApi: 'Layanan render sedang tidak tersedia. Silakan coba lagi nanti.',
      uploadFirst: 'Upload soundtrack MP3 terlebih dahulu.', fileTooLarge: 'File MP3 melebihi batas upload 30 MB.',
      onlyMp3: 'Pilih file berformat MP3.', previewError: 'Preview gagal diperbarui.',
      renderSubmitted: 'Render berhasil dimasukkan ke antrean.', renderFailed: 'Render gagal dikirim.',
      serverConfigMissing: 'Layanan render sedang tidak tersedia. Silakan coba lagi nanti.',
      antiBotMissing: 'Verifikasi anti-bot wajib aktif. Atur public key dan secret key Turnstile.',
      needTurnstile: 'Selesaikan verifikasi anti-bot terlebih dahulu.', durationRange: 'Durasi harus antara 1 sampai 600 detik.',
      cancelJob: 'Batalkan render', cancelling: 'Membatalkan…', cancelled: 'Dibatalkan',
      prioritize: '↑ Prioritaskan', lowerPriority: '↓ Turunkan prioritas', priorityNormal: 'Normal', priorityHigh: 'Prioritas tinggi', priorityLow: 'Prioritas rendah',
      previewJob: 'Quick Preview', changePriorityError: 'Gagal mengubah prioritas antrean.',
      fadeRange: 'Total durasi fade tidak boleh melebihi durasi video.',
      frameLimit: 'Kombinasi FPS dan durasi melewati batas render.',
      refreshPage: 'Refresh halaman untuk mengirim job lain setelah download.',
      mp4Ready: 'MP4 sudah siap. Download dalam waktu 24 jam.',
      renderWaiting: 'Menunggu giliran render…', previewStopped: 'Preview dijeda',
      fileReadError: 'File soundtrack tidak bisa dibaca.',
    }
  };

  let language = readStorage('motionforge-language', 'id');
  let selectedAudio = null;
  let audioObjectUrl = null;
  let audioDuration = null;
  let useAudioDuration = false;
  let previewReady = false;
  let previewPlaying = false;
  let previewAnimationFrame = null;
  let previewElapsed = 0;
  let previewLastTick = 0;
  let previewStartTime = 0;
  let previewAspect = 'landscape';
  let renderOrientation = 'landscape';
  let turnstileToken = '';
  let turnstileWidgetId = null;
  let serverConfig = null;
  function readTrackedJobs() {
    let ids = [];
    try {
      const parsed = JSON.parse(readStorage('motionforge-job-ids', '[]'));
      if (Array.isArray(parsed)) ids = parsed.filter((id) => typeof id === 'string' && /^[a-f0-9]{32}$/i.test(id));
    } catch (_) { ids = []; }
    const legacyId = readStorage('motionforge-current-job', '');
    if (legacyId && /^[a-f0-9]{32}$/i.test(legacyId) && !ids.includes(legacyId)) ids.push(legacyId);
    return [...new Set(ids)];
  }
  let trackedJobIds = readTrackedJobs();
  let currentJobId = trackedJobIds.length ? trackedJobIds[trackedJobIds.length - 1] : '';
  let cachedJobs = [];
  const notifiedJobStates = new Set();
  let toastTimer = null;
  let pollTimer = null;
  const liveRenderStates = new Map();
  let liveRenderTimer = null;

  const t = (key) => translations[language]?.[key] || translations.en[key] || key;
  const formatBytes = (bytes) => {
    if (!Number.isFinite(bytes)) return '';
    if (bytes < 1024) return `${bytes} B`;
    if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
    return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
  };
  const showToast = (message, error = false) => {
    const toast = $('#toast');
    toast.textContent = message;
    toast.classList.toggle('error', error);
    toast.classList.add('visible');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => toast.classList.remove('visible'), 3400);
  };
  const setServerStatus = (kind, text) => {
    $('#serverDot').className = `status-dot ${kind}`;
    $('#serverStatus').textContent = text;
  };
  const apiUrl = (path) => `${apiBase}${path}`;
  const JOB_TOKENS_STORAGE_KEY = 'motionforge-job-access-tokens';
  function readJobTokens() {
    try {
      const parsed = JSON.parse(readStorage(JOB_TOKENS_STORAGE_KEY, '{}'));
      return parsed && typeof parsed === 'object' && !Array.isArray(parsed) ? parsed : {};
    } catch (_) { return {}; }
  }
  let jobAccessTokens = readJobTokens();
  function persistJobTokens() {
    const entries = Object.entries(jobAccessTokens).slice(-300);
    jobAccessTokens = Object.fromEntries(entries);
    writeStorage(JOB_TOKENS_STORAGE_KEY, JSON.stringify(jobAccessTokens));
  }
  function rememberJobCredential(job) {
    if (!job || !job.id || typeof job.access_token !== 'string' || !job.access_token) return;
    jobAccessTokens[job.id] = job.access_token;
    delete job.access_token;
    persistJobTokens();
  }
  function forgetJobCredential(jobId) {
    delete jobAccessTokens[jobId];
    persistJobTokens();
  }
  function jobHeaders(jobId, headers = {}) {
    const result = { ...headers };
    const token = jobAccessTokens[jobId];
    if (token) result['X-MotionForge-Job-Token'] = token;
    return result;
  }
  const apiRequest = async (path, options = {}) => {
    const response = await fetch(apiUrl(path), options);
    const contentType = response.headers.get('content-type') || '';
    const payload = contentType.includes('application/json') ? await response.json() : null;
    if (!response.ok) {
      const error = new Error(payload?.detail || `HTTP ${response.status}`);
      error.status = response.status;
      throw error;
    }
    return payload;
  };
  const jobRequest = (jobId, path, options = {}) => apiRequest(path, {
    ...options,
    headers: jobHeaders(jobId, options.headers || {}),
  });

  function applyLanguage() {
    document.documentElement.lang = language === 'id' ? 'id' : 'en';
    $('#languageSelect').value = language;
    $$('[data-i18n]').forEach((element) => {
      const key = element.dataset.i18n;
      if (translations[language][key]) element.textContent = translations[language][key];
    });
    updateLineCounter();
    renderQueueCards(cachedJobs);
  }

  function updateLineCounter() {
    const code = $('#htmlCode').value;
    const count = code ? code.split('\n').length : 1;
    $('#lineGutter').textContent = Array.from({ length: count }, (_, index) => index + 1).join('\n');
    $('#lineCount').textContent = `${count} ${count === 1 ? t('line') : t('lines')}`;
    $('#codeSize').textContent = formatBytes(new TextEncoder().encode(code).length);
    $('#dirtyMark').classList.toggle('visible', $('#htmlCode').dataset.saved !== code);
    const gutter = $('#lineGutter');
    gutter.scrollTop = $('#htmlCode').scrollTop;
  }

  function wrappedPreviewDocument(source) {
    // MOTIONFORGE_PREVIEW_CSP_V1: the submitted document stays inside the sandboxed preview.
    const cspMeta = `<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline' https://cdn.jsdelivr.net/npm/three@0.160.0/; style-src 'unsafe-inline' https://fonts.googleapis.com; img-src data: blob:; font-src data: blob: https://fonts.gstatic.com; media-src data: blob:; connect-src 'none'; frame-src 'none'; child-src 'none'; object-src 'none'; worker-src 'none'; manifest-src 'none'; base-uri 'none'; form-action 'none';">`;
    const headTag = /<head\b[^>]*>/i;
    const htmlTag = /<html\b[^>]*>/i;
    if (headTag.test(source)) source = source.replace(headTag, (match) => match + cspMeta);
    else if (htmlTag.test(source)) source = source.replace(htmlTag, (match) => match + '<head>' + cspMeta + '</head>');
    else source = cspMeta + source;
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
      (() => {
        const setMotion = (action) => {
          if (typeof window.__motionForgePreviewControl === 'function') {
            try { window.__motionForgePreviewControl(action); } catch (_) {}
          }
          document.getAnimations({subtree:true}).forEach((animation) => {
            try { action === 'play' ? animation.play() : animation.pause(); } catch (_) {}
          });
        };
        addEventListener('message', (event) => {
          if (event.source !== parent || !event.data || event.data.motionforge !== true) return;
          if (event.data.action === 'play') setMotion('play');
          if (event.data.action === 'pause') setMotion('pause');
        });
        addEventListener('load', () => setMotion('pause'));
        // Links remain inert in the preview. Forms and frames are blocked by CSP and iframe sandbox.
        document.addEventListener('click', (event) => {
          const link = event.target && event.target.closest ? event.target.closest('a[href]') : null;
          if (link) event.preventDefault();
        }, true);
        setTimeout(() => setMotion('pause'), 0);
      })();
    <\/script>`;
    const style = '<style>html,body{width:100%;height:100%;margin:0;overflow:hidden}body{min-width:0;min-height:0}</style>';
    if (/<\/body\s*>/i.test(source)) {
      return source.replace(/<\/body\s*>/i, `${style}${controller}</body>`);
    }
    return `${source}\n${style}${controller}`;
  }

  function getMotionForgeClearProfile(source) {
    const isClear = /window\.MF\s*=\s*\(\(\)\s*=>/.test(source) &&
      /function\s+buildCameraX\s*\(/.test(source) &&
      /MF\.H\.renderFrame/.test(source) &&
      /<script\b[^>]*type=["']module["']/i.test(source);
    if (!isClear) return null;
    const patterns = [
      /\bconst\s+META\s*=\s*\{[\s\S]{0,12000}?(?:dur|"dur"|'dur')\s*:\s*(\d+(?:\.\d+)?)/,
      /\bconst\s+LIRIK_TERKUNCI\s*=\s*\[[\s\S]{0,30000}?\bmeta\s*:\s*\{[\s\S]{0,4000}?(?:dur|"dur"|'dur')\s*:\s*(\d+(?:\.\d+)?)/,
    ];
    let match = null;
    for (const pattern of patterns) {
      match = source.match(pattern);
      if (match) break;
    }
    return { duration: match ? Number(match[1]) : NaN };
  }

  function sendPreviewCommand(action) {
    if (previewReady && $('#previewFrame').contentWindow) {
      $('#previewFrame').contentWindow.postMessage({ motionforge: true, action }, '*');
    }
  }

  function stopPreview(preserveTime = true) {
    previewPlaying = false;
    if (previewAnimationFrame) cancelAnimationFrame(previewAnimationFrame);
    previewAnimationFrame = null;
    if ($('#previewAudio').src) $('#previewAudio').pause();
    sendPreviewCommand('pause');
    $('#previewPlayBtn').disabled = false;
    $('#previewStopBtn').disabled = true;
    if (!preserveTime) previewElapsed = 0;
    updatePreviewClock(previewElapsed);
  }

  function updatePreviewClock(seconds) {
    const total = Math.max(0, Math.floor(seconds));
    $('#previewClock').textContent = `${String(Math.floor(total / 60)).padStart(2, '0')}:${String(total % 60).padStart(2, '0')}`;
  }

  function refreshPreview() {
    const code = $('#htmlCode').value.trim();
    const clearProfile = getMotionForgeClearProfile(code);
    if (clearProfile && Number.isFinite(clearProfile.duration) && clearProfile.duration > 0 && clearProfile.duration <= 600) {
      $('#durationInput').value = clearProfile.duration.toFixed(2);
      setPreviewAspect('portrait');
    }
    if (!code) {
      showToast(t('emptyCode'), true);
      return Promise.resolve(false);
    }
    stopPreview(false);
    previewReady = false;
    $('#previewLoading').hidden = false;
    $('#previewPlaceholder').hidden = true;
    const frame = $('#previewFrame');
    frame.hidden = false;
    if (selectedAudio && $('#previewAudio').src) {
      try { $('#previewAudio').currentTime = 0; } catch (_) {}
    }
    return new Promise((resolve) => {
      frame.onload = () => {
        previewReady = true;
        $('#previewLoading').hidden = true;
        sendPreviewCommand('pause');
        $('#htmlCode').dataset.saved = $('#htmlCode').value;
        updateLineCounter();
        resolve(true);
      };
      frame.srcdoc = wrappedPreviewDocument(code);
    });
  }

  function previewTick(now) {
    if (!previewPlaying) return;
    if (!previewLastTick) previewLastTick = now;
    previewElapsed += Math.max(0, (now - previewLastTick) / 1000);
    const elapsed = previewElapsed;
    const audio = $('#previewAudio');
    previewLastTick = now;
    const targetDuration = Math.max(1, Number($('#durationInput').value) || 10);
    const fadeIn = Math.max(0, Number($('#audioFadeIn').value) || 0);
    const fadeOut = Math.max(0, Number($('#audioFadeOut').value) || 0);
    if (selectedAudio && audio.src) {
      const base = Number($('#volumeRange').value) / 100;
      const inFactor = fadeIn > 0 ? Math.min(1, elapsed / fadeIn) : 1;
      const outStart = Math.max(0, targetDuration - fadeOut);
      const outFactor = fadeOut > 0 && elapsed >= outStart ? Math.max(0, (targetDuration - elapsed) / fadeOut) : 1;
      audio.volume = Math.max(0, Math.min(1, base * inFactor * outFactor));
    }
    updatePreviewClock(elapsed);
    if (elapsed >= targetDuration) {
      stopPreview(false);
      return;
    }
    previewAnimationFrame = requestAnimationFrame(previewTick);
  }

  async function startPreview() {
    if (previewPlaying) return;
    if (!previewReady || $('#previewFrame').hidden) {
      const loaded = await refreshPreview();
      if (!loaded) return;
    }
    previewPlaying = true;
    previewLastTick = 0;
    $('#previewPlayBtn').disabled = true;
    $('#previewStopBtn').disabled = false;
    sendPreviewCommand('play');
    if (selectedAudio && audioObjectUrl) {
      const audio = $('#previewAudio');
      audio.loop = true;
      audio.volume = Number($('#volumeRange').value) / 100;
      if (Number.isFinite(audio.duration) && audio.duration > 0) {
        audio.currentTime = previewElapsed % audio.duration;
      }
      try {
        await audio.play();
      } catch (_) {
        showToast(t('fileReadError'), true);
        stopPreview();
        return;
      }
    }
    previewAnimationFrame = requestAnimationFrame(previewTick);
  }

  async function restartPreview() {
    stopPreview(false);
    const loaded = await refreshPreview();
    if (!loaded) return;
    if (selectedAudio && audioObjectUrl) $('#previewAudio').currentTime = 0;
    updatePreviewClock(0);
    await startPreview();
  }

  function setPreviewAspect(aspect) {
    previewAspect = aspect;
    $('#previewStage').classList.toggle('portrait', aspect === 'portrait');
    $('#previewStage').classList.toggle('landscape', aspect === 'landscape');
    $$('[data-preview-aspect]').forEach((button) => {
      const active = button.dataset.previewAspect === aspect;
      button.classList.toggle('active', active);
      button.setAttribute('aria-pressed', String(active));
    });
  }

  function setRenderOrientation(orientation) {
    renderOrientation = orientation;
    $$('[data-orientation]').forEach((button) => {
      const active = button.dataset.orientation === orientation;
      button.classList.toggle('active', active);
      button.setAttribute('aria-pressed', String(active));
    });
  }

  function setAudioFile(file) {
    if (!file) return;
    if (!file.name.toLowerCase().endsWith('.mp3')) {
      showToast(t('onlyMp3'), true);
      $('#soundtrackInput').value = '';
      return;
    }
    if (file.size > 30 * 1024 * 1024) {
      showToast(t('fileTooLarge'), true);
      $('#soundtrackInput').value = '';
      return;
    }
    selectedAudio = file;
    audioDuration = null;
    useAudioDuration = false;
    if (audioObjectUrl) URL.revokeObjectURL(audioObjectUrl);
    audioObjectUrl = URL.createObjectURL(file);
    const audio = $('#previewAudio');
    audio.pause();
    audio.src = audioObjectUrl;
    audio.load();
    audio.onloadedmetadata = () => {
      if (Number.isFinite(audio.duration)) {
        audioDuration = audio.duration;
        $('#followAudioBtn').disabled = false;
      }
    };
    $('#audioFileName').textContent = file.name;
    $('#audioFileSize').textContent = formatBytes(file.size);
    $('#audioFileRow').hidden = false;
    $('#uploadZone').hidden = true;
    $('#audioControls').hidden = false;
    $('#followAudioBtn').disabled = true;
    updateLineCounter();
  }

  function removeAudio() {
    stopPreview();
    selectedAudio = null;
    audioDuration = null;
    useAudioDuration = false;
    $('#soundtrackInput').value = '';
    $('#previewAudio').pause();
    $('#previewAudio').removeAttribute('src');
    $('#previewAudio').load();
    if (audioObjectUrl) URL.revokeObjectURL(audioObjectUrl);
    audioObjectUrl = null;
    $('#audioFileRow').hidden = true;
    $('#uploadZone').hidden = false;
    $('#audioControls').hidden = true;
    $('#followAudioBtn').disabled = true;
    $('#followAudioBtn').classList.remove('selected');
  }

  function followSoundtrackDuration() {
    if (!selectedAudio || !audioDuration) {
      showToast(t('uploadFirst'), true);
      return;
    }
    useAudioDuration = true;
    $('#durationInput').value = audioDuration.toFixed(1);
    $('#followAudioBtn').classList.add('selected');
    $('#followAudioBtn').innerHTML = '<span>✓</span><span>' + (language === 'id' ? 'Mengikuti audio' : 'Following audio') + '</span>';
    validateSettings(false);
  }

  function validateSettings(showMessage = true) {
    const duration = Number($('#durationInput').value);
    const fps = Number($('#fpsSelect').value);
    const maxDuration = serverConfig?.max_duration_seconds || 600;
    const videoFadeIn = Math.max(0, Number($('#videoFadeIn').value) || 0);
    const videoFadeOut = Math.max(0, Number($('#videoFadeOut').value) || 0);
    const audioFadeIn = Math.max(0, Number($('#audioFadeIn').value) || 0);
    const audioFadeOut = Math.max(0, Number($('#audioFadeOut').value) || 0);
    let message = '';
    if (!(duration >= 1 && duration <= maxDuration)) message = t('durationRange').replace('600', String(maxDuration));
    else if (videoFadeIn + videoFadeOut > duration || audioFadeIn + audioFadeOut > duration) message = t('fadeRange');
    $('#durationHint').textContent = message || t('durationHint').replace('600', String(maxDuration));
    $('#durationHint').classList.toggle('validation-error', Boolean(message));
    if (showMessage && message) showToast(message, true);
    return !message;
  }

  function persistTrackedJobs() {
    writeStorage('motionforge-job-ids', JSON.stringify(trackedJobIds));
    if (currentJobId) writeStorage('motionforge-current-job', currentJobId);
    else removeStorage('motionforge-current-job');
  }

  function formatRenderClock(seconds) {
    const total = Math.max(0, Math.ceil(Number(seconds) || 0));
    const hours = Math.floor(total / 3600);
    const minutes = Math.floor((total % 3600) / 60);
    const remainder = total % 60;
    const mm = String(minutes).padStart(2, '0');
    const ss = String(remainder).padStart(2, '0');
    return hours > 0 ? String(hours).padStart(2, '0') + ':' + mm + ':' + ss : mm + ':' + ss;
  }

  function observeRenderProgress(job) {
    const id = String(job.id || '');
    if (!id) return null;

    const now = Date.now();
    const progress = Math.max(0, Math.min(100, Number(job.progress) || 0));
    const startedAt = Number(job.started_at || job.created_at || 0);
    const estimatedTotal = Math.max(15, Number(job.estimated_total_seconds) || 60);
    let state = liveRenderStates.get(id);

    if (!state) {
      state = { startedAt, estimatedTotal, lastProgress: -1, samples: [], deadline: null };
      liveRenderStates.set(id, state);
    }

    if (startedAt > 0) state.startedAt = startedAt;
    state.estimatedTotal = estimatedTotal;

    if (state.lastProgress < 0) {
      state.samples.push({ at: now, progress });
      state.lastProgress = progress;
      state.deadline = now + Math.max(5, estimatedTotal * (1 - progress / 100)) * 1000;
      return state;
    }

    if (progress > state.lastProgress + 0.01) {
      state.samples.push({ at: now, progress });
      state.samples = state.samples.filter((sample) => now - sample.at <= 25000).slice(-12);

      // After a few real progress samples, use observed speed instead of only the initial estimate.
      const oldestUseful = state.samples.find((sample) =>
        now - sample.at >= 5000 && progress - sample.progress >= 1.5
      );

      if (oldestUseful && progress >= 8) {
        const elapsed = (now - oldestUseful.at) / 1000;
        const rate = (progress - oldestUseful.progress) / Math.max(1, elapsed);
        if (Number.isFinite(rate) && rate > 0.015) {
          const measuredRemaining = Math.max(5, (100 - progress) / rate);
          const cap = Math.max(180, estimatedTotal * 4);
          const adjustedRemaining = Math.min(measuredRemaining, cap);
          const previousRemaining = state.deadline
            ? Math.max(0, (state.deadline - now) / 1000)
            : adjustedRemaining;
          const blendedRemaining = previousRemaining > 0
            ? previousRemaining * 0.35 + adjustedRemaining * 0.65
            : adjustedRemaining;
          state.deadline = now + blendedRemaining * 1000;
        }
      }

      state.lastProgress = progress;
    }

    return state;
  }

  function updateLiveRenderTimes() {
    const elements = document.querySelectorAll('[data-live-job-id]');
    const now = Date.now();
    const idLanguage = language === 'id';

    elements.forEach((element) => {
      const state = liveRenderStates.get(element.dataset.liveJobId);
      if (!state) return;

      const elapsed = Math.max(0, (now - state.startedAt * 1000) / 1000);
      let remaining = state.deadline ? Math.ceil((state.deadline - now) / 1000) : null;
      if (remaining !== null && remaining <= 0) {
        state.extensions = (state.extensions || 0) + 60;
        state.deadline = now + 60000;
        remaining = 60;
      }
      if (remaining !== null && remaining > 0) {
        element.textContent = (idLanguage ? 'Berjalan ' : 'Elapsed ') +
          formatRenderClock(elapsed) + (state.extensions
            ? (idLanguage ? ' · Estimasi diperpanjang · Sisa ~' : ' · ETA extended · Left ~')
            : (idLanguage ? ' · Sisa ~' : ' · Left ~')) +
          formatRenderClock(remaining);
        element.classList.remove('job-live-overdue');
      } else {
        element.textContent = (idLanguage ? 'Berjalan ' : 'Elapsed ') +
          formatRenderClock(elapsed) + (idLanguage
            ? ' · Melebihi estimasi, masih diproses'
            : ' · Taking longer than estimated');
        element.classList.add('job-live-overdue');
      }
    });
  }

  function formatExpiryRemaining(expiresAt) {
    const seconds = Math.max(0, Math.floor(Number(expiresAt) - Date.now() / 1000));
    if (!Number.isFinite(seconds) || seconds <= 0) return '0m';
    const hours = Math.floor(seconds / 3600);
    const minutes = Math.floor((seconds % 3600) / 60);
    return hours > 0 ? `${hours}h ${minutes}m` : `${Math.max(1, minutes)}m`;
  }

  function renderQueueCards(jobs = []) {
    const body = $('#queueBody');
    cachedJobs = jobs;
    if (!jobs.length) {
      body.innerHTML = '<div class="queue-empty"><span class="queue-empty-icon">≋</span><span>' +
        t('queueEmpty') + '</span></div>';
      updateLiveRenderTimes();
      window.dispatchEvent(new CustomEvent('motionforge:jobs-rendered', { detail: { jobs: [] } }));
      return;
    }

    body.innerHTML = jobs.map((job) => {
      const statusText = job.status === 'cancelling' ? t('cancelling')
        : job.status === 'cancelled' ? t('cancelled') : t(job.status);
      const statusClass = ['failed', 'cancelled'].includes(job.status) ? 'failed' : '';
      let meta = job.message || t('renderWaiting');
      if (job.status === 'queued') meta = t('queuePosition') + ': ' + (job.queue_position || 1);
      if (job.status === 'rendering') meta = Math.round(Number(job.progress) || 0) + '% · ' + (job.message || t('renderProgress'));
      if (job.status === 'done') meta = job.storage_expired ? t('expiredLocal') : (job.storage_ready ? t('mp4Ready') + ' · ' + t('expiresIn') + ' ' + formatExpiryRemaining(job.expires_at) : t('storageUnavailable'));

      const progress = Number(job.progress) || 0;
      const error = job.status === 'failed'
        ? '<div class="job-error">' + escapeHtml(job.error || t('renderFailed')) + '</div>'
        : '';
      const download = job.status === 'done' && job.storage_ready
        ? '<button class="download-button" type="button" data-download-id="' + escapeHtml(job.id) + '">↓ &nbsp; ' + t('downloadMp4') + '</button>'
        : '';
      const deleteResult = ['done', 'failed', 'cancelled'].includes(job.status)
        ? '<button class="job-delete-button" type="button" data-delete-result-id="' + escapeHtml(job.id) + '">× &nbsp; ' + t('deleteResult') + '</button>'
        : '';
      const resultActions = (download || deleteResult)
        ? '<div class="job-result-actions">' + download + deleteResult + '</div>' : '';
      const cancel = ['queued', 'rendering', 'cancelling'].includes(job.status)
        ? '<button class="cancel-job-button" type="button" data-cancel-id="' + escapeHtml(job.id) +
          '" aria-label="' + t('cancelJob') + '" title="' + t('cancelJob') + '"' +
          (job.status === 'cancelling' ? ' disabled' : '') + '>×</button>'
        : '';
      const priorityControl = job.status === 'queued'
        ? '<div class="queue-priority-actions">' +
          (Number(job.priority) > 0
            ? '<span class="priority-state">' + t('priorityHigh') + '</span><button type="button" data-priority-id="' + escapeHtml(job.id) + '" data-priority-value="0">' + t('priorityNormal') + '</button>'
            : Number(job.priority) < 0
              ? '<span class="priority-state">' + t('priorityLow') + '</span><button type="button" data-priority-id="' + escapeHtml(job.id) + '" data-priority-value="0">' + t('priorityNormal') + '</button>'
              : '<button type="button" data-priority-id="' + escapeHtml(job.id) + '" data-priority-value="1">' + t('prioritize') + '</button><button type="button" data-priority-id="' + escapeHtml(job.id) + '" data-priority-value="-1">' + t('lowerPriority') + '</button>') +
          '</div>'
        : '';

      let liveTime = '';
      if (job.status === 'rendering') {
        observeRenderProgress(job);
        liveTime = '<div class="job-live-time" data-live-job-id="' + escapeHtml(job.id) + '"></div>';
      } else if (job.status === 'done' && Number(job.started_at) > 0 && Number(job.finished_at) >= Number(job.started_at)) {
        const actualSeconds = Number(job.finished_at) - Number(job.started_at);
        liveTime = '<div class="job-live-time job-live-finished">' +
          (language === 'id' ? 'Waktu render aktual: ' : 'Actual render time: ') +
          formatRenderClock(actualSeconds) + '</div>';
        liveRenderStates.delete(String(job.id));
      } else if (job.status === 'failed') {
        liveRenderStates.delete(String(job.id));
      }

      return '<div class="job-card" data-job-card-id="' + escapeHtml(job.id) + '">' +
        '<div class="job-card-top"><span class="job-name">' + (job.is_preview ? escapeHtml(t('previewJob')) + ' · ' : '') + 'MotionForge-' + escapeHtml(String(job.id).slice(0, 8)) +
        '.mp4</span><span class="job-card-actions"><span class="job-status ' + statusClass + '">' + escapeHtml(statusText) +
        '</span>' + cancel + '</span></div>' +
        '<div class="job-meta">' + escapeHtml(meta) + '</div>' + priorityControl + liveTime +
        '<div class="progress-track"><div class="progress-fill" style="width:' +
        Math.max(0, Math.min(100, progress)) + '%"></div></div>' + error + resultActions + '</div>';
    }).join('');

    body.querySelectorAll('[data-download-id]').forEach((button) => {
      button.addEventListener('click', () => downloadJob(button.dataset.downloadId, button));
    });
    body.querySelectorAll('[data-delete-result-id]').forEach((button) => {
      button.addEventListener('click', () => deleteJobResult(button.dataset.deleteResultId, button));
    });
    body.querySelectorAll('[data-cancel-id]').forEach((button) => {
      button.addEventListener('click', () => cancelJob(button.dataset.cancelId, button));
    });
    body.querySelectorAll('[data-priority-id]').forEach((button) => {
      button.addEventListener('click', () => updateJobPriority(
        button.dataset.priorityId, Number(button.dataset.priorityValue), button
      ));
    });
    window.dispatchEvent(new CustomEvent('motionforge:jobs-rendered', { detail: { jobs } }));

    if (!liveRenderTimer) liveRenderTimer = window.setInterval(updateLiveRenderTimes, 1000);
    updateLiveRenderTimes();
  }

  function escapeHtml(value) {
    return String(value).replace(/[&<>"']/g, (char) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[char]));
  }

  function estimateCurrentRenderSeconds(secondsPerWorkUnit = null) {
    const clearProfile = getMotionForgeClearProfile($('#htmlCode').value.trim());
    const duration = clearProfile ? clearProfile.duration : Math.max(1, Number($('#durationInput').value) || 10);
    const fps = clearProfile ? 60 : Math.max(15, Math.min(120, Number($('#fpsSelect').value) || 30));
    const resolution = clearProfile ? 1080 : Number($('#resolutionSelect').value) || 1080;
    const workload = Math.max(1, Math.ceil(duration * fps) * (resolution / 720) ** 2);
    if (Number.isFinite(secondsPerWorkUnit) && secondsPerWorkUnit > 0) {
      return Math.max(1, workload * secondsPerWorkUnit);
    }
    return Math.max(15, 8 + workload * 0.10);
  }

  function renderEstimateLabel(renderSeconds, queueSeconds) {
    const renderText = formatRenderClock(renderSeconds);
    const queueText = formatRenderClock(queueSeconds);
    $('#renderEstimate').textContent = language === 'id' ? `Perkiraan waktu render: ${renderText}` : `Estimated render time: ${renderText}`;
    $('#queueEstimate').textContent = language === 'id' ? `Perkiraan waktu antrean: ${queueText}` : `Estimated queue time: ${queueText}`;
  }

  async function updateRenderEstimate(queueData = null) {
    try {
      const queue = queueData || (apiBase && !apiBase.includes('REPLACE-WITH') ? await apiRequest('/api/queue') : null);
      const renderSeconds = estimateCurrentRenderSeconds(Number(queue?.estimated_seconds_per_work_unit));
      renderEstimateLabel(renderSeconds, Number(queue?.estimated_queue_seconds) || 0);
    } catch (_) {
      renderEstimateLabel(estimateCurrentRenderSeconds(), 0);
    }
  }

  async function refreshQueueCount() {
    if (!apiBase || apiBase.includes('REPLACE-WITH')) return;
    try {
      const queue = await apiRequest('/api/queue');
      $('#queueCount').textContent = String((queue.queued || 0) + (queue.rendering || 0));
      await updateRenderEstimate(queue);
    } catch (_) { /* Keep the last known queue count visible. */ }
  }

  async function pollTrackedJobs() {
    if (!trackedJobIds.length || !apiBase || apiBase.includes('REPLACE-WITH')) {
      renderQueueCards([]);
      await refreshQueueCount();
      return;
    }
    const results = await Promise.all(trackedJobIds.map(async (id) => {
      try {
        const job = await jobRequest(id, `/api/jobs/${encodeURIComponent(id)}`);
        if (job.status === 'failed' || (job.status === 'done' && job.storage_ready !== false)) {
          const notificationKey = `${id}:${job.status}`;
          if (!notifiedJobStates.has(notificationKey)) {
            notifiedJobStates.add(notificationKey);
            showToast(job.status === 'done' ? t('mp4Ready') : (job.error || t('renderFailed')), job.status === 'failed');
          }
        }
        return { id, job };
      } catch (error) {
        if (error.status === 404 || error.message.includes('404')) return { id, gone: true };
        return { id, error: true };
      }
    }));
    const goneIds = new Set(results.filter((item) => item.gone).map((item) => item.id));
    trackedJobIds = trackedJobIds.filter((id) => !goneIds.has(id));
    goneIds.forEach(forgetJobCredential);
    currentJobId = trackedJobIds.length ? trackedJobIds[trackedJobIds.length - 1] : '';
    persistTrackedJobs();
    const validJobs = results.filter((item) => item.job).map((item) => item.job);
    renderQueueCards(validJobs);
    await refreshQueueCount();
  }

  async function cancelJob(jobId, button = null) {
    if (!jobId || (button && button.disabled)) return;
    if (button) button.disabled = true;
    try {
      await jobRequest(jobId, '/api/jobs/' + encodeURIComponent(jobId), { method: 'DELETE' });
      showToast(language === 'id' ? 'Permintaan pembatalan render dikirim.' : 'Render cancellation requested.');
      await pollTrackedJobs();
    } catch (error) {
      showToast(error.message || t('cancelJob'), true);
      if (button) button.disabled = false;
    }
  }

  async function updateJobPriority(jobId, priority, button = null) {
    if (!jobId || ![-1, 0, 1].includes(priority)) return;
    if (button) button.disabled = true;
    try {
      await jobRequest(jobId, '/api/jobs/' + encodeURIComponent(jobId) + '/priority', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ priority }),
      });
      showToast(language === 'id' ? 'Prioritas antrean diperbarui.' : 'Queue priority updated.');
      await pollTrackedJobs();
    } catch (error) {
      showToast(error.message || t('changePriorityError'), true);
      if (button) button.disabled = false;
    }
  }

  async function downloadJob(jobId, button = null) {
    if (!jobId || (button && button.disabled)) return;
    if (button) button.disabled = true;
    let writable = null;
    try {
      const filename = `MotionForge-${String(jobId).slice(0, 8)}.mp4`;
      // Prefer a streaming save on browsers that support the File System Access API.
      // The fallback uses a Blob for browsers without a save-file picker.
      let saveHandle = null;
      if (typeof window.showSaveFilePicker === 'function') {
        saveHandle = await window.showSaveFilePicker({
          suggestedName: filename,
          types: [{ description: 'MP4 video', accept: { 'video/mp4': ['.mp4'] } }],
        });
        writable = await saveHandle.createWritable();
      }
      const response = await fetch(apiUrl(`/api/jobs/${encodeURIComponent(jobId)}/download`), {
        headers: jobHeaders(jobId),
      });
      if (!response.ok) {
        let detail = `HTTP ${response.status}`;
        try { detail = (await response.json()).detail || detail; } catch (_) {}
        const error = new Error(detail);
        error.status = response.status;
        throw error;
      }
      if (writable && response.body) {
        const reader = response.body.getReader();
        try {
          while (true) {
            const { done, value } = await reader.read();
            if (done) break;
            await writable.write(value);
          }
          await writable.close();
          writable = null;
        } finally {
          reader.releaseLock();
        }
      } else {
        const blob = await response.blob();
        const objectUrl = URL.createObjectURL(blob);
        const anchor = document.createElement('a');
        anchor.href = objectUrl;
        anchor.download = filename;
        document.body.appendChild(anchor);
        anchor.click();
        anchor.remove();
        window.setTimeout(() => URL.revokeObjectURL(objectUrl), 60_000);
      }
      showToast(language === 'id'
        ? 'Download selesai dimulai. File tetap tersedia sampai masa 24 jam berakhir.'
        : 'Download started. The file remains available until its 24-hour expiry.');
    } catch (error) {
      if (writable) {
        try { await writable.abort(); } catch (_) {}
      }
      if (error?.name === 'AbortError') return;
      showToast(error.message || t('storageUnavailable'), true);
    } finally {
      if (button) button.disabled = false;
      setTimeout(() => pollTrackedJobs(), 1200);
    }
  }


  async function deleteJobResult(jobId, button = null) {
    if (!jobId || (button && button.disabled)) return;
    const confirmed = window.confirm(t('deleteConfirm'));
    if (!confirmed) return;
    if (button) button.disabled = true;
    try {
      await jobRequest(jobId, `/api/jobs/${encodeURIComponent(jobId)}/result`, { method: 'DELETE' });
      trackedJobIds = trackedJobIds.filter((id) => id !== jobId);
      forgetJobCredential(jobId);
      currentJobId = trackedJobIds.length ? trackedJobIds[trackedJobIds.length - 1] : '';
      persistTrackedJobs();
      cachedJobs = cachedJobs.filter((job) => job.id !== jobId);
      renderQueueCards(cachedJobs);
      showToast(language === 'id' ? 'Hasil render berhasil dihapus.' : 'Render result deleted.');
      await pollTrackedJobs();
    } catch (error) {
      showToast(error.message || t('storageUnavailable'), true);
      if (button) button.disabled = false;
    }
  }


  async function submitRender() {
    if (!apiBase || apiBase.includes('REPLACE-WITH')) {
      showToast(t('badApi'), true);
      return;
    }
    const html = $('#htmlCode').value.trim();
    if (!html) {
      showToast(t('emptyCode'), true);
      return;
    }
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
    if (serverConfig?.turnstile_required && !turnstileToken) {
      showToast(t('needTurnstile'), true);
      $('#turnstileContainer').hidden = false;
      return;
    }

    const duration = Number($('#durationInput').value);
    const settings = {
      orientation: renderOrientation,
      resolution: $('#resolutionSelect').value,
      fps: Number($('#fpsSelect').value),
      duration,
      use_audio_duration: useAudioDuration,
      video_fade_in: Math.max(0, Number($('#videoFadeIn').value) || 0),
      video_fade_out: Math.max(0, Number($('#videoFadeOut').value) || 0),
      audio_volume: Number($('#volumeRange').value),
      audio_fade_in: Math.max(0, Number($('#audioFadeIn').value) || 0),
      audio_fade_out: Math.max(0, Number($('#audioFadeOut').value) || 0),
    };
    const form = new FormData();
    form.append('html', html);
    form.append('settings', JSON.stringify(settings));
    form.append('client_timezone', Intl.DateTimeFormat().resolvedOptions().timeZone || 'Asia/Jakarta');
    if (selectedAudio && !clearProfile) form.append('soundtrack', selectedAudio, selectedAudio.name);
    if (turnstileToken) form.append('turnstile_token', turnstileToken);
    $('#renderBtn').disabled = true;
    $('#renderBtn').innerHTML = '<span class="spinner"></span><span>' + (language === 'id' ? 'Mengirim job…' : 'Submitting job…') + '</span>';
    try {
      const job = await apiRequest('/api/jobs', { method: 'POST', body: form });
      rememberJobCredential(job);
      currentJobId = job.id;
      if (!trackedJobIds.includes(job.id)) trackedJobIds.push(job.id);
      persistTrackedJobs();
      cachedJobs = [...cachedJobs, job];
      renderQueueCards(cachedJobs);
      showToast(t('renderSubmitted'));
      if (window.turnstile && turnstileWidgetId !== null) {
        window.turnstile.reset(turnstileWidgetId);
        turnstileToken = '';
      }
      await refreshQueueCount();
      if (pollTimer) clearInterval(pollTimer);
      pollTimer = setInterval(pollTrackedJobs, 2200);
    } catch (error) {
      showToast(`${t('renderFailed')}: ${error.message}`, true);
      if (window.turnstile && turnstileWidgetId !== null) {
        window.turnstile.reset(turnstileWidgetId);
        turnstileToken = '';
      }
    } finally {
      $('#renderBtn').disabled = false;
      $('#renderBtn').innerHTML = '<span class="render-button-mark">◈</span><span data-i18n="renderMp4">' + t('renderMp4') + '</span><span class="render-arrow">→</span>';
    }
  }

  function loadTurnstile(siteKey) {
    if (!siteKey || !serverConfig?.turnstile_required) return;
    $('#turnstileContainer').hidden = false;
    const script = document.createElement('script');
    script.src = 'https://challenges.cloudflare.com/turnstile/v0/api.js?onload=motionForgeTurnstileReady&render=explicit';
    script.async = true;
    script.defer = true;
    window.motionForgeTurnstileReady = () => {
      turnstileWidgetId = window.turnstile.render('#turnstileContainer', {
        sitekey: siteKey,
        theme: 'dark',
        callback: (token) => { turnstileToken = token; },
        'expired-callback': () => { turnstileToken = ''; },
        'error-callback': () => { turnstileToken = ''; showToast(t('antiBotMissing'), true); },
      });
    };
    document.head.appendChild(script);
  }

  async function connectServer() {
    if (!apiBase || apiBase.includes('REPLACE-WITH')) {
      setServerStatus('offline', t('disconnected'));
      $('#renderBtn').disabled = true;
      return;
    }
    try {
      const [health, config] = await Promise.all([apiRequest('/api/health'), apiRequest('/api/config')]);
      if (!health.ok) throw new Error('API unhealthy');
      serverConfig = config;
      setServerStatus('online', t('connected'));
      $('#durationInput').max = String(config.max_duration_seconds || 600);
      validateSettings(false);
      if (config.turnstile_required) {
        if (config.turnstile_site_key) loadTurnstile(config.turnstile_site_key);
        else showToast(t('antiBotMissing'), true);
      }
      if (trackedJobIds.length) {
        await pollTrackedJobs();
        pollTimer = setInterval(pollTrackedJobs, 2500);
      }
      setInterval(refreshQueueCount, 5000);
    } catch (error) {
      setServerStatus('offline', t('disconnected'));
      $('#renderBtn').disabled = true;
    }
  }

  // Interface events
  $('#languageSelect').addEventListener('change', (event) => {
    language = event.target.value;
    writeStorage('motionforge-language', language);
    applyLanguage();
  });
  $('#htmlCode').addEventListener('input', updateLineCounter);
  $('#htmlCode').addEventListener('scroll', () => { $('#lineGutter').scrollTop = $('#htmlCode').scrollTop; });
  $('#htmlCode').addEventListener('keydown', (event) => {
    if (event.key !== 'Tab') return;
    event.preventDefault();
    const editor = event.currentTarget;
    const start = editor.selectionStart;
    const end = editor.selectionEnd;
    editor.setRangeText('  ', start, end, 'end');
    editor.dispatchEvent(new Event('input', { bubbles: true }));
  });
  $('#loadExampleBtn').addEventListener('click', () => {
    $('#htmlCode').value = exampleHtml;
    updateLineCounter();
    refreshPreview();
  });
  $('#clearCodeBtn').addEventListener('click', () => {
    $('#htmlCode').value = '';
    $('#htmlCode').dataset.saved = '';
    stopPreview(false);
    $('#previewFrame').hidden = true;
    $('#previewPlaceholder').hidden = false;
    updateLineCounter();
  });
  $('#refreshPreviewBtn').addEventListener('click', refreshPreview);
  $('#previewPlayBtn').addEventListener('click', startPreview);
  $('#previewStopBtn').addEventListener('click', () => stopPreview(true));
  $('#previewRestartBtn').addEventListener('click', restartPreview);
  $$('[data-preview-aspect]').forEach((button) => button.addEventListener('click', () => setPreviewAspect(button.dataset.previewAspect)));
  $$('[data-orientation]').forEach((button) => button.addEventListener('click', () => setRenderOrientation(button.dataset.orientation)));
  $('#soundtrackInput').addEventListener('change', (event) => setAudioFile(event.target.files?.[0]));
  $('#removeAudioBtn').addEventListener('click', removeAudio);
  $('#followAudioBtn').addEventListener('click', followSoundtrackDuration);
  $('#durationInput').addEventListener('input', () => {
    useAudioDuration = false;
    $('#followAudioBtn').classList.remove('selected');
    $('#followAudioBtn').innerHTML = '<span>↗</span><span>' + t('followAudio') + '</span>';
    validateSettings(false);
    updateRenderEstimate();
  });
  ['fpsSelect','resolutionSelect','videoFadeIn','videoFadeOut','audioFadeIn','audioFadeOut'].forEach((id) => $('#' + id)?.addEventListener('input', () => {
    validateSettings(false);
    updateRenderEstimate();
  }));
  $('#volumeRange').addEventListener('input', (event) => {
    $('#volumeValue').value = `${event.target.value}%`;
    $('#previewAudio').volume = Number(event.target.value) / 100;
  });
  $('#renderBtn').addEventListener('click', submitRender);
  $('#uploadZone').addEventListener('dragover', (event) => { event.preventDefault(); $('#uploadZone').classList.add('dragover'); });
  $('#uploadZone').addEventListener('dragleave', () => $('#uploadZone').classList.remove('dragover'));
  $('#uploadZone').addEventListener('drop', (event) => {
    event.preventDefault();
    $('#uploadZone').classList.remove('dragover');
    setAudioFile(event.dataTransfer.files?.[0]);
  });

  window.MotionForge = {
    apiRequest,
    jobRequest,
    showToast,
    getTurnstileToken: () => turnstileToken,
    isTurnstileRequired: () => Boolean(serverConfig?.turnstile_required),
    getLanguage: () => language,
    isMotionForgeClearDocument: (source) => Boolean(getMotionForgeClearProfile(source)),
    trackJob(job) {
      if (!job || !job.id) return;
      rememberJobCredential(job);
      currentJobId = job.id;
      if (!trackedJobIds.includes(job.id)) trackedJobIds.push(job.id);
      persistTrackedJobs();
      cachedJobs = [...cachedJobs.filter((item) => item.id !== job.id), job];
      renderQueueCards(cachedJobs);
      if (pollTimer) clearInterval(pollTimer);
      pollTimer = setInterval(pollTrackedJobs, 2200);
      pollTrackedJobs();
    },
  };

  $('#yearNow').textContent = new Date().getFullYear();
  $('#fpsSelect').innerHTML = Array.from({ length: 106 }, (_, index) => {
    const fps = index + 15;
    return `<option value="${fps}">${fps} FPS</option>`;
  }).join('');
  $('#fpsSelect').value = '30';
  $('#htmlCode').value = exampleHtml;
  $('#htmlCode').dataset.saved = exampleHtml;
  updateLineCounter();
  applyLanguage();
  setPreviewAspect(previewAspect);
  setRenderOrientation(renderOrientation);
  connectServer();
})();
