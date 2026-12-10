# MotionForge

> Panduan instalasi lengkap Bahasa Indonesia ada di [`PANDUAN_ID.md`](PANDUAN_ID.md).

MotionForge is a lightweight HTML-to-MP4 studio. The browser UI is a static website for GitHub Pages; actual rendering happens on your home server with Chromium (Playwright) and FFmpeg.

## Included

- Lightweight HTML/CSS/JavaScript editor with a starter animation.
- Sandboxed browser preview with independent landscape / portrait framing.
- Start, Stop, Restart, and Refresh preview controls.
- MP3 upload, preview soundtrack playback, volume, audio fades, and “Follow soundtrack” duration.
- Landscape / portrait output, 480p through 2160p, any integer frame rate from 15 to 120 FPS, duration, and video fades.
- One-at-a-time render queue stored in SQLite.
- MP4 output in `web/renders_temp/<job-id>/` on the home server.
- MP4 is removed after the download response completes, or 24 hours after render completion.
- GitHub Pages deployment workflow.
- Docker hardening defaults and optional Cloudflare Turnstile verification.

## Architecture

```text
Visitor browser (any modern OS)
        |
        | HTTPS: GitHub Pages static website
        v
web/ (HTML, CSS, JS)
        |
        | HTTPS API requests
        v
Tailscale Funnel (public HTTPS URL)
        |
        | encrypted Tailscale tunnel to localhost:3000
        v
API container (networked, port 3000 on loopback only)
        |-- accepts HTML/MP3 and validates settings
        |-- verifies Turnstile and applies queue limits
        `-- shared SQLite + web/renders_temp volume
                    ^
                    | local shared files only
                    v
Isolated worker container (network_mode: none)
        |-- Chromium / Playwright: capture HTML frames
        |-- FFmpeg: encode MP4 and mix MP3 soundtrack
        |-- processes one job at a time
        `-- writes MP4 into web/renders_temp/
```

The public website does not need to run Tailscale. The home server does. Only the MotionForge API listening on local port `3000` is exposed through Funnel; Docker binds the port to `127.0.0.1`, not to every network interface. The untrusted HTML renderer is a separate container with `network_mode: none`, so it cannot reach the home LAN, host gateway, or internet. The API and worker share only the SQLite and temporary-render folders.

## 1. Prepare the home server

Install Docker Engine + the Docker Compose plugin, and install/sign in to Tailscale on the home server. Linux is the simplest host environment; Docker Desktop on Windows can also run the Linux container, but make sure file sharing for this project folder is enabled.

Copy the project to the home server. On Windows 10/11, install Docker Desktop and use its WSL 2 backend with Linux containers. In PowerShell, enter the project folder and create the environment file:

```powershell
cd "C:\path\to\MotionForge"
Copy-Item .env.example .env
notepad .env
```

On Linux/macOS, use `cp .env.example .env`. Edit `.env` before exposing the service. Set `ALLOWED_ORIGINS` to the exact website origin. For the repository Pages site above, the origin is `https://motionforgeofficial28.github.io` (the repository path is not part of the origin).

### Configure Cloudflare Turnstile (recommended and required for public mode)

1. Create a Turnstile widget in the Cloudflare dashboard.
2. Add your public website hostname (for example `motionforgeofficial28.github.io`) to its allowed hostnames.
3. Put the **site key** into `TURNSTILE_SITE_KEY` and the **secret key** into `TURNSTILE_SECRET_KEY` in `.env`.
4. Keep `REQUIRE_TURNSTILE=true`.
5. Keep `TURNSTILE_ALLOWED_HOSTNAMES` aligned with the widget hostname.

Never put the Turnstile secret key in `web/config.js`, GitHub, or any frontend file. The frontend only receives the public site key from the API.

For local-only testing before setting up Turnstile, set `REQUIRE_TURNSTILE=false`. Do not expose Funnel publicly in that state.

### Discord render reports

The API can send three private Discord webhook reports: job queued, render started, and render ended. Reports include the queue ticket, global `User N` job sequence, resolution, FPS, orientation, duration, video fade-in/out, the visitor browser's IANA timezone and WIB. The rendered HTML source and optional MP3 are attached to each report.

Create three new Discord webhooks, then add their regenerated URLs directly to the home server's ignored `.env` file:

```dotenv
DISCORD_WEBHOOK_QUEUED=https://discord.com/api/webhooks/ID/NEW_TOKEN_1
DISCORD_WEBHOOK_RENDERING=https://discord.com/api/webhooks/ID/NEW_TOKEN_2
DISCORD_WEBHOOK_FINISHED=https://discord.com/api/webhooks/ID/NEW_TOKEN_3
```

Never put webhook URLs in GitHub, `web/config.js`, or frontend code. The old URLs shared in the project discussion must be regenerated. The worker stays network-isolated and writes events to SQLite; only the API sends webhook requests. `User N` is a global render-job number, not a login identity. If Discord rejects an MP3 attachment because of its upload limit, the status report is still sent with a note that the attachment was skipped.

