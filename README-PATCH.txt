MotionForge - Render Stop + Discord Reports Patch

Files included:
- server/app.py
- server/renderer.py
- server/worker.py
- Dockerfile
- docker-compose.yml
- web/app.js
- web/index.html
- web/styles.css

IMPORTANT SECURITY STEP BEFORE ENABLING DISCORD:
The three webhook URLs previously shared must be deleted/regenerated in
Discord. Treat the old URLs as exposed and do not reuse them.

Add the three NEW webhook URLs directly to the home server's local .env:
DISCORD_WEBHOOK_QUEUED=https://discord.com/api/webhooks/ID/NEW_TOKEN_1
DISCORD_WEBHOOK_RENDERING=https://discord.com/api/webhooks/ID/NEW_TOKEN_2
DISCORD_WEBHOOK_FINISHED=https://discord.com/api/webhooks/ID/NEW_TOKEN_3

Never place webhook URLs in web/config.js, frontend files, GitHub, or chat.
The project's .gitignore excludes .env. Keep that file private on the server.

Install:
1. Stop the MotionForge containers:
   docker compose down
2. Extract this ZIP.
3. Copy the server and web folders into the existing MotionForge project
   folder, allowing file replacement. Also copy Dockerfile and
   docker-compose.yml to the project root, allowing replacement.
4. Edit .env and add the three regenerated webhook URLs shown above.
5. From PowerShell at the project root, run:
   docker compose build --no-cache motionforge-api motionforge-worker
   docker compose up -d

Features:
- Fixes the Stop/X button: CORS now permits DELETE requests from GitHub Pages.
- Active cancellation is checked during frame capture, FFmpeg pipe writes,
  temporary video assembly, and final MP4 encoding.
- A cancellation request that arrives at the very end takes precedence
  over marking the job complete.
- Queue/start/end webhook reports include User N, queue number, resolution,
  FPS, orientation, duration, video fade in/out, browser-local time, and WIB.
- source.html and optional soundtrack.mp3 are attached to each report.
- Browser timezone is sent to the API; WIB is always Asia/Jakarta.
- The render worker remains network_mode: none and does not receive
  .env secrets. Only the API container holds and uses webhook tokens.
- The API sends reports from a SQLite outbox; webhook secrets never
  enter frontend code or the isolated render worker.
- Dockerfile installs tzdata to support browser-local and Asia/Jakarta time.
- Webhook URLs are read only from backend environment variables.

Notes:
- User N is a global render-job sequence, not an authenticated account name.
- If Discord rejects an MP3 attachment due to its upload limit, the status
  message is still sent and explains that the MP3 attachment was skipped.
- If webhooks are left blank in .env, render reports are disabled.
- The existing 600-second max duration, queue prioritization, ETA, and
  4K/120 FPS settings remain unchanged. Actual render success still depends
  on server resources.
