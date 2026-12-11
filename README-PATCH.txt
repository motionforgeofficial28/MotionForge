MotionForge Studio Features Patch

Files included (only files changed for this feature set):
- server/app.py
- web/app.js
- web/index.html
- web/styles.css
- web/studio.js

Features:
- Live Render Monitor: worker heartbeat, CPU percentage, RAM use/limit,
  free render-storage space, queue counts and active-job progress.
- Advanced Render Queue: queue position, cancel controls, and per-job
  priority controls (high / normal / low). Priority changes only queued jobs.
- Render Presets: YouTube 1080p, YouTube 4K, Shorts/Reels 1080p/4K,
  Cinematic 24 FPS, and Smooth 60 FPS.
- Quick Preview Render: a real queued render capped at 5 seconds, 720p,
  and 30 FPS. It uses the same worker, cancellation and download pipeline.
- Render History & Error Logs: browser-local history (up to 30 jobs),
  timestamps, settings summaries, failure detail, and on-demand event logs.

Installation:
1. Stop the existing MotionForge containers:
   docker compose down
2. Extract this ZIP.
3. Copy the included server and web folders into the existing project
   folder, allowing replacement. Do not delete other existing files.
4. Rebuild both containers because server/app.py is loaded by both API
   and worker containers:
   docker compose build --no-cache motionforge-api motionforge-worker
5. Start the stack:
   docker compose up -d
6. Hard-refresh the website with Ctrl+Shift+R.

Database:
- SQLite schema migrations run automatically when the API/worker starts.
- Existing render history remains available only in the same browser
  where the job IDs were submitted. The browser stores summaries, not
  submitted HTML or MP3 content.
- Backend event logs are kept with each job until its existing 24-hour
  job expiry/cleanup runs. Local history summaries remain afterward.
- Worker resource values are read from Linux cgroup v2 when available.
  Unsupported metrics display as unavailable, not as fabricated values.

Queue behavior:
- Quick Preview jobs are scheduled ahead of ordinary jobs.
- High priority jobs are scheduled ahead of normal/low jobs unless an
  aged job has waited at least 30 minutes; that aging rule avoids
  indefinite starvation.
- The renderer still runs one job at a time.

Notes:
- Quick Preview is a short, lower-resolution sample, not a replacement
  for the full render. It is limited server-side even if a client edits
  the browser request.
- History is browser-local and is not a cross-device account history.
- The CPU/RAM values are worker-container values. Disk free space refers
  to the filesystem holding the render directory.
