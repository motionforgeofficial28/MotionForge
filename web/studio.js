(() => {
  const $ = (selector) => document.querySelector(selector);
  const apiBase = (window.MOTIONFORGE_CONFIG?.API_BASE_URL || '').replace(/\/$/, '');
  const motionForge = window.MotionForge;
  const HISTORY_KEY = 'motionforge-render-history-v1';
  const HIDDEN_HISTORY_KEY = 'motionforge-render-history-hidden-v1';
  const MAX_HISTORY = 30;

  if (!apiBase || !motionForge) return;

  function formatBytes(value) {
    const bytes = Number(value);
    if (!Number.isFinite(bytes) || bytes < 0) return '—';
    if (bytes < 1024) return bytes + ' B';
    const units = ['KB', 'MB', 'GB', 'TB'];
    let amount = bytes / 1024;
    let index = 0;
    while (amount >= 1024 && index < units.length - 1) {
      amount /= 1024;
      index += 1;
    }
    return amount.toFixed(1) + ' ' + units[index];
  }

  function formatClock(seconds) {
    const total = Math.max(0, Math.floor(Number(seconds) || 0));
    const hours = Math.floor(total / 3600);
    const minutes = Math.floor((total % 3600) / 60);
    const remainder = total % 60;
    return hours
      ? String(hours).padStart(2, '0') + ':' + String(minutes).padStart(2, '0') + ':' + String(remainder).padStart(2, '0')
      : String(minutes).padStart(2, '0') + ':' + String(remainder).padStart(2, '0');
  }

  function safeReadHistory() {
    try {
      const value = JSON.parse(localStorage.getItem(HISTORY_KEY) || '[]');
      return Array.isArray(value) ? value.filter((item) => item && typeof item.id === 'string').slice(0, MAX_HISTORY) : [];
    } catch (_) {
      return [];
    }
  }

  let historyItems = safeReadHistory();
  let hiddenHistoryIds = new Set();
  try {
    const hidden = JSON.parse(localStorage.getItem(HIDDEN_HISTORY_KEY) || '[]');
    if (Array.isArray(hidden)) hiddenHistoryIds = new Set(hidden.filter((id) => typeof id === 'string'));
  } catch (_) { hiddenHistoryIds = new Set(); }
  const logsLoaded = new Set();

  function persistHiddenHistory() {
    try { localStorage.setItem(HIDDEN_HISTORY_KEY, JSON.stringify([...hiddenHistoryIds].slice(-300))); } catch (_) {}
  }

  function persistHistory() {
    try {
      localStorage.setItem(HISTORY_KEY, JSON.stringify(historyItems.slice(0, MAX_HISTORY)));
    } catch (_) {
      motionForge.showToast('Browser storage is full; render history could not be saved.', true);
    }
  }

  function escapeHtml(value) {
    return String(value ?? '').replace(/[&<>"']/g, (char) => ({
      '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
    }[char]));
  }

  function displayDate(timestamp) {
    const seconds = Number(timestamp);
    if (!Number.isFinite(seconds) || seconds <= 0) return '—';
    return new Date(seconds * 1000).toLocaleString();
  }

  function renderHistory() {
    const host = $('#historyBody');
    if (!host) return;
    if (!historyItems.length) {
      host.innerHTML = '<div class="queue-empty">No render history yet. Submitted jobs will appear here.</div>';
      return;
    }

    host.innerHTML = historyItems.slice(0, MAX_HISTORY).map((item) => {
      const state = escapeHtml(item.status || 'unknown');
      const title = (item.is_preview ? 'Quick Preview · ' : '') + 'MotionForge-' + String(item.id).slice(0, 8);
      const settings = item.settings || {};
      const spec = [
        settings.resolution ? escapeHtml(settings.resolution) + 'p' : '',
        settings.fps ? escapeHtml(settings.fps) + ' FPS' : '',
        settings.duration ? escapeHtml(Number(settings.duration).toFixed(1)) + 's' : '',
      ].filter(Boolean).join(' · ');
      const error = item.error
        ? '<div class="history-error"><strong>Render error</strong><p>' + escapeHtml(item.error) + '</p><button type="button" class="history-copy-error" data-copy-error="' + escapeHtml(item.id) + '">Copy error</button></div>'
        : '';
      const cachedLogHtml = Array.isArray(item.logs) && item.logs.length
        ? item.logs.map((entry) => '<div class="history-log-line"><time>' + escapeHtml(displayDate(entry.created_at)) +
          '</time><strong>' + escapeHtml(entry.event_type) + '</strong><span>' + escapeHtml(entry.detail) + '</span></div>').join('')
        : '';
      const logs = '<details class="history-log-details" data-history-logs="' + escapeHtml(item.id) + '"><summary>View event log</summary><div class="history-log-content">' +
        (cachedLogHtml || 'Open to load event log.') + '</div></details>';
      const canDelete = ['done', 'failed', 'cancelled'].includes(item.status);
      const deleteButton = canDelete
        ? '<button type="button" class="history-delete-result" data-delete-history-result="' + escapeHtml(item.id) + '">Hapus</button>'
        : '';
      return '<article class="history-item">' +
        '<div class="history-item-head"><strong>' + escapeHtml(title) + '</strong><span class="history-item-actions"><span class="history-status status-' + state + '">' + state + '</span>' + deleteButton + '</span></div>' +
        '<div class="history-item-meta">' + escapeHtml(spec || 'Render settings unavailable') + '</div>' +
        '<div class="history-item-meta">Submitted: ' + escapeHtml(displayDate(item.created_at)) +
        (item.finished_at ? ' · Finished: ' + escapeHtml(displayDate(item.finished_at)) : '') + '</div>' +
        error + logs + '</article>';
    }).join('');

    host.querySelectorAll('[data-copy-error]').forEach((button) => {
      button.addEventListener('click', async () => {
        const item = historyItems.find((entry) => entry.id === button.dataset.copyError);
        if (!item?.error) return;
        try {
          await navigator.clipboard.writeText(item.error);
          motionForge.showToast('Error copied.');
        } catch (_) {
          motionForge.showToast('Clipboard access is unavailable.', true);
        }
      });
    });

    host.querySelectorAll('[data-history-logs]').forEach((details) => {
      details.addEventListener('toggle', async () => {
        if (!details.open) return;
        const id = details.dataset.historyLogs;
        const output = details.querySelector('.history-log-content');
        const cached = historyItems.find((item) => item.id === id);
        if (cached && Array.isArray(cached.logs)) return;
        if (logsLoaded.has(id)) return;
        logsLoaded.add(id);
        output.textContent = 'Loading log…';
        try {
          const result = await motionForge.apiRequest('/api/jobs/' + encodeURIComponent(id) + '/logs');
          const logs = Array.isArray(result.logs) ? result.logs : [];
          const target = historyItems.find((item) => item.id === id);
          if (target) {
            target.logs = logs;
            persistHistory();
          }
          output.innerHTML = logs.length
            ? logs.map((entry) => '<div class="history-log-line"><time>' + escapeHtml(displayDate(entry.created_at)) +
              '</time><strong>' + escapeHtml(entry.event_type) + '</strong><span>' + escapeHtml(entry.detail) + '</span></div>').join('')
            : '<div class="history-log-line">No event log recorded.</div>';
        } catch (error) {
          logsLoaded.delete(id);
          output.textContent = error.message || 'Log is no longer available. The local history summary is retained.';
        }
      });
    });

    host.querySelectorAll('[data-delete-history-result]').forEach((button) => {
      button.addEventListener('click', () => deleteHistoryResult(button.dataset.deleteHistoryResult, button));
    });
  }

  function removeHistoryResults(jobIds) {
    const ids = new Set(jobIds.map(String));
    ids.forEach((id) => hiddenHistoryIds.add(id));
    persistHiddenHistory();
    historyItems = historyItems.filter((item) => !ids.has(String(item.id)));
    ids.forEach((id) => logsLoaded.delete(id));
    persistHistory();
    renderHistory();
  }

  async function deleteHistoryResult(jobId, button = null) {
    if (!jobId || (button && button.disabled)) return;
    if (!window.confirm('Hapus hasil render ini saja? File render user lain tidak akan disentuh.')) return;
    if (button) button.disabled = true;
    try {
      const result = await motionForge.apiRequest('/api/jobs/' + encodeURIComponent(jobId) + '/result', { method: 'DELETE' });
      removeHistoryResults([jobId]);
      motionForge.forgetJobs([jobId]);
      motionForge.showToast(result?.pending
        ? 'Penghapusan render ini dijadwalkan.'
        : 'Hasil render ini berhasil dihapus.');
    } catch (error) {
      motionForge.showToast(error.message || 'Gagal menghapus hasil render.', true);
      if (button) button.disabled = false;
    }
  }

  function saveJobSnapshot(job) {
    if (hiddenHistoryIds.has(job.id)) return;
    const existing = historyItems.find((item) => item.id === job.id) || {};
    const updated = {
      ...existing,
      id: job.id,
      status: job.status || existing.status || 'unknown',
      progress: Number(job.progress ?? existing.progress ?? 0),
      created_at: Number(job.created_at || existing.created_at || 0),
      started_at: Number(job.started_at || existing.started_at || 0),
      finished_at: Number(job.finished_at || existing.finished_at || 0),
      error: job.error || existing.error || '',
      settings: job.settings || existing.settings || {},
      is_preview: Boolean(job.is_preview ?? existing.is_preview),
      priority: Number(job.priority ?? existing.priority ?? 0),
    };
    historyItems = [updated, ...historyItems.filter((item) => item.id !== job.id)]
      .sort((a, b) => Number(b.created_at || 0) - Number(a.created_at || 0))
      .slice(0, MAX_HISTORY);
    persistHistory();

    // Cache backend logs as soon as a job finishes, before download/expiry removes the job.
    if (['done', 'failed', 'cancelled'].includes(updated.status) &&
        !Array.isArray(updated.logs) && !logsLoaded.has(job.id)) {
      logsLoaded.add(job.id);
      motionForge.apiRequest('/api/jobs/' + encodeURIComponent(job.id) + '/logs')
        .then((result) => {
          const target = historyItems.find((item) => item.id === job.id);
          if (!target) return;
          target.logs = Array.isArray(result.logs) ? result.logs : [];
          persistHistory();
          renderHistory();
        })
        .catch(() => { logsLoaded.delete(job.id); });
    }
  }

  window.addEventListener('motionforge:jobs-rendered', (event) => {
    const jobs = event.detail?.jobs;
    if (!Array.isArray(jobs)) return;
    jobs.forEach(saveJobSnapshot);
    renderHistory();
  });

  $('#clearMyResultsBtn')?.addEventListener('click', async (event) => {
    const button = event.currentTarget;
    const ids = [...new Set(historyItems
      .filter((item) => ['done', 'failed', 'cancelled'].includes(item.status))
      .map((item) => String(item.id)))];
    if (!ids.length) {
      motionForge.showToast('Belum ada hasil render selesai di riwayat browser ini.');
      return;
    }
    if (!window.confirm('Hapus semua hasil render selesai yang tercatat di browser ini? Setiap file dihapus berdasarkan ID render masing-masing. Render user lain tidak disentuh dan render aktif tidak dibatalkan.')) return;
    button.disabled = true;
    const outcomes = new Array(ids.length);
    let cursor = 0;
    const workers = Array.from({ length: Math.min(4, ids.length) }, async () => {
      while (cursor < ids.length) {
        const index = cursor++;
        try {
          await motionForge.apiRequest('/api/jobs/' + encodeURIComponent(ids[index]) + '/result', { method: 'DELETE' });
          outcomes[index] = true;
        } catch (_) {
          outcomes[index] = false;
        }
      }
    });
    await Promise.all(workers);
    const removed = ids.filter((id, index) => outcomes[index]);
    const failed = ids.length - removed.length;
    removeHistoryResults(removed);
    motionForge.forgetJobs(removed);
    motionForge.showToast(removed.length + ' hasil render milik riwayat browser ini dihapus' +
      (failed ? '; ' + failed + ' gagal dihapus. Coba lagi.' : '. User lain tidak terpengaruh.') +
      ' File yang sedang diunduh akan dihapus setelah transfer selesai.');
    button.disabled = false;
  });

  window.addEventListener('motionforge:job-deleted', (event) => {
    const id = String(event.detail?.jobId || '');
    if (id) removeHistoryResults([id]);
  });

  window.addEventListener('motionforge:queue-cleared', (event) => {
    const ids = new Set((event.detail?.jobIds || []).map(String));
    if (!ids.size) return;
    const finishedAt = Date.now() / 1000;
    historyItems = historyItems.map((item) => ids.has(item.id) && item.status === 'queued'
      ? { ...item, status: 'cancelled', finished_at: finishedAt, error: '' }
      : item);
    persistHistory();
    renderHistory();
  });

  const presets = {
    youtube1080: { orientation: 'landscape', resolution: '1080', fps: '30' },
    youtube4k: { orientation: 'landscape', resolution: '2160', fps: '30' },
    shorts1080: { orientation: 'portrait', resolution: '1080', fps: '60' },
    shorts4k: { orientation: 'portrait', resolution: '2160', fps: '30' },
    cinema24: { orientation: 'landscape', resolution: '1080', fps: '24' },
    smooth60: { orientation: 'landscape', resolution: '1080', fps: '60' },
  };

  $('#renderPreset')?.addEventListener('change', (event) => {
    const preset = presets[event.target.value];
    if (!preset) return;
    document.querySelector('[data-orientation="' + preset.orientation + '"]')?.click();
    $('#resolutionSelect').value = preset.resolution;
    $('#fpsSelect').value = preset.fps;
    motionForge.showToast('Preset applied: ' + event.target.selectedOptions[0].textContent);
  });

  async function submitQuickPreview() {
    const button = $('#quickPreviewBtn');
    const html = $('#htmlCode')?.value.trim() || '';
    if (!html) {
      motionForge.showToast('Masukkan HTML terlebih dahulu.', true);
      return;
    }

    const token = motionForge.getTurnstileToken();
    if (motionForge.isTurnstileRequired() && !token) {
      motionForge.showToast('Selesaikan verifikasi anti-bot terlebih dahulu.', true);
      $('#turnstileContainer').hidden = false;
      return;
    }

    const settings = {
      orientation: document.querySelector('[data-orientation].active')?.dataset.orientation || 'landscape',
      resolution: $('#resolutionSelect').value,
      fps: Number($('#fpsSelect').value),
      duration: Number($('#durationInput').value) || 10,
      use_audio_duration: $('#followAudioBtn')?.classList.contains('selected') || false,
      video_fade_in: Math.max(0, Number($('#videoFadeIn').value) || 0),
      video_fade_out: Math.max(0, Number($('#videoFadeOut').value) || 0),
      audio_volume: Number($('#volumeRange').value) || 100,
      audio_fade_in: Math.max(0, Number($('#audioFadeIn').value) || 0),
      audio_fade_out: Math.max(0, Number($('#audioFadeOut').value) || 0),
    };

    const form = new FormData();
    form.append('html', html);
    form.append('settings', JSON.stringify(settings));
    form.append('preview_only', 'true');
    form.append('client_timezone', Intl.DateTimeFormat().resolvedOptions().timeZone || 'Asia/Jakarta');
    const audio = $('#soundtrackInput')?.files?.[0];
    if (audio) form.append('soundtrack', audio, audio.name);
    if (token) form.append('turnstile_token', token);

    const original = button.innerHTML;
    button.dataset.submitting = '1';
    button.disabled = true;
    button.innerHTML = '<span class="spinner"></span><span>Submitting quick preview…</span>';
    try {
      const job = await motionForge.apiRequest('/api/jobs', { method: 'POST', body: form });
      motionForge.trackJob(job);
      motionForge.showToast('Quick Preview masuk antrean (maks. 5 detik · 720p · 30 FPS).');
    } catch (error) {
      motionForge.showToast('Quick Preview gagal: ' + (error.message || 'Unknown error'), true);
    } finally {
      button.dataset.submitting = '0';
      button.disabled = false;
      button.innerHTML = original;
    }
  }

  $('#quickPreviewBtn')?.addEventListener('click', submitQuickPreview);

  function setMonitorOffline() {
    $('#monitorState').textContent = 'Worker offline';
    $('#monitorState').classList.add('offline');
    $('#quickPreviewBtn').disabled = true;
    $('#monitorActiveTitle').textContent = 'No active render';
    $('#monitorActiveMessage').textContent = 'Render worker heartbeat is unavailable.';
    $('#monitorActivePercent').textContent = '—';
    $('#monitorProgressFill').style.width = '0%';
  }

  async function refreshMonitor() {
    try {
      const monitor = await motionForge.apiRequest('/api/monitor');
      const online = Boolean(monitor.worker_online);
      $('#monitorState').textContent = online ? 'Worker online' : 'Worker offline';
      $('#monitorState').classList.toggle('offline', !online);
      $('#quickPreviewBtn').disabled = !online || $('#quickPreviewBtn').dataset.submitting === '1';
      const metrics = monitor.metrics || {};
      $('#monitorCpu').textContent = metrics.cpu_percent == null ? '—' : Number(metrics.cpu_percent).toFixed(1) + '%';
      $('#monitorCpuLimit').textContent = metrics.cpu_limit_cores ? metrics.cpu_limit_cores + ' vCPU limit' : 'Worker container';
      $('#monitorRam').textContent = metrics.memory_used_bytes == null ? '—' : formatBytes(metrics.memory_used_bytes);
      $('#monitorRamLimit').textContent = metrics.memory_limit_bytes ? 'of ' + formatBytes(metrics.memory_limit_bytes) : 'Worker memory';
      $('#monitorDisk').textContent = formatBytes(metrics.disk_free_bytes);
      const queue = monitor.queue || {};
      $('#monitorQueued').textContent = String(Number(queue.queued || 0));
      $('#monitorQueueMeta').textContent = (Number(queue.queued || 0) + Number(queue.cancelling || 0)) +
        ' waiting · ' + Number(queue.rendering || 0) + ' active';

      const active = monitor.active_job;
      if (!active) {
        $('#monitorActiveTitle').textContent = online ? 'Worker idle' : 'No active render';
        $('#monitorActiveMessage').textContent = online ? 'Waiting for the next job.' : 'Worker heartbeat is unavailable.';
        $('#monitorActivePercent').textContent = '—';
        $('#monitorProgressFill').style.width = '0%';
        $('#monitorElapsed').textContent = '—';
        return;
      }

      const progress = Math.max(0, Math.min(100, Number(active.progress) || 0));
      const elapsed = Number(active.elapsed_seconds) || 0;
      const remaining = progress > 0 ? Math.max(0, elapsed * (100 - progress) / progress) : null;
      $('#monitorActiveTitle').textContent = active.is_preview ? 'Quick Preview rendering' : 'Rendering active job';
      $('#monitorActiveMessage').textContent = active.message || 'Rendering…';
      $('#monitorActivePercent').textContent = Math.round(progress) + '%';
      $('#monitorProgressFill').style.width = progress + '%';
      $('#monitorElapsed').textContent = 'Elapsed ' + formatClock(elapsed) +
        (remaining == null ? '' : ' · Estimated remaining ' + formatClock(remaining));
    } catch (_) {
      setMonitorOffline();
    }
  }

  // This view only requests aggregate worker metrics and the current job's progress.
  refreshMonitor();
  window.setInterval(refreshMonitor, 2500);
  renderHistory();
})();