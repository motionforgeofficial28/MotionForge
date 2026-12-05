
(() => {
  "use strict";

  // =====================================================
  // MOTIONFORGE 2.2
  // =====================================================

  const $ = id => document.getElementById(id);

  const source = $("htmlSource");
  const frame = $("previewFrame");
  const stage = $("previewStage");
  const previewMusic = $("previewMusic");

  let previewWindow = null;

  let musicUrl = null;

  let previewPlaying = false;
  let previewPosition = 0;

  let previewBasePosition = 0;
  let previewStartedAt = 0;

  let previewRAF = 0;
  let previewAudioToken = 0;

  let previewAudioContext = null;
  let previewMusicSource = null;
  let previewMusicGain = null;

  let renderAudioContext = null;
  let renderMusicSource = null;

  let ffmpeg = null;
  let ffmpegLoading = null;

  let recording = false;

  const sleep = ms =>
    new Promise(resolve => setTimeout(resolve, ms));

  // =====================================================
  // DEFAULT EXAMPLE
  // =====================================================

  const example = `<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">

<style>
* {
  box-sizing: border-box;
}

html, body {
  margin: 0;
  min-height: 100%;
}

body {
  min-height: 100vh;
  display: grid;
  place-items: center;
  overflow: hidden;

  background: #101722;
  color: #f6f7f2;
  font-family: Arial, sans-serif;
}

.scene {
  text-align: center;
  padding: 5vw;
}

.orb {
  width: clamp(100px, 20vw, 210px);
  height: clamp(100px, 20vw, 210px);

  margin: 0 auto 30px;
  border-radius: 50%;

  background:
    radial-gradient(
      circle at 32% 28%,
      #f3ffd1,
      #a4d94d 35%,
      #456a2c 72%,
      #192719
    );

  box-shadow: 0 0 90px #a4d94d55;

  animation: float 3s ease-in-out infinite;
}

.eyebrow {
  font-size: 11px;
  letter-spacing: 5px;
  color: #b7d58a;
  text-transform: uppercase;
}

h1 {
  font-size: clamp(38px, 8vw, 90px);
  letter-spacing: -.07em;
  margin: 12px 0;
  font-weight: 800;
}

p {
  color: #aeb8c6;
  font-size: clamp(12px, 2vw, 17px);
  letter-spacing: .12em;
}

.line {
  height: 2px;
  width: 80px;
  background: #c4f36b;
  margin: 25px auto;

  animation: grow 2s ease-in-out infinite alternate;
}

@keyframes float {
  50% {
    transform: translateY(-18px) rotate(8deg);
  }
}

@keyframes grow {
  to {
    width: 180px;
    opacity: .4;
  }
}
</style>
</head>

<body>
<main class="scene">
  <div class="orb"></div>

  <div class="eyebrow">
    A little motion study
  </div>

  <h1>MAKE IT<br>MOVE.</h1>

  <div class="line"></div>

  <p>
    DESIGNED IN HTML · CAPTURED WITH MOTIONFORGE
  </p>
</main>
</body>
</html>`;

  source.value = example;

  // =====================================================
  // TIME HELPERS
  // =====================================================

  function formatTime(seconds) {
    const total = Math.max(
      0,
      Math.floor(Number(seconds) || 0)
    );

    const minutes = Math.floor(total / 60);
    const remaining = total % 60;

    return (
      String(minutes).padStart(2, "0") +
      ":" +
      String(remaining).padStart(2, "0")
    );
  }

  function getPreviewDuration() {
    return Number($("duration").value);
  }

  function getCurrentPreviewTime() {
    if (!previewPlaying) {
      return previewPosition;
    }

    const elapsed =
      (performance.now() - previewStartedAt) / 1000;

    return Math.min(
      getPreviewDuration(),
      previewBasePosition + elapsed
    );
  }

  // =====================================================
  // OUTPUT DIMENSIONS
  // =====================================================

  function evenDimension(value) {
    return Math.max(
      2,
      Math.round(value / 2) * 2
    );
  }

  function getOutputDimensions() {
    const resolution = Number(
      $("resolution").value
    );

    const portrait =
      $("orientation").value === "portrait";

    if (portrait) {
      return {
        width: evenDimension(resolution * 9 / 16),
        height: evenDimension(resolution)
      };
    }

    return {
      width: evenDimension(resolution * 16 / 9),
      height: evenDimension(resolution)
    };
  }

  function updateOutputInfo() {
    const dimensions = getOutputDimensions();

    $("resolutionHint").textContent =
      `${dimensions.width} × ${dimensions.height}`;

    $("previewSize").textContent =
      `${dimensions.width} × ${dimensions.height}`;
  }

  // =====================================================
  // INJECT PREVIEW CONTROLLER
  // =====================================================

  function buildControlledHtml(html) {
    const controller = `
<script>
(() => {
  "use strict";

  const host = window.parent !== window
    ? window.parent
    : window.opener;

  function controlAnimations(action, seconds) {
    const milliseconds = Math.max(
      0,
      Number(seconds || 0) * 1000
    );

    document.getAnimations({subtree: true}).forEach(animation => {
      try {
        if (action === "play") {
          animation.pause();
          animation.currentTime = milliseconds;
          animation.play();
        }

        else if (action === "pause" || action === "seek") {
          animation.pause();
          animation.currentTime = milliseconds;
        }

        else if (action === "restart") {
          animation.pause();
          animation.currentTime = 0;
          animation.play();
        }
      } catch (error) {
        console.debug("MotionForge animation:", error);
      }
    });

    document.querySelectorAll("video, audio").forEach(media => {
      try {
        if (action === "play") {
          media.currentTime = Math.min(
            milliseconds / 1000,
            Number.isFinite(media.duration)
              ? media.duration
              : milliseconds / 1000
          );

          media.play().catch(() => {});
        }

        else if (
          action === "pause" ||
          action === "seek"
        ) {
          media.pause();

          if (Number.isFinite(media.duration)) {
            media.currentTime = Math.min(
              milliseconds / 1000,
              media.duration
            );
          }
        }

        else if (action === "restart") {
          media.currentTime = 0;
          media.play().catch(() => {});
        }
      } catch (_) {}
    });
  }

  function pauseInitialAnimations() {
    document.getAnimations({subtree: true}).forEach(animation => {
      try {
        animation.pause();
        animation.currentTime = 0;
      } catch (_) {}
    });

    document.querySelectorAll("video, audio").forEach(media => {
      media.pause();

      try {
        media.currentTime = 0;
      } catch (_) {}
    });
  }

  pauseInitialAnimations();

  window.addEventListener("message", event => {
    if (!host || event.source !== host) return;

    const data = event.data;

    if (!data || data.motionforge !== true) return;

    controlAnimations(
      data.action,
      data.time
    );
  });

})();
<\/script>`;

    if (/<\/body\s*>/i.test(html)) {
      return html.replace(
        /<\/body\s*>/i,
        controller + "</body>"
      );
    }

    if (/<\/html\s*>/i.test(html)) {
      return html.replace(
        /<\/html\s*>/i,
        controller + "</html>"
      );
    }

    return html + controller;
  }

  // =====================================================
  // SEND PREVIEW COMMANDS
  // =====================================================

  function sendPreviewCommand(
    action,
    time = previewPosition
  ) {
    const message = {
      motionforge: true,
      action,
      time
    };

    try {
      frame.contentWindow?.postMessage(
        message,
        "*"
      );
    } catch (error) {
      console.debug(error);
    }

    try {
      if (previewWindow && !previewWindow.closed) {
        previewWindow.postMessage(
          message,
          "*"
        );
      }
    } catch (error) {
      console.debug(error);
    }
  }

  // =====================================================
  // HTML PREVIEW
  // =====================================================

  function updatePreview() {
    pausePreview();

    previewPosition = 0;

    updateTimelineUI();

    frame.srcdoc = buildControlledHtml(
      source.value
    );

    $("sourceStatus").textContent =
      `Preview updated · ${source.value.length.toLocaleString()} characters`;

    updateOutputInfo();

    if (previewWindow && !previewWindow.closed) {
      previewWindow.document.open();

      previewWindow.document.write(
        buildControlledHtml(source.value)
      );

      previewWindow.document.close();
    }
  }

  frame.addEventListener("load", () => {
    sendPreviewCommand("pause", previewPosition);
  });

  $("refreshPreview").addEventListener(
    "click",
    updatePreview
  );

  $("loadExample").addEventListener("click", () => {
    source.value = example;
    updatePreview();
  });

  source.addEventListener("input", () => {
    $("sourceStatus").textContent =
      "Changes ready · refresh preview to apply";
  });

  $("htmlFile").addEventListener("change", async event => {
    const file = event.target.files[0];

    if (!file) return;

    try {
      if (!/\.html?$/i.test(file.name)) {
        throw new Error("Please select a valid HTML file.");
      }

      source.value = await file.text();

      updatePreview();

    } catch (error) {
      alert(error.message);
    }

    event.target.value = "";
  });

  // =====================================================
  // OPEN CLEAN PREVIEW
  // =====================================================

  $("openPreview").addEventListener("click", () => {
    const portrait =
      $("orientation").value === "portrait";

    const width = portrait ? 480 : 1050;
    const height = portrait ? 950 : 650;

    try {
      if (!previewWindow || previewWindow.closed) {
        previewWindow = window.open(
          "about:blank",
          "MotionForgePreview",
          `popup=yes,width=${width},height=${height},resizable=yes`
        );
      }

      if (!previewWindow) {
        throw new Error(
          "Popup blocked. Allow popups for MotionForge."
        );
      }

      previewWindow.document.open();

      previewWindow.document.write(
        buildControlledHtml(source.value)
      );

      previewWindow.document.close();

      try {
        previewWindow.focus();
      } catch (_) {}

      sendPreviewCommand(
        "pause",
        previewPosition
      );

      setStatus(
        `Clean ${portrait ? "portrait" : "landscape"} preview opened.`
      );

    } catch (error) {
      alert(error.message);
    }
  });

  // =====================================================
  // ORIENTATION
  // =====================================================

  function updateOrientation() {
    const portrait =
      $("orientation").value === "portrait";

    stage.classList.toggle(
      "portrait-preview",
      portrait
    );

    $("orientationLabel").textContent =
      portrait
        ? "Portrait · 9:16"
        : "Landscape · 16:9";

    $("orientationHint").textContent =
      portrait
        ? "9:16 vertical video"
        : "16:9 horizontal video";

    updateOutputInfo();

    if (previewWindow && !previewWindow.closed) {
      try {
        previewWindow.resizeTo(
          portrait ? 480 : 1050,
          portrait ? 950 : 650
        );
      } catch (_) {}
    }
  }

  $("orientation").addEventListener("change", () => {
    updateOrientation();
    updatePreview();
  });

  $("resolution").addEventListener(
    "change",
    updateOutputInfo
  );

  // =====================================================
  // DEVICE DETECTION
  // =====================================================

  function getDeviceInfo() {
    return {
      cores: navigator.hardwareConcurrency || 4,

      memory:
        typeof navigator.deviceMemory === "number"
          ? navigator.deviceMemory
          : null
    };
  }

  function getRenderProfile() {
    const device = getDeviceInfo();

    let mode = $("qualityMode").value;

    if (mode === "auto") {
      const memory = device.memory ?? 4;

      if (device.cores <= 4 || memory <= 4) {
        mode = "saver";
      } else if (device.cores <= 8 || memory <= 8) {
        mode = "balanced";
      } else {
        mode = "quality";
      }
    }

    const profiles = {
      saver: {
        label: "Low Resource",
        crf: 27,
        preset: "ultrafast",
        bitrate: 2500000,
        audioBitrate: "128k"
      },

      balanced: {
        label: "Balanced",
        crf: 23,
        preset: "ultrafast",
        bitrate: 5000000,
        audioBitrate: "160k"
      },

      quality: {
        label: "High Quality",
        crf: 20,
        preset: "superfast",
        bitrate: 9000000,
        audioBitrate: "192k"
      }
    };

    return {
      ...profiles[mode],
      mode
    };
  }

  function updateDeviceHint() {
    const device = getDeviceInfo();
    const profile = getRenderProfile();

    const memory = device.memory
      ? `${device.memory} GB estimated memory`
      : "Memory information unavailable";

    $("deviceHint").textContent =
      `${profile.label} · ${device.cores} CPU threads · ${memory}`;
  }

  $("qualityMode").addEventListener(
    "change",
    updateDeviceHint
  );

  // =====================================================
  // PREVIEW MUSIC GRAPH
  // =====================================================

  function createPreviewMusicGraph() {
    if (previewMusicGain) return;

    const AudioContextClass =
      window.AudioContext ||
      window.webkitAudioContext;

    if (!AudioContextClass) {
      throw new Error("Web Audio API is unavailable.");
    }

    previewAudioContext = new AudioContextClass();

    previewMusicSource =
      previewAudioContext.createMediaElementSource(
        previewMusic
      );

    previewMusicGain =
      previewAudioContext.createGain();

    previewMusicSource.connect(
      previewMusicGain
    );

    previewMusicGain.connect(
      previewAudioContext.destination
    );
  }

  // =====================================================
  // MUSIC UPLOAD
  // =====================================================

  $("musicFile").addEventListener("change", event => {
    const file = event.target.files[0];

    if (!file) return;

    if (!file.type.startsWith("audio/")) {
      alert("Please select a valid audio file.");
      event.target.value = "";
      return;
    }

    if (musicUrl) {
      URL.revokeObjectURL(musicUrl);
    }

    pausePreviewMusic();

    musicUrl = URL.createObjectURL(file);

    previewMusic.src = musicUrl;
    previewMusic.load();

    $("trackName").textContent = file.name;

    $("trackMeta").textContent =
      `${(file.size / 1024 / 1024).toFixed(2)} MB · ${file.type}`;

    $("removeMusic").disabled = false;

    $("previewMusicStatus").textContent =
      "Music loaded and ready to play";

    $("musicIndicator").classList.remove("active");

    event.target.value = "";
  });

  $("removeMusic").addEventListener("click", () => {
    pausePreview();

    if (musicUrl) {
      URL.revokeObjectURL(musicUrl);
    }

    musicUrl = null;

    previewMusic.pause();
    previewMusic.removeAttribute("src");
    previewMusic.load();

    $("trackName").textContent = "No track selected";
    $("trackMeta").textContent = "Add an audio file";
    $("removeMusic").disabled = true;

    $("previewMusicStatus").textContent =
      "No music loaded";

    $("musicIndicator").classList.remove("active");
  });

  // =====================================================
  // PREVIEW MUSIC METADATA
  // =====================================================

  function waitForMusicMetadata() {
    if (previewMusic.readyState >= 1) {
      return Promise.resolve();
    }

    return new Promise((resolve, reject) => {
      const timeout = setTimeout(() => {
        cleanup();

        reject(
          new Error("Music metadata loading timed out.")
        );
      }, 15000);

      function cleanup() {
        clearTimeout(timeout);

        previewMusic.removeEventListener(
          "loadedmetadata",
          loaded
        );

        previewMusic.removeEventListener(
          "error",
          failed
        );
      }

      function loaded() {
        cleanup();
        resolve();
      }

      function failed() {
        cleanup();

        reject(
          new Error("Could not read the audio file.")
        );
      }

      previewMusic.addEventListener(
        "loadedmetadata",
        loaded
      );

      previewMusic.addEventListener(
        "error",
        failed
      );
    });
  }

  // =====================================================
  // PREVIEW MUSIC GAIN
  // =====================================================

  function updatePreviewAudioGain() {
    if (
      !previewMusicGain ||
      !previewAudioContext
    ) {
      return;
    }

    const duration = getPreviewDuration();

    const current = getCurrentPreviewTime();

    const volume =
      Number($("volume").value) / 100;

    const fadeIn = Math.min(
      Number($("fadeIn").value),
      duration
    );

    const fadeOut = Math.min(
      Number($("fadeOut").value),
      Math.max(0, duration - fadeIn)
    );

    let gain = volume;

    if (fadeIn > 0 && current < fadeIn) {
      gain *= current / fadeIn;
    }

    if (fadeOut > 0) {
      const fadeStart = duration - fadeOut;

      if (current > fadeStart) {
        gain *= Math.max(
          0,
          (duration - current) / fadeOut
        );
      }
    }

    const now = previewAudioContext.currentTime;

    previewMusicGain.gain.setTargetAtTime(
      Math.max(0, gain),
      now,
      0.025
    );
  }

  // =====================================================
  // SYNC PREVIEW MUSIC TO TIMELINE
  // =====================================================

  async function syncPreviewMusic(time, shouldPlay) {
    const token = ++previewAudioToken;

    if (!musicUrl) {
      previewMusic.pause();

      $("previewMusicStatus").textContent =
        "No music loaded";

      return;
    }

    try {
      createPreviewMusicGraph();

      await previewAudioContext.resume();

      await waitForMusicMetadata();

      if (token !== previewAudioToken) return;

      const duration = previewMusic.duration;

      const target = Number.isFinite(duration)
        ? Math.min(time, duration)
        : time;

      previewMusic.pause();

      previewMusic.currentTime = target;

      updatePreviewAudioGain();

      if (
        shouldPlay &&
        (!Number.isFinite(duration) || target < duration - 0.05)
      ) {
        await previewMusic.play();

        if (token !== previewAudioToken) {
          previewMusic.pause();
          return;
        }

        $("previewMusicStatus").textContent =
          "Music playing in sync";
      }

    } catch (error) {
      console.warn(
        "Preview music synchronization:",
        error
      );

      $("previewMusicStatus").textContent =
        "Music playback unavailable";
    }
  }

  function pausePreviewMusic() {
    previewAudioToken++;

    previewMusic.pause();

    if (previewMusicGain && previewAudioContext) {
      previewMusicGain.gain.cancelScheduledValues(
        previewAudioContext.currentTime
      );

      previewMusicGain.gain.setValueAtTime(
        0,
        previewAudioContext.currentTime
      );
    }

    $("musicIndicator").classList.remove("active");
  }

  // =====================================================
  // PREVIEW PLAYER UI
  // =====================================================

  function setPreviewState(state) {
    const element = $("previewState");

    element.textContent = state.toUpperCase();

    element.classList.toggle(
      "playing",
      state === "playing"
    );

    $("musicIndicator").classList.toggle(
      "active",
      state === "playing" && Boolean(musicUrl)
    );
  }

  function updateTimelineUI() {
    const duration = getPreviewDuration();

    const current = Math.max(
      0,
      Math.min(
        duration,
        previewPlaying
          ? getCurrentPreviewTime()
          : previewPosition
      )
    );

    $("previewTimeline").max = duration;

    $("previewTimeline").value = current;

    $("previewCurrentTime").textContent =
      formatTime(current);

    $("previewDuration").textContent =
      formatTime(duration);
  }

  function updatePreviewDuration() {
    const duration = getPreviewDuration();

    $("previewTimeline").max = duration;

    if (previewPosition > duration) {
      seekPreview(duration);
    }

    updateTimelineUI();
  }

  // =====================================================
  // PLAY
  // =====================================================

  function playPreview() {
    if (previewPlaying) return;

    const duration = getPreviewDuration();

    if (previewPosition >= duration) {
      previewPosition = 0;
    }

    previewPlaying = true;

    previewBasePosition = previewPosition;

    previewStartedAt = performance.now();

    sendPreviewCommand(
      "play",
      previewPosition
    );

    syncPreviewMusic(
      previewPosition,
      true
    );

    setPreviewState("playing");

    updateTimelineUI();

    previewRAF = requestAnimationFrame(
      previewTick
    );
  }

  // =====================================================
  // PAUSE
  // =====================================================

  function pausePreview() {
    if (previewPlaying) {
      previewPosition = getCurrentPreviewTime();
    }

    previewPlaying = false;

    cancelAnimationFrame(previewRAF);

    previewAudioToken++;

    previewMusic.pause();

    sendPreviewCommand(
      "pause",
      previewPosition
    );

    setPreviewState("paused");

    if (!musicUrl) {
      $("previewMusicStatus").textContent =
        "No music loaded";
    } else {
      $("previewMusicStatus").textContent =
        "Music paused";
    }

    updateTimelineUI();
  }

  // =====================================================
  // RESTART
  // =====================================================

  function restartPreview() {
    pausePreview();

    previewPosition = 0;
    updateTimelineUI();

    const controlledHtml = buildControlledHtml(source.value);

    const startReloadedPreview = () => {
      frame.removeEventListener("load", startReloadedPreview);
      playPreview();
    };

    frame.addEventListener("load", startReloadedPreview, { once: true });
    frame.srcdoc = controlledHtml;

    if (previewWindow && !previewWindow.closed) {
      try {
        previewWindow.document.open();
        previewWindow.document.write(controlledHtml);
        previewWindow.document.close();

        previewWindow.addEventListener(
          "load",
          () => sendPreviewCommand("play", 0),
          { once: true }
        );
      } catch (error) {
        console.warn("Clean preview restart failed:", error);
      }
    }
  }

  // =====================================================
  // SEEK
  // =====================================================

  function seekPreview(time) {
    const duration = getPreviewDuration();

    previewPosition = Math.max(
      0,
      Math.min(duration, Number(time) || 0)
    );

    if (previewPlaying) {
      previewBasePosition = previewPosition;

      previewStartedAt = performance.now();
    }

    sendPreviewCommand(
      "seek",
      previewPosition
    );

    if (previewPlaying) {
      sendPreviewCommand(
        "play",
        previewPosition
      );
    }

    syncPreviewMusic(
      previewPosition,
      previewPlaying
    );

    updateTimelineUI();
  }

  // =====================================================
  // PLAYBACK CLOCK
  // =====================================================

  function previewTick() {
    if (!previewPlaying) return;

    previewPosition = getCurrentPreviewTime();

    updateTimelineUI();

    updatePreviewAudioGain();

    const duration = getPreviewDuration();

    if (previewPosition >= duration) {
      previewPosition = duration;

      pausePreview();

      previewPosition = duration;

      updateTimelineUI();

      setPreviewState("ended");

      $("previewMusicStatus").textContent =
        musicUrl ? "Playback finished" : "No music loaded";

      return;
    }

    previewRAF = requestAnimationFrame(
      previewTick
    );
  }

  // =====================================================
  // PLAYER BUTTONS
  // =====================================================

  $("previewPlay").addEventListener(
    "click",
    playPreview
  );

  $("previewPause").addEventListener(
    "click",
    pausePreview
  );

  $("previewRestart").addEventListener(
    "click",
    restartPreview
  );

  $("previewTimeline").addEventListener(
    "input",
    event => {
      seekPreview(Number(event.target.value));
    }
  );

  // =====================================================
  // SETTING EVENTS
  // =====================================================

  $("duration").addEventListener("input", event => {
    $("durationValue").textContent =
      `${event.target.value} sec`;

    updatePreviewDuration();
  });

  async function detectMusicDuration() {
    if (!musicUrl) {
      $("durationDetectionHint").textContent =
        "No music loaded. Add a music file first.";
      setStatus("Add a music file before measuring duration.");
      return;
    }

    const button = $("detectDuration");
    button.disabled = true;

    try {
      await waitForMusicMetadata();

      if (!Number.isFinite(previewMusic.duration) || previewMusic.duration <= 0) {
        throw new Error("The music duration could not be read.");
      }

      const detected = previewMusic.duration;
      const duration = Math.max(
        3,
        Math.min(
          120,
          Math.ceil(detected)
        )
      );

      $("duration").value = duration;
      $("duration").dispatchEvent(new Event("input"));

      const formatted = formatTime(detected);

      $("durationDetectionHint").textContent =
        duration === 120 && detected > 120
          ? `Music is ${formatted}; capped at the 120-second limit.`
          : `Music duration detected: ${formatted}.`;

      setStatus(`Duration set to ${duration} seconds.`);
    } catch (error) {
      $("durationDetectionHint").textContent =
        "Could not read the music duration.";
      setStatus(error.message || "Music duration could not be read.");
    } finally {
      button.disabled = false;
    }
  }

  $("detectDuration").addEventListener(
    "click",
    detectMusicDuration
  );

  $("fps").addEventListener("input", event => {
    $("fpsValue").textContent =
      `${event.target.value} FPS`;
  });

  $("volume").addEventListener("input", event => {
    $("volumeValue").textContent =
      `${event.target.value}%`;

    updatePreviewAudioGain();
  });

  $("fadeIn").addEventListener("input", event => {
    $("fadeInValue").textContent =
      `${Number(event.target.value).toFixed(1)} s`;

    updatePreviewAudioGain();
  });

  $("fadeOut").addEventListener("input", event => {
    $("fadeOutValue").textContent =
      `${Number(event.target.value).toFixed(1)} s`;

    updatePreviewAudioGain();
  });

  // =====================================================
  // EXPORT MUSIC MIXER
  // =====================================================

  async function buildExportMusic(duration) {
    if (!musicUrl) return null;

    const AudioContextClass =
      window.AudioContext ||
      window.webkitAudioContext;

    renderAudioContext = new AudioContextClass();

    await renderAudioContext.resume();

    const response = await fetch(musicUrl);

    if (!response.ok) {
      throw new Error("Could not load soundtrack.");
    }

    const buffer = await response.arrayBuffer();

    const audioBuffer =
      await renderAudioContext.decodeAudioData(buffer);

    const sourceNode =
      renderAudioContext.createBufferSource();

    const gainNode =
      renderAudioContext.createGain();

    const destination =
      renderAudioContext.createMediaStreamDestination();

    sourceNode.buffer = audioBuffer;

    sourceNode.connect(gainNode);

    gainNode.connect(destination);

    const startAt =
      renderAudioContext.currentTime + 0.1;

    const volume =
      Number($("volume").value) / 100;

    const fadeIn = Math.min(
      Number($("fadeIn").value),
      duration
    );

    const fadeOut = Math.min(
      Number($("fadeOut").value),
      Math.max(0, duration - fadeIn)
    );

    const fadeOutStart =
      duration - fadeOut;

    gainNode.gain.setValueAtTime(0, startAt);

    if (fadeIn > 0) {
      gainNode.gain.linearRampToValueAtTime(
        volume,
        startAt + fadeIn
      );
    } else {
      gainNode.gain.setValueAtTime(
        volume,
        startAt
      );
    }

    gainNode.gain.setValueAtTime(
      volume,
      startAt + fadeOutStart
    );

    if (fadeOut > 0) {
      gainNode.gain.linearRampToValueAtTime(
        0,
        startAt + duration
      );
    }

    renderMusicSource = sourceNode;

    sourceNode.start(startAt);

    sourceNode.stop(startAt + duration + 0.1);

    return destination.stream.getAudioTracks()[0];
  }

  // =====================================================
  // CAPTURE FORMAT
  // =====================================================

  function chooseMime(mode) {
    const formats = mode === "saver"
      ? [
          "video/webm;codecs=vp8,opus",
          "video/webm;codecs=vp9,opus",
          "video/webm"
        ]
      : [
          "video/webm;codecs=vp9,opus",
          "video/webm;codecs=vp8,opus",
          "video/webm"
        ];

    return formats.find(type =>
      MediaRecorder.isTypeSupported(type)
    ) || "";
  }

  // =====================================================
  // SCREEN RECORDING
  // =====================================================

  async function recordCapture() {
    if (!navigator.mediaDevices?.getDisplayMedia) {
      throw new Error(
        "Screen capture unavailable. Use Chrome or Edge over HTTPS or localhost."
      );
    }

    if (typeof MediaRecorder === "undefined") {
      throw new Error(
        "MediaRecorder is not supported."
      );
    }

    const duration = Number($("duration").value);

    const requestedFps = Number($("fps").value);

    const dimensions = getOutputDimensions();

    const profile = getRenderProfile();

    let displayStream = null;
    let recorder = null;
    let stopped = null;

    try {
      // Screen selection must be triggered directly by a user action.
      const displayPromise =
        navigator.mediaDevices.getDisplayMedia({
          video: {
            frameRate: {
              ideal: requestedFps,
              max: requestedFps
            }
          },
          audio: false
        });

      displayStream = await displayPromise;

      const videoTrack =
        displayStream.getVideoTracks()[0];

      if (!videoTrack) {
        throw new Error("No video track selected.");
      }

      const pixelRate =
        dimensions.width *
        dimensions.height *
        requestedFps;

      if (pixelRate > 180000000) {
        const proceed = confirm(
          `Heavy render:\n\n` +
          `${dimensions.width} × ${dimensions.height}\n` +
          `${requestedFps} FPS\n\n` +
          "This may be slow or exceed device memory.\n\n" +
          "Continue?"
        );

        if (!proceed) {
          throw new Error("Render cancelled.");
        }
      }

      const musicTrack =
        await buildExportMusic(duration);

      const combined = new MediaStream([
        videoTrack,
        ...(musicTrack ? [musicTrack] : [])
      ]);

      const mimeType =
        chooseMime(profile.mode);

      const options = {
        videoBitsPerSecond: profile.bitrate,
        audioBitsPerSecond: 160000
      };

      if (mimeType) {
        options.mimeType = mimeType;
      }

      try {
        recorder = new MediaRecorder(
          combined,
          options
        );
      } catch (error) {
        console.warn(
          "Using browser default recording format.",
          error
        );

        recorder = new MediaRecorder(combined);
      }

      const chunks = [];

      recorder.ondataavailable = event => {
        if (event.data && event.data.size > 0) {
          chunks.push(event.data);
        }
      };

      stopped = new Promise((resolve, reject) => {
        recorder.onerror = event => {
          reject(
            event.error ||
            new Error("Recording failed.")
          );
        };

        recorder.onstop = resolve;
      });

      const actualFps =
        videoTrack.getSettings().frameRate || null;

      setStatus(
        actualFps
          ? `Capture FPS: ${Math.round(actualFps)} · Target FPS: ${requestedFps}`
          : `Output target: ${requestedFps} FPS`
      );

      recorder.start(1000);

      recording = true;

      for (let elapsed = 0; elapsed < duration; elapsed++) {
        setProgress(
          `Recording · ${elapsed + 1}/${duration} seconds`,
          ((elapsed + 1) / duration) * 68
        );

        await sleep(1000);

        if (videoTrack.readyState !== "live") {
          break;
        }
      }

      if (recorder.state !== "inactive") {
        recorder.stop();
      }

      await stopped;

      stopped = null;

      const blob = new Blob(chunks, {
        type: recorder.mimeType || "video/webm"
      });

      if (!blob.size) {
        throw new Error("The recording is empty.");
      }

      return {
        blob,
        width: dimensions.width,
        height: dimensions.height,
        fps: requestedFps,
        hasAudio: Boolean(musicTrack),
        profile
      };

    } finally {
      if (recorder && recorder.state !== "inactive") {
        try {
          recorder.stop();
        } catch (_) {}
      }

      if (stopped) {
        await stopped.catch(() => {});
      }

      if (displayStream) {
        displayStream.getTracks().forEach(track => {
          track.stop();
        });
      }

      if (renderMusicSource) {
        try {
          renderMusicSource.stop();
        } catch (_) {}

        renderMusicSource = null;
      }

      if (renderAudioContext) {
        await renderAudioContext.close().catch(() => {});
        renderAudioContext = null;
      }

      recording = false;
    }
  }

  // =====================================================
  // PROGRESS
  // =====================================================

  function setProgress(label, percentage) {
    const value = Math.max(
      0,
      Math.min(100, percentage)
    );

    $("progressWrap").hidden = false;

    $("progressLabel").textContent = label;

    $("progressPercent").textContent =
      `${Math.round(value)}%`;

    $("progressBar").style.width =
      `${value}%`;
  }

  function setStatus(message) {
    $("renderStatus").textContent = message;
  }

  // =====================================================
  // LOCAL FFMPEG LOADER
  // =====================================================

  async function toBlobURL(url, mimeType) {
    const response = await fetch(url);

    if (!response.ok) {
      throw new Error(
        `FFmpeg asset missing: ${url} (${response.status})`
      );
    }

    const buffer = await response.arrayBuffer();

    return URL.createObjectURL(
      new Blob([buffer], { type: mimeType })
    );
  }

  async function loadEncoder() {
    if (ffmpeg) return ffmpeg;

    if (ffmpegLoading) {
      return ffmpegLoading;
    }

    ffmpegLoading = (async () => {
      if (!window.FFmpegWASM) {
        throw new Error(
          "FFmpeg wrapper missing. Check vendor/ffmpeg/ffmpeg.js."
        );
      }

      const { FFmpeg } = window.FFmpegWASM;

      const engine = new FFmpeg();

      engine.on("log", ({ message }) => {
        if (message) {
          console.debug("[MotionForge FFmpeg]", message);
        }
      });

      engine.on("progress", ({ progress }) => {
        const value = Math.max(
          0,
          Math.min(1, Number(progress) || 0)
        );

        setProgress(
          "Encoding MP4...",
          72 + value * 26
        );
      });

      const baseURL = new URL(
        "vendor/ffmpeg/core/",
        document.baseURI
      ).href;

      let coreURL = null;
      let wasmURL = null;

      try {
        coreURL = await toBlobURL(
          `${baseURL}ffmpeg-core.js`,
          "text/javascript"
        );

        wasmURL = await toBlobURL(
          `${baseURL}ffmpeg-core.wasm`,
          "application/wasm"
        );

        await engine.load({
          coreURL,
          wasmURL
        });

        // Keep Blob URLs alive while the worker is active.
        ffmpeg = engine;

        console.info(
          "MotionForge FFmpeg loaded successfully."
        );

        return engine;

      } catch (error) {
        engine.terminate();

        if (coreURL) URL.revokeObjectURL(coreURL);
        if (wasmURL) URL.revokeObjectURL(wasmURL);

        throw new Error(
          `FFmpeg initialization failed: ${error.message}`
        );
      }
    })();

    try {
      return await ffmpegLoading;
    } finally {
      ffmpegLoading = null;
    }
  }

  // =====================================================
  // EXPORT MP4
  // =====================================================

  async function exportMp4(captureInfo) {
    const engine = await loadEncoder();

    setProgress(
      "Preparing video for encoding...",
      72
    );

    try {
      await engine.deleteFile("capture.webm");
      await engine.deleteFile("motionforge.mp4");
    } catch (_) {}

    const input = new Uint8Array(
      await captureInfo.blob.arrayBuffer()
    );

    await engine.writeFile(
      "capture.webm",
      input
    );

    const {
      width,
      height,
      fps,
      hasAudio,
      profile
    } = captureInfo;

    const duration =
      Number($("duration").value);

    const videoFilter =
      `scale=${width}:${height}:force_original_aspect_ratio=decrease:flags=bilinear,` +
      `pad=${width}:${height}:(ow-iw)/2:(oh-ih)/2:color=black,` +
      `fps=${fps}`;

    const args = [
      "-threads", "1",
      "-filter_threads", "1",
      "-i", "capture.webm",
      "-t", String(duration),
      "-map", "0:v:0",
      "-vf", videoFilter,
      "-c:v", "libx264",
      "-preset", profile.preset,
      "-crf", String(profile.crf),
      "-threads", "1",
      "-pix_fmt", "yuv420p",
      "-movflags", "+faststart"
    ];

    if (hasAudio) {
      args.push(
        "-map", "0:a:0?",
        "-c:a", "aac",
        "-b:a", profile.audioBitrate,
        "-ar", "48000",
        "-ac", "2"
      );
    } else {
      args.push("-an");
    }

    args.push(
      "-f", "mp4",
      "motionforge.mp4"
    );

    try {
      const exitCode = await engine.exec(args);

      if (exitCode !== 0) {
        throw new Error(
          `FFmpeg exited with code ${exitCode}.`
        );
      }

      setProgress(
        "Preparing MP4 download...",
        98
      );

      const outputData = await engine.readFile(
        "motionforge.mp4"
      );

      const outputBlob = new Blob(
        [outputData],
        { type: "video/mp4" }
      );

      if (!outputBlob.size) {
        throw new Error("MP4 output is empty.");
      }

      const url = URL.createObjectURL(outputBlob);

      const link = document.createElement("a");

      link.href = url;

      link.download =
        `MotionForge-${Date.now()}.mp4`;

      document.body.appendChild(link);
      link.click();
      link.remove();

      setTimeout(() => {
        URL.revokeObjectURL(url);
      }, 60000);

      return outputBlob.size;

    } finally {
      try {
        await engine.deleteFile("capture.webm");
        await engine.deleteFile("motionforge.mp4");
      } catch (error) {
        console.warn(
          "Temporary FFmpeg cleanup failed:",
          error
        );
      }
    }
  }

  // =====================================================
  // RENDER BUTTON
  // =====================================================

  $("renderButton").addEventListener("click", async () => {
    if (recording) return;

    const button = $("renderButton");

    button.disabled = true;

    // Stop preview playback before recording.
    pausePreview();

    try {
      setStatus(
        "Select your clean preview tab in the browser picker."
      );

      setProgress(
        "Waiting for screen selection...",
        0
      );

      const captureInfo =
        await recordCapture();

      setProgress(
        "Loading local FFmpeg...",
        70
      );

      const size =
        await exportMp4(captureInfo);

      setProgress(
        "Export complete!",
        100
      );

      setStatus(
        `MP4 exported · ${(size / 1024 / 1024).toFixed(2)} MB`
      );

    } catch (error) {
      console.error("[MotionForge]", error);

      setStatus(
        error.message || "Export failed."
      );

      setProgress(
        "Export stopped",
        0
      );

      alert(
        `MotionForge:\n\n${error.message || "Export failed."}`
      );

    } finally {
      button.disabled = false;
      recording = false;
    }
  });

  // =====================================================
  // INITIALIZATION
  // =====================================================

  function initialize() {
    updateOrientation();
    updateOutputInfo();
    updateDeviceHint();

    $("fpsValue").textContent =
      `${$("fps").value} FPS`;

    $("durationValue").textContent =
      `${$("duration").value} sec`;

    $("volumeValue").textContent =
      `${$("volume").value}%`;

    $("fadeInValue").textContent =
      `${Number($("fadeIn").value).toFixed(1)} s`;

    $("fadeOutValue").textContent =
      `${Number($("fadeOut").value).toFixed(1)} s`;

    updatePreviewDuration();

    setPreviewState("stopped");

    updatePreview();
  }

  initialize();

})();