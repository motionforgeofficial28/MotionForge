(() => {
  const $ = (id) => document.getElementById(id);
  const source = $("htmlSource");
  const frame = $("previewFrame");
  const audio = $("musicAudio");
  let previewWindow = null;
  let musicUrl = null;
  let ffmpeg = null;
  let audioContext = null;
  let musicSource = null;
  let gainNode = null;
  let destination = null;
  let recording = false;

  const example = `<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<style>
  *{box-sizing:border-box}body{margin:0;min-height:100vh;display:grid;place-items:center;overflow:hidden;background:#101722;color:#f6f7f2;font-family:Arial,sans-serif}
  .scene{position:relative;text-align:center;padding:5vw}
  .orb{width:clamp(110px,20vw,210px);height:clamp(110px,20vw,210px);margin:0 auto 30px;border-radius:50%;background:radial-gradient(circle at 32% 28%,#f3ffd1,#a4d94d 35%,#456a2c 72%,#192719);box-shadow:0 0 90px #a4d94d55;animation:float 3s ease-in-out infinite}
  .eyebrow{font-size:11px;letter-spacing:5px;color:#b7d58a;text-transform:uppercase}
  h1{font-size:clamp(38px,8vw,90px);letter-spacing:-.07em;margin:12px 0;font-weight:800}
  p{color:#aeb8c6;font-size:clamp(12px,2vw,17px);letter-spacing:.12em}
  .line{height:2px;width:80px;background:#c4f36b;margin:25px auto;animation:grow 2s ease-in-out infinite alternate}
  @keyframes float{50%{transform:translateY(-18px) rotate(8deg)}}@keyframes grow{to{width:180px;opacity:.4}}
</style>
</head>
<body><main class="scene"><div class="orb"></div><div class="eyebrow">A little motion study</div><h1>MAKE IT<br>MOVE.</h1><div class="line"></div><p>DESIGNED IN HTML · CAPTURED WITH MOTIONFORGE</p></main></body></html>`;

  source.value = example;

  function updatePreview() {
    const html = source.value;
    frame.srcdoc = html;
    $("sourceStatus").textContent = `Preview updated · ${html.length.toLocaleString()} characters`;
    if (previewWindow && !previewWindow.closed) {
      previewWindow.document.open();
      previewWindow.document.write(html);
      previewWindow.document.close();
    }
  }
  $("refreshPreview").addEventListener("click", updatePreview);
  $("loadExample").addEventListener("click", () => { source.value = example; updatePreview(); });
  source.addEventListener("input", () => { $("sourceStatus").textContent = "Changes ready · refresh preview to apply"; });
  $("htmlFile").addEventListener("change", async (e) => {
    const file = e.target.files[0]; if (!file) return;
    source.value = await file.text(); updatePreview(); e.target.value = "";
  });
  $("openPreview").addEventListener("click", () => {
    const blob = new Blob([source.value], {type:"text/html"});
    const url = URL.createObjectURL(blob);
    if (previewWindow && !previewWindow.closed) previewWindow.close();
    previewWindow = window.open(url, "_blank");
    if (!previewWindow) {
      alert("Pop-up blocked. Allow pop-ups for this site, then try again.");
      URL.revokeObjectURL(url); return;
    }
    $("renderStatus").textContent = "Clean preview opened. Keep that tab available for capture.";
    setTimeout(() => URL.revokeObjectURL(url), 60000);
  });

  $("duration").addEventListener("input", e => $("durationValue").textContent = `${e.target.value} sec`);
  $("volume").addEventListener("input", e => $("volumeValue").textContent = `${e.target.value}%`);
  $("fadeIn").addEventListener("input", e => $("fadeInValue").textContent = `${Number(e.target.value).toFixed(1)} s`);
  $("fadeOut").addEventListener("input", e => $("fadeOutValue").textContent = `${Number(e.target.value).toFixed(1)} s`);

  $("musicFile").addEventListener("change", e => {
    const file = e.target.files[0]; if (!file) return;
    if (musicUrl) URL.revokeObjectURL(musicUrl);
    musicUrl = URL.createObjectURL(file);
    audio.src = musicUrl;
    $("trackName").textContent = file.name;
    $("trackMeta").textContent = `${(file.size/1024/1024).toFixed(2)} MB · ${file.type || "Audio file"}`;
    $("removeMusic").disabled = false;
    $("renderStatus").textContent = "Music track loaded. Ready to record.";
    e.target.value = "";
  });
  $("removeMusic").addEventListener("click", () => {
    audio.pause(); audio.removeAttribute("src"); audio.load();
    if (musicUrl) URL.revokeObjectURL(musicUrl);
    musicUrl = null; $("trackName").textContent = "No track selected";
    $("trackMeta").textContent = "Add an audio file to build your soundtrack";
    $("removeMusic").disabled = true;
  });

  function setProgress(label, pct) {
    $("progressWrap").hidden = false;
    $("progressLabel").textContent = label;
    $("progressPercent").textContent = `${Math.round(pct)}%`;
    $("progressBar").style.width = `${pct}%`;
  }
  function wait(ms) { return new Promise(resolve => setTimeout(resolve, ms)); }
  function chooseMime() {
    const options = ["video/webm;codecs=vp9,opus","video/webm;codecs=vp8,opus","video/webm"];
    return options.find(x => MediaRecorder.isTypeSupported(x)) || "";
  }
  async function loadEncoder() {
    if (ffmpeg) return ffmpeg;
    if (!window.FFmpegWASM) throw new Error("FFmpeg library could not load. Check your internet connection and reload.");
    const {FFmpeg} = window.FFmpegWASM;
    ffmpeg = new FFmpeg();
    ffmpeg.on("progress", ({progress}) => setProgress("Encoding MP4…", 72 + Math.max(0, Math.min(1, progress))*26));
    const base = "https://cdn.jsdelivr.net/npm/@ffmpeg/core@0.12.6/dist/umd";
    await ffmpeg.load({coreURL:`${base}/ffmpeg-core.js`, wasmURL:`${base}/ffmpeg-core.wasm`});
    return ffmpeg;
  }
  async function buildAudioMix(duration) {
    if (!musicUrl) return null;
    audioContext = new (window.AudioContext || window.webkitAudioContext)();
    await audioContext.resume();
    musicSource = audioContext.createMediaElementSource(audio);
    gainNode = audioContext.createGain();
    destination = audioContext.createMediaStreamDestination();
    musicSource.connect(gainNode);
    gainNode.connect(destination);
    const now = audioContext.currentTime;
    const volume = Number($("volume").value)/100;
    const fadeIn = Math.min(Number($("fadeIn").value), duration);
    const fadeOut = Math.min(Number($("fadeOut").value), duration);
    gainNode.gain.setValueAtTime(0, now);
    if (fadeIn > 0) gainNode.gain.linearRampToValueAtTime(volume, now + fadeIn);
    else gainNode.gain.setValueAtTime(volume, now);
    const fadeStart = Math.max(fadeIn, duration - fadeOut);
    gainNode.gain.setValueAtTime(volume, now + fadeStart);
    if (fadeOut > 0) gainNode.gain.linearRampToValueAtTime(0, now + duration);
    audio.currentTime = 0;
    await audio.play();
    return destination.stream.getAudioTracks()[0];
  }
  async function recordCapture() {
    if (!navigator.mediaDevices?.getDisplayMedia) throw new Error("Screen capture is unavailable. Use a recent desktop version of Chrome or Edge over HTTPS.");
    const duration = Number($("duration").value);
    const [width,height] = $("resolution").value.split("x").map(Number);
    const fps = Number($("fps").value);
    const displayStream = await navigator.mediaDevices.getDisplayMedia({video:{frameRate:fps},audio:false});
    const videoTrack = displayStream.getVideoTracks()[0];
    if (!videoTrack) throw new Error("No video track was selected.");
    const musicTrack = await buildAudioMix(duration);
    const combined = new MediaStream([videoTrack, ...(musicTrack ? [musicTrack] : [])]);
    const mimeType = chooseMime();
    const recorder = new MediaRecorder(combined, mimeType ? {mimeType, videoBitsPerSecond: Math.min(18000000, width*height*fps/7)} : undefined);
    const chunks = [];
    recorder.ondataavailable = e => { if (e.data.size) chunks.push(e.data); };
    const stopped = new Promise((resolve,reject) => {
      recorder.onerror = e => reject(e.error || new Error("Recording failed"));
      recorder.onstop = resolve;
    });
    $("renderStatus").textContent = "Recording preview tab… keep it visible and in motion.";
    recorder.start(1000);
    recording = true;
    for (let elapsed=0; elapsed<duration; elapsed++) {
      setProgress(`Recording composition · ${elapsed+1}/${duration}s`, (elapsed+1)/duration*68);
      await wait(1000);
      if (videoTrack.readyState !== "live") break;
    }
    if (recorder.state !== "inactive") recorder.stop();
    await stopped;
    displayStream.getTracks().forEach(t => t.stop());
    if (audioContext) { await audioContext.close(); audioContext = null; }
    audio.pause();
    recording = false;
    const blob = new Blob(chunks, {type:recorder.mimeType || "video/webm"});
    if (!blob.size) throw new Error("The recording was empty. Try sharing the preview tab again.");
    return blob;
  }
  async function exportMp4(webmBlob) {
    const engine = await loadEncoder();
    setProgress("Preparing MP4 encoder…", 72);
    const input = new Uint8Array(await webmBlob.arrayBuffer());
    await engine.writeFile("capture.webm", input);
    const duration = Number($("duration").value);
    const [width,height] = $("resolution").value.split("x").map(Number);
    const fps = Number($("fps").value);
    const videoFilter = `scale=${width}:${height}:force_original_aspect_ratio=decrease,pad=${width}:${height}:(ow-iw)/2:(oh-ih)/2,fps=${fps}`;
    const args = ["-i","capture.webm","-t",String(duration),"-map","0:v:0","-map","0:a?","-vf",videoFilter,"-c:v","libx264","-preset","ultrafast","-crf","20","-pix_fmt","yuv420p","-movflags","+faststart","-c:a","aac","-b:a","192k","-ar","48000","-shortest","motionforge.mp4"];
    await engine.exec(args);
    const data = await engine.readFile("motionforge.mp4");
    const out = new Blob([data.buffer], {type:"video/mp4"});
    const url = URL.createObjectURL(out);
    const a = document.createElement("a"); a.href=url; a.download=`MotionForge-${Date.now()}.mp4`; a.click();
    setTimeout(() => URL.revokeObjectURL(url), 60000);
    try { await engine.deleteFile("capture.webm"); await engine.deleteFile("motionforge.mp4"); } catch {}
    return out.size;
  }
  $("renderButton").addEventListener("click", async () => {
    if (recording) return;
    $("renderButton").disabled = true;
    try {
      setProgress("Waiting for tab selection…", 0);
      $("renderStatus").textContent = "Select the clean preview tab in the browser picker.";
      const webm = await recordCapture();
      setProgress("Loading MP4 encoder…", 70);
      const size = await exportMp4(webm);
      setProgress("Export complete", 100);
      $("renderStatus").textContent = `MP4 exported · ${(size/1024/1024).toFixed(1)} MB`;
    } catch (err) {
      console.error(err);
      $("renderStatus").textContent = err?.message || "Export failed.";
      setProgress("Export stopped", 0);
      alert(`MotionForge: ${err?.message || "Export failed."}`);
    } finally {
      $("renderButton").disabled = false;
      recording = false;
    }
  });

  updatePreview();
})();