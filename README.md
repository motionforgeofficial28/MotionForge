# MotionForge

MotionForge is a browser-based HTML-to-video studio. It previews HTML/CSS/JS, captures a clean preview tab, mixes an uploaded music track with volume and fade controls, then converts the recording to MP4 in the browser.

## Features

- Paste or import a standalone `.html` file
- Live iframe preview and clean preview tab
- Recording duration, resolution presets and frame-rate settings
- Upload an audio track (MP3, WAV, M4A, etc. supported by the browser)
- Track volume, fade-in and fade-out controls
- MP4 export (H.264 video + AAC audio) using FFmpeg.wasm
- No account, backend, database or upload server required

## Run locally

Because browser screen capture requires a secure context, use localhost rather than opening `index.html` directly.

### Python
```bash
python -m http.server 8000
```
Open `http://localhost:8000`.

### Node
```bash
npx serve .
```

## Deploy to GitHub Pages

1. Create a GitHub repository named `motionforge` (or another name).
2. Upload the contents of this folder to the repository root.
3. Open **Settings → Pages**.
4. Under **Build and deployment**, select **Deploy from a branch**.
5. Select branch `main` and folder `/ (root)`, then save.
6. Open the published HTTPS URL.

No build step is required. FFmpeg libraries are loaded from jsDelivr when the user exports, so an internet connection is required for the first encoder load.

## Export workflow

1. Paste/import your HTML and click **Refresh preview**.
2. Click **Open clean preview**. Keep the new tab open.
3. Choose duration, resolution and FPS.
4. Optionally add a music file and adjust volume/fades.
5. Click **Record & Export MP4**.
6. In the browser screen-share picker, select the clean preview tab. Keep that tab visible during capture.
7. Wait for FFmpeg.wasm to encode the recording. The MP4 download starts automatically.

## Important limitations

- Browser capture uses `getDisplayMedia`; the browser requires a user gesture and explicit tab selection. This is not a fully headless renderer.
- Keep the preview tab visible and do not minimize the browser during capture. Some browsers throttle background tabs.
- The selected capture tab's pixel dimensions are controlled by the browser/window. The resolution selector is an export preset in this starter version; it does not resize the browser's captured surface. For exact output dimensions, use a dedicated rendering backend or resize/crop pipeline.
- The FPS selector requests a capture frame rate; actual frame rate depends on the browser, device and content.
- Very long/high-resolution captures can use substantial RAM. FFmpeg.wasm is slower than native FFmpeg.
- External resources referenced by HTML (images, fonts, scripts) must be reachable by the browser. Cross-origin restrictions can affect embedded assets.
- This is a starter implementation. It captures the selected preview tab as presented by the browser, rather than executing a deterministic frame-by-frame render.
- Music is mixed as its own audio track. Fade-in/out and volume are applied during capture. The music is trimmed to the chosen video duration.

## Privacy

HTML and audio files are processed in the browser. They are not sent to a MotionForge server. The app loads FFmpeg libraries from jsDelivr; the browser will request those library files when the encoder is initialized.

## Tech

- HTML, CSS, vanilla JavaScript
- Browser `getDisplayMedia` + `MediaRecorder` + Web Audio API
- FFmpeg.wasm (`@ffmpeg/ffmpeg`, `@ffmpeg/core`)

## License

MIT
