otionForge - Live Render Upgrade Patch

This ZIP contains only the changed project files:
- server/app.py
- server/renderer.py
- web/app.js
- web/index.html
- web/styles.css

Install:
1. Stop the MotionForge containers.
2. Extract this ZIP.
3. Copy the server and web folders from MotionForge-Live-Render-Upgrade
   into the existing MotionForge project folder, allowing file replacement.
4. From PowerShell at the MotionForge project root, run:

   docker compose build --no-cache motionforge-api motionforge-worker
   docker compose up -d

Features:
- Maximum render duration: 600 seconds (10 minutes).
- No artificial total-frame cap; 4K at 120 FPS for 10 minutes is accepted
  by the settings validator (72,000 frames).
- Queue chooses lower pixel-frame workloads first. Jobs waiting 30 minutes
  receive an aging override so they cannot be postponed forever.
- A per-job X button cancels queued or active jobs.
- Cancellation is checked during frame rendering and FFmpeg encoding.
- ETA adjusts from measured render progress and automatically extends
  in one-minute increments if the render exceeds the current estimate.

Important:
Removing the frame-count validator does not create unlimited compute or
memory. 4K/120 FPS/10-minute rendering is extremely demanding and may take
many hours or fail if the host runs out of RAM, disk space, or CPU capacity.
The queue is still bounded by MAX_QUEUE_SIZE. The workload scheduler is
best-effort priority, not a hardware reservation system.
