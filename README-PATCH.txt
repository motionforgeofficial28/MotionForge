MOTIONFORGE — TEMPORARY GOOGLE DRIVE STORAGE PATCH
===================================================

This patch adds private Google Drive storage for rendered MP4 files. It is
based on MotionForge main and keeps the render worker network-isolated.

EXPECTED PROJECT ROOT
---------------------
C:\Users\GBN Family Home\Documents\Proyek (Hosting)\Active\MotionForge
Run all Docker commands below from this folder (the one containing
docker-compose.yml).

FILES INCLUDED
--------------
- .gitignore
- docker-compose.yml
- Dockerfile
- server/app.py
- server/google_drive.py (new)
- web/app.js
- README-PATCH.txt

HOW IT WORKS
------------
1. The isolated worker renders the MP4 on the home server as it does today.
2. The network-enabled API uploads the completed MP4 to Google Drive using a
   resumable upload session and a private folder named "MotionForge Temp Renders".
3. Only after Google confirms the uploaded file ID does the API remove the local
   MP4. source.html and soundtrack.mp3 are retained for the existing Discord
   webhook reports and are removed by the normal job cleanup.
4. The API proxies downloads from Drive. It does not expose public Drive links.
5. After a complete download, the Drive file is permanently deleted. If the
   transfer is interrupted, the Drive file is retained so the user can retry.
6. Undownloaded Drive files are permanently deleted 24 hours after upload.
7. Google Drive credentials and refresh tokens are available to the API only.
   The worker remains network_mode: none and receives no Drive secrets.

BEFORE INSTALLING
-----------------
1. Back up the current MotionForge folder and database.
2. Confirm that the OAuth client JSON is at:
      secrets/google-drive/credentials.json
   Do not put that file in web/, do not commit it, and do not send it in chat.
3. In Google Cloud Console, open the Web application OAuth client and add this
   exact Authorized redirect URI (replace the host with the public HTTPS API
   hostname used by Tailscale Funnel):
      https://YOUR-API-HOST/api/google-drive/callback
   The same exact value must be used in .env below. It must use HTTPS.
4. Ensure the OAuth project is in Personal mode and the API is enabled:
      Google Drive API

INSTALL
-------
1. Stop both containers from the project root:
      docker compose down
2. Extract this ZIP into the MotionForge project root and allow files to merge
   and replace. Do not delete other existing project files.
3. Open .env in the project root. Add these two lines, replacing the values:

      GOOGLE_DRIVE_REDIRECT_URI=https://YOUR-API-HOST/api/google-drive/callback
      GOOGLE_DRIVE_SETUP_KEY=PASTE_A_LONG_RANDOM_SECRET_HERE

   Generate a setup key in PowerShell with:
      $bytes = New-Object byte[] 48
      $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
      $rng.GetBytes($bytes)
      [Convert]::ToBase64String($bytes).TrimEnd('=').Replace('+','-').Replace('/','_')

   Keep .env private. The setup key protects the one-time/admin Drive connection
   endpoints. Never place it in GitHub, web/config.js, or frontend code.
4. Verify the credentials file exists:
      Test-Path .\secrets\google-drive\credentials.json
   It must return True. Docker Compose creates a separate named volume for the
   OAuth token automatically; it is mounted only into the API container.
5. Validate Compose and rebuild the API and worker:
      docker compose config --quiet
      docker compose build --no-cache motionforge-api motionforge-worker
      docker compose up -d
6. Check containers:
      docker compose ps
      docker compose logs --tail=100 motionforge-api

CONNECT GOOGLE DRIVE (ONE-TIME OAUTH)
-------------------------------------
Run this in PowerShell from the project root. It asks for the setup key without
putting the secret into the command itself:

   $setupKey = Read-Host "Masukkan GOOGLE_DRIVE_SETUP_KEY dari .env"
   $response = Invoke-RestMethod -Method Post `
     -Uri "http://127.0.0.1:3000/api/google-drive/connect" `
     -Headers @{"X-MotionForge-Setup-Key"=$setupKey}
   $response.authorization_url
   Start-Process $response.authorization_url

A browser window opens. Sign in with the same Google account that created the
Personal mode OAuth app and owns the Drive storage. Review and approve the
requested Drive file access. The callback page should say:
   Google Drive connected to MotionForge.

Check the connection:

   Invoke-RestMethod -Uri "http://127.0.0.1:3000/api/google-drive/status" `
     -Headers @{"X-MotionForge-Setup-Key"=$setupKey}

Expected values include configured=True and connected=True. Keep the setup key
private. Do not paste the response if it contains anything unexpected.

REBUILD / DEPLOY NOTES
----------------------
- API and worker both import server/app.py, so rebuild both containers.
- The API mounts ./secrets/google-drive read-only. The worker does not mount it.
- The API stores its OAuth refresh token in the Docker-managed
  motionforge_google_drive_tokens volume. The volume is mounted only into the API
  container and is never shared with the worker. The image prepares this path
  with the API service UID so its non-root process can write the token securely. Keep this volume when updating
  the project; do not run docker compose down -v unless you intentionally want to
  erase the saved Google Drive connection.
- If web/app.js changed, push that file to the GitHub main branch for the
  GitHub Pages website to receive the updated "Uploading to Drive" state.
- No new Python package is required; the integration uses the existing httpx.

STORAGE / FAILURE BEHAVIOR
--------------------------
- If Google Drive is not connected, MotionForge continues using its existing
  local temporary MP4 storage and existing 24-hour cleanup behavior.
- If upload fails, the local MP4 is retained and the API retries with backoff.
  The local copy is not deleted until Google confirms the upload.
- If upload is interrupted after Google accepted the file, the next attempt
  searches Drive appProperties for the job ID before creating another upload.
  This prevents duplicate files after an API restart.
- A Drive file expires 24 hours after successful upload, not 24 hours after the
  render started.
- A completed download triggers permanent deletion from Drive. If Drive is
  temporarily unavailable during deletion, the API maintenance loop retries.
- source.html and soundtrack.mp3 are retained for Discord webhook attachments;
  this feature only removes the large MP4 from the home server after upload.
- The home server still needs temporary disk space while a render is being made
  and while the MP4 is being uploaded. Google Drive does not add RAM or CPU.

TROUBLESHOOTING
---------------
- OAuth redirect_uri_mismatch: the callback URL in .env must exactly match the
  Authorized redirect URI in the Google OAuth client, including scheme/path.
- Credentials file missing: check secrets/google-drive/credentials.json and
  that docker-compose.yml was merged before rebuilding.
- connected=False: reconnect using the PowerShell steps above. A user can revoke
  OAuth access at any time; refresh tokens are not guaranteed to live forever.
- Uploads remain local if Drive credentials or a valid refresh token are absent.
- Never share credentials.json, token.json, Client Secret, refresh
  token, or GOOGLE_DRIVE_SETUP_KEY.