## 2. Start the render engine

From the project root on the home server:

```powershell
docker compose build --no-cache motionforge-api motionforge-worker
docker compose up -d
docker compose ps
docker compose logs --tail 100 motionforge-api
docker compose logs --tail 100 motionforge-worker
```

Check the local API in PowerShell:

```powershell
Invoke-RestMethod http://127.0.0.1:3000/api/health
```

On Linux/macOS, `curl http://127.0.0.1:3000/api/health` works as well.

It should return JSON with `"ok": true`.

The API service is intentionally bound to `127.0.0.1:3000`. The renderer runs separately with no network interface. On Linux hosts, make the two bind-mounted data folders writable by the container's unprivileged UID before starting:

```bash
sudo chown -R 10001:10001 web/renders_temp data
```

Do not change the compose port mapping to `3000:3000` or `0.0.0.0:3000:3000` for this setup.

## 3. Expose only the API using Tailscale Funnel

On the home server, run this in PowerShell (Windows) or a terminal (Linux/macOS):

```powershell
tailscale funnel --bg 3000
tailscale funnel status
```

Follow any Tailscale prompts to enable HTTPS certificates and Funnel for this device. Copy the HTTPS hostname shown by `tailscale funnel status`; it will look like `https://your-device.your-tailnet.ts.net`.

Funnel publishes the selected local service to the public internet. It does **not** make the whole desktop or SSH available by itself, but any visitor who can reach the Funnel hostname can send requests to the API. Keep Turnstile enabled, keep the render limits in `.env`, keep the home server updated, and do not publish any other local service. Do not create router port-forwarding rules for SSH, RDP, SMB, Docker, or the host management UI.

To disable the Funnel configuration later:

```bash
tailscale funnel reset
```

Use Tailscale Serve instead only when every visitor is a member of your tailnet. Serve is private to tailnet devices and will not work for arbitrary visitors to a public GitHub Pages site.

## Windows autostart (Docker Desktop + Tailscale)

The project includes Windows PowerShell launchers:

- `START-MOTIONFORGE.ps1` / `START-MOTIONFORGE.bat`: starts the Tailscale service, Docker Desktop if needed, the API/worker Compose stack, waits for the API health check, and ensures Tailscale Funnel points to local port `3000`.
- `INSTALL-MOTIONFORGE-AUTOSTART.ps1`: enables Tailscale Unattended Mode and registers a Task Scheduler job for the current Windows user at logon.
- `STOP-MOTIONFORGE.ps1`: disables the public Funnel endpoint and stops the Compose stack.
- `REMOVE-MOTIONFORGE-AUTOSTART.ps1`: removes the scheduled task.

Run the start script once from an elevated PowerShell window after signing into Tailscale and enabling Funnel for the device. Then run the autostart installer as Administrator. On subsequent Windows logons, the scheduled task starts Docker Desktop, waits for WSL 2/Docker Engine and the API health endpoint, then checks Funnel. Logs are written to `logs/motionforge-startup.log`.

**Important Windows limitation:** Tailscale Unattended Mode can keep the Windows Tailscale service online before user sign-in. However, Docker Desktop using its WSL 2 backend normally starts when the Windows user session starts, not at the pre-login boot stage. The app and render API therefore become available after the Windows account that installed the scheduled task signs in. For availability before any user login, use a Linux host with Docker Engine managed by systemd or a dedicated server deployment rather than assuming Docker Desktop/WSL 2 is a headless service.

PM2 is not used: the app processes are containers, so Docker Compose restart policies are the appropriate process lifecycle mechanism. Both services already use `restart: unless-stopped`.

See [`PANDUAN_ID.md`](PANDUAN_ID.md) for step-by-step Windows setup.

## 4. Point GitHub Pages to the home server

Edit `web/config.js` and set the `API_BASE_URL` to the exact HTTPS Funnel hostname, without a trailing slash:

```js
window.MOTIONFORGE_CONFIG = {
  API_BASE_URL: "https://your-device.your-tailnet.ts.net"
};
```

Do not add a secret key here. Commit and push the project to the `main` branch of the GitHub repository.

In GitHub, open **Settings → Pages** and set **Build and deployment → Source** to **GitHub Actions**. The included `.github/workflows/deploy.yml` publishes only the `web/` directory. After the workflow succeeds, the site will be available at your GitHub Pages URL.

If you use a different GitHub Pages hostname or a custom domain, update `ALLOWED_ORIGINS` in `.env`, update `TURNSTILE_ALLOWED_HOSTNAMES` if Turnstile is enabled, and redeploy the backend:

```bash
docker compose up -d
```

## 5. Local frontend preview

