/* MotionForge public release UX: availability, offline handling and time estimate. */
(() => {
  'use strict';

  const $ = (selector) => document.querySelector(selector);
  const config = window.MOTIONFORGE_CONFIG || {};
  const apiBase = String(config.API_BASE_URL || '').replace(/\/+$/, '');
  const HEALTH_INTERVAL_MS = 5000;
  const HEALTH_TIMEOUT_MS = 3500;
  let engineOnline = false;
  let healthCheckRunning = false;

  const isIndonesian = () => ($('#languageSelect')?.value || document.documentElement.lang || 'id').toLowerCase().startsWith('id');

  function addStyles() {
    if ($('#mf-public-release-styles')) return;
    const style = document.createElement('style');
    style.id = 'mf-public-release-styles';
    style.textContent = `
      .mf-render-estimate{margin-top:12px;padding:12px 13px;border:1px solid #2e3d50;border-radius:8px;background:linear-gradient(135deg,rgba(139,169,255,.09),rgba(169,239,103,.045));display:flex;flex-direction:column;gap:5px}
      .mf-render-estimate-label{font-size:8px;letter-spacing:1.25px;text-transform:uppercase;color:#91a4bb;font-weight:700}
      .mf-render-estimate-value{font-size:19px;line-height:1.2;color:#d9edc6;font-weight:750;letter-spacing:-.45px;font-variant-numeric:tabular-nums}
      .mf-render-estimate-note{font-size:8px;line-height:1.5;color:#8293a8}
      .mf-engine-offline{margin-top:10px;padding:10px 12px;border:1px solid rgba(255,124,131,.35);border-radius:7px;background:rgba(90,29,38,.24);color:#ffb7bc;font-size:9px;line-height:1.5}
      .mf-engine-offline[hidden]{display:none!important}
      #renderBtn:disabled{opacity:.42;cursor:not-allowed}
      @media(prefers-reduced-motion:no-preference){.mf-render-estimate{transition:border-color .2s ease,background .2s ease}}
    `;
    document.head.appendChild(style);
  }

  function installPublicElements() {
    const note = $('.render-note');
    if (!note || !note.parentElement) return;

    if (!$('#mfRenderEstimate')) {
      const estimate = document.createElement('div');
      estimate.id = 'mfRenderEstimate';
      estimate.className = 'mf-render-estimate';
      estimate.setAttribute('aria-live', 'polite');
      estimate.innerHTML = `
        <span class="mf-render-estimate-label" id="mfEstimateLabel"></span>
        <strong class="mf-render-estimate-value" id="mfEstimateValue">—</strong>
        <span class="mf-render-estimate-note" id="mfEstimateNote"></span>
      `;
      note.insertAdjacentElement('afterend', estimate);
    }

    if (!$('#mfEngineOffline')) {
      const warning = document.createElement('div');
      warning.id = 'mfEngineOffline';
      warning.className = 'mf-engine-offline';
      warning.setAttribute('role', 'status');
      warning.setAttribute('aria-live', 'polite');
      warning.hidden = true;
      note.parentElement.appendChild(warning);
    }
  }

  function refreshLanguageCopy() {
    const id = isIndonesian();
    const localRender = $('[data-i18n="localRender"]');
    const renderNote = $('[data-i18n="renderNote"]');
    const securityNotice = $('[data-i18n="securityNotice"]');
    const singleWorker = $('[data-i18n="singleWorker"]');
    const queueSubtitle = $('[data-i18n="queueSubtitle"]');

    if (localRender) localRender.textContent = id ? 'Pembuatan video MP4' : 'MP4 video creation';
    if (renderNote) renderNote.textContent = id ? 'Estimasi waktu disesuaikan dengan pengaturan video.' : 'Estimated time adapts to your video settings.';
    if (securityNotice) securityNotice.textContent = id
      ? 'Permintaan jaringan eksternal dari HTML yang dikirim diblokir selama proses render. Sematkan aset langsung di HTML.'
      : 'External network requests from submitted HTML are blocked during rendering. Embed assets directly in your HTML.';
    if (singleWorker) singleWorker.textContent = id ? 'Pemrosesan berurutan' : 'Sequential rendering';
    if (queueSubtitle) queueSubtitle.textContent = id ? 'Job diproses sesuai urutan antrean.' : 'Jobs are processed in queue order.';

    const estimateLabel = $('#mfEstimateLabel');
    const estimateNote = $('#mfEstimateNote');
    if (estimateLabel) estimateLabel.textContent = id ? 'PERKIRAAN WAKTU RENDER' : 'ESTIMATED RENDER TIME';
    if (estimateNote) estimateNote.textContent = id
      ? 'Perkiraan untuk satu video. Waktu aktual dapat berubah sesuai kompleksitas HTML dan beban layanan; waktu tunggu antrean belum termasuk.'
      : 'Estimate for one video. Actual time varies with HTML complexity and service load; queue wait is not included.';

    const offline = $('#mfEngineOffline');
    if (offline) offline.textContent = id
      ? 'Engine render sedang off. Silakan coba lagi nanti.'
      : 'Render engine is currently offline. Please try again later.';

    const status = $('#serverStatus');
    if (status) status.textContent = engineOnline
      ? (id ? 'Engine render tersedia' : 'Render engine available')
      : (id ? 'Engine render sedang off' : 'Render engine offline');
  }

  function setEngineState(online) {
    engineOnline = Boolean(online);
    const dot = $('#serverDot');
    const status = $('#serverStatus');
    const button = $('#renderBtn');
    const warning = $('#mfEngineOffline');
    const id = isIndonesian();

    if (dot) dot.className = `status-dot ${engineOnline ? 'online' : 'offline'}`;
    if (status) status.textContent = engineOnline
      ? (id ? 'Engine render tersedia' : 'Render engine available')
      : (id ? 'Engine render sedang off' : 'Render engine offline');

    if (button) {
      if (!engineOnline) {
        button.disabled = true;
        button.dataset.mfOffline = 'true';
        button.setAttribute('aria-disabled', 'true');
      } else if (button.dataset.mfOffline === 'true') {
        delete button.dataset.mfOffline;
        button.removeAttribute('aria-disabled');
        // Do not interrupt an upload already in progress.
        if (!button.querySelector('.spinner')) button.disabled = false;
      }
    }

    if (warning) warning.hidden = engineOnline;
  }

  async function checkEngine() {
    if (healthCheckRunning) return;
    healthCheckRunning = true;
    if (!apiBase) {
      setEngineState(false);
      healthCheckRunning = false;
      return;
    }

    const controller = new AbortController();
    const timeout = window.setTimeout(() => controller.abort(), HEALTH_TIMEOUT_MS);
    try {
      const response = await fetch(`${apiBase}/api/health`, {
        method: 'GET',
        cache: 'no-store',
        headers: { Accept: 'application/json' },
        signal: controller.signal,
      });
      if (!response.ok) throw new Error('Render engine unavailable');
      const data = await response.json();
      setEngineState(data?.ok === true && data?.render_ready !== false);
    } catch (_) {
      setEngineState(false);
    } finally {
      window.clearTimeout(timeout);
      healthCheckRunning = false;
    }
  }

  function formatDuration(seconds) {
    const id = isIndonesian();
    const safeSeconds = Math.max(5, Math.ceil(seconds / 5) * 5);
    if (safeSeconds < 60) return `${safeSeconds} ${id ? 'detik' : 'sec'}`;
    const totalMinutes = Math.ceil(safeSeconds / 60);
    if (totalMinutes < 60) return `${totalMinutes} ${id ? 'menit' : 'min'}`;
    const hours = Math.floor(totalMinutes / 60);
    const minutes = totalMinutes % 60;
    return minutes
      ? `${hours} ${id ? 'jam' : 'hr'} ${minutes} ${id ? 'menit' : 'min'}`
      : `${hours} ${id ? 'jam' : 'hr'}`;
  }

  function updateEstimate() {
    const value = $('#mfEstimateValue');
    if (!value) return;

    const duration = Math.max(1, Number($('#durationInput')?.value) || 10);
    const fps = Math.max(15, Number($('#fpsSelect')?.value) || 30);
    const resolution = Math.max(480, Number($('#resolutionSelect')?.value) || 1080);
    const scale = (resolution * resolution) / (720 * 720);
    const totalFrames = duration * fps;

    // Heuristic: roughly 0.10 s per 720p/30fps-equivalent frame, plus startup overhead.
    // Display a broad range rather than promising a precise completion time.
    const nominalSeconds = 8 + (totalFrames * scale * 0.10);
    const lowerSeconds = Math.max(10, nominalSeconds * 0.65);
    const upperSeconds = Math.max(lowerSeconds + 10, nominalSeconds * 1.7);
    value.textContent = `${formatDuration(lowerSeconds)} – ${formatDuration(upperSeconds)}`;
  }

  function start() {
    addStyles();
    installPublicElements();
    refreshLanguageCopy();
    updateEstimate();

    // Start in the safe state; the first successful health check unlocks rendering.
    setEngineState(false);
    checkEngine();
    window.setInterval(checkEngine, HEALTH_INTERVAL_MS);

    $('#languageSelect')?.addEventListener('change', () => {
      window.setTimeout(() => {
        refreshLanguageCopy();
        updateEstimate();
      }, 0);
    });

    ['input', 'change'].forEach((eventName) => {
      document.addEventListener(eventName, (event) => {
        if (event.target?.matches?.('#durationInput, #fpsSelect, #resolutionSelect')) updateEstimate();
      }, true);
    });
    $('#followAudioBtn')?.addEventListener('click', () => window.setTimeout(updateEstimate, 250));

    // Extra guard against a click during the short interval before the next health poll.
    document.addEventListener('click', (event) => {
      const button = event.target?.closest?.('#renderBtn');
      if (button && !engineOnline) {
        event.preventDefault();
        event.stopPropagation();
        event.stopImmediatePropagation();
      }
    }, true);
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', start, { once: true });
  } else {
    start();
  }
})();