With the API running locally and `REQUIRE_TURNSTILE=false` for development, set `API_BASE_URL` in `web/config.js` to `http://127.0.0.1:3000`, and make sure the localhost origin is in `.env`.

Serve the frontend from a local web server (do not open `index.html` as a `file://` URL):

```bash
python -m http.server 5500 --directory web
```

Open `http://localhost:5500`.

## Render limits and the i3 U-series host

The interface offers all requested output choices, including 4K and 120 FPS. Actual speed depends heavily on the HTML complexity, resolution, frame rate, duration, and soundtrack. An i3-10th-generation U-series CPU with 8 GB RAM is a modest render host. For a first production profile, try **720p or 1080p at 30 FPS**, with short clips. 4K / 120 FPS can be extremely slow and may not be practical on this hardware.

The default server guard is `MAX_TOTAL_FRAMES=3600`, so for example 120 FPS is capped to 30 seconds and 60 FPS to 60 seconds. Change `MAX_TOTAL_FRAMES`, `MAX_DURATION_SECONDS`, and the Docker memory/CPU settings only after measuring the host's actual load. The single worker intentionally prevents simultaneous renders from competing for RAM and CPU.

## HTML compatibility and security boundary

- Rendered HTML runs in Chromium inside the Docker container, not in the home server's desktop session.
- External `http://`, `https://`, WebSocket, and `file://` requests from submitted HTML are blocked in the render browser. This prevents arbitrary HTML from probing local-network services or loading remote resources from the server. Inline CSS/JavaScript, data URLs, and embedded assets are the reliable route.
- The preview iframe is sandboxed. Preview can load remote assets from the visitor's own browser, but those same assets will be blocked during server rendering.
- CSS animations and Web Animations API timelines are driven frame-by-frame for output. JavaScript loops driven by `requestAnimationFrame`, real-time timers, live network data, or external APIs may not be frame-accurate in a render. Prefer CSS keyframes or the Web Animations API for reliable timing.
- MP3 audio loops if shorter than the chosen video duration and is trimmed to the final video duration. Audio and video fade durations must fit inside the output duration.
- The preview runs at the visitor's browser resolution; it is a visual check, not a full-resolution render simulation.

## Queue and file lifecycle

- Jobs are stored in SQLite and processed by one worker in creation order.
- Queue capacity defaults to 12 active jobs (queued + rendering).
- Render files are stored under `web/renders_temp/` on the host.
- Once the MP4 response has been sent to the browser, the job folder is removed.
- Completed and failed jobs are removed after 24 hours. The 24-hour countdown starts when the render finishes.
- The `data/` directory stores the SQLite database. Back it up only if you need to preserve job history; generated MP4s are deliberately temporary.

## Security notes

No public endpoint can be guaranteed to have zero risk. This configuration reduces exposure but does not replace patching and monitoring:

- The API and renderer are separate containers. The renderer has `network_mode: none`; even a compromised render page has no container network path to the home LAN or internet. Both containers run as an unprivileged UID, with all Linux capabilities dropped, no-new-privileges, read-only container root filesystems, and CPU/RAM/PID limits.
- The API host port is bound to `127.0.0.1` only; Tailscale Funnel is configured to expose that API port, not the renderer.
- FastAPI docs and OpenAPI routes are disabled; CORS is restricted to configured website origins; HTML/audio sizes, queue depth, per-client submissions, duration, and frame totals are limited.
- Turnstile should stay enabled when Funnel is public. CORS is not authentication; non-browser clients can forge an Origin header.
- The render browser blocks outbound page requests and its whole worker container has no network interface. Still keep Docker, Chromium/Playwright, FFmpeg, the host OS, and Tailscale patched.
- Never mount the Docker socket, host home directory, SSH keys, or other private files into this container.
- Do not expose port 3000 directly to your LAN or the internet; leave the Compose mapping on `127.0.0.1` and let Tailscale Funnel be the only public path.

## Troubleshooting

**Website says “Server unavailable”** — Check `API_BASE_URL`, `tailscale funnel status`, and `docker compose ps`. Check that the Funnel URL is HTTPS and the service health endpoint is reachable.

**CORS / Origin error** — The website origin must match an entry in `ALLOWED_ORIGINS` exactly. Do not include the repository path or a trailing slash.

**Turnstile verification error** — Check the site key and secret key, and make sure the public GitHub Pages hostname is listed in the widget and `TURNSTILE_ALLOWED_HOSTNAMES`.

**Render queue appears stuck** — Check `docker compose logs -f motionforge-worker`. A render can take a long time at high resolution/FPS. Jobs are processed sequentially by design.

**Fonts or images disappear in final MP4** — External requests are intentionally blocked in the renderer. Embed the image (data URI), inline the CSS, and avoid remote font stylesheets.

**Need to inspect server files** — MP4s and temporary assets are in `web/renders_temp/`; persistent job state is in `data/motionforge.sqlite3`.
