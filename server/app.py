from __future__ import annotations

import asyncio
import json
import os
import hmac
import hashlib
import logging
import secrets
import shutil
import sqlite3
import subprocess
import time
import uuid
import math
import re
from collections import defaultdict, deque
from contextlib import ExitStack, contextmanager
from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from typing import Iterator, Literal

import httpx
from fastapi import BackgroundTasks, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send
from pydantic import BaseModel, Field, ValidationError

from .renderer import render_video

ROOT = Path(__file__).resolve().parent.parent
RENDER_ROOT = Path(os.getenv("RENDER_DIR", str(ROOT / "web" / "renders_temp"))).resolve()
DATA_ROOT = Path(os.getenv("DATA_DIR", str(ROOT / "data"))).resolve()
DB_PATH = DATA_ROOT / "motionforge.sqlite3"
MAX_HTML_BYTES = int(os.getenv("MAX_HTML_BYTES", "524288"))
MAX_AUDIO_BYTES = int(os.getenv("MAX_AUDIO_BYTES", str(30 * 1024 * 1024)))
MAX_DURATION_SECONDS = 600
MAX_QUEUE_SIZE = int(os.getenv("MAX_QUEUE_SIZE", "12"))
MAX_JOBS_PER_IP_HOUR = int(os.getenv("MAX_JOBS_PER_IP_HOUR", "12"))
MIN_FREE_RENDER_BYTES = int(os.getenv("MIN_FREE_RENDER_BYTES", str(512 * 1024 * 1024)))
REQUIRE_TURNSTILE = os.getenv("REQUIRE_TURNSTILE", "true").lower() == "true"
RUN_WORKER = os.getenv("RUN_WORKER", "true").lower() == "true"
TURNSTILE_SECRET_KEY = os.getenv("TURNSTILE_SECRET_KEY", "").strip()
TURNSTILE_ALLOWED_HOSTNAMES = {
    item.strip().lower() for item in os.getenv("TURNSTILE_ALLOWED_HOSTNAMES", "").split(",") if item.strip()
}
ALLOWED_ORIGINS = {
    item.strip().rstrip("/") for item in os.getenv(
        "ALLOWED_ORIGINS",
        "https://motionforgeofficial28.github.io,http://localhost:5500,http://127.0.0.1:5500",
    ).split(",") if item.strip()
}

DISCORD_WEBHOOKS = {
    "queued": os.getenv("DISCORD_WEBHOOK_QUEUED", "").strip(),
    "rendering": os.getenv("DISCORD_WEBHOOK_RENDERING", "").strip(),
    "finished": os.getenv("DISCORD_WEBHOOK_FINISHED", "").strip(),
}
WIB_ZONE = ZoneInfo("Asia/Jakarta")
MAX_WEBHOOK_ATTEMPTS = 8

RESOLUTIONS = {"480", "720", "1080", "1440", "2160"}
FPS_OPTIONS = set(range(15, 121))


class RenderSettings(BaseModel):
    orientation: Literal["landscape", "portrait"] = "landscape"
    resolution: str = "1080"
    fps: int = 30
    duration: float = Field(default=10, gt=0)
    use_audio_duration: bool = False
    video_fade_in: float = Field(default=0, ge=0)
    video_fade_out: float = Field(default=0, ge=0)
    audio_volume: int = Field(default=100, ge=0, le=100)
    audio_fade_in: float = Field(default=0, ge=0)
    audio_fade_out: float = Field(default=0, ge=0)



def _is_motionforge_clear_document(source_html: str) -> bool:
    return bool(
        re.search(r"window\s*\.\s*MF\s*=\s*\(\s*\(\s*\)\s*=>", source_html)
        and re.search(r"function\s+buildCameraX\s*\(", source_html)
        and re.search(r"MF\.H\.renderFrame", source_html)
        and re.search(r"<script\b[^>]*type=[\"']module[\"']", source_html, re.IGNORECASE)
    )


def _motionforge_clear_duration(source_html: str) -> float | None:
    # Accept direct META objects and the locked-lyrics metadata alias.
    patterns = (
        r"\bconst\s+META\s*=\s*\{[\s\S]{0,12000}?(?:dur|\"dur\"|'dur')\s*:\s*(\d+(?:\.\d+)?)",
        r"\bconst\s+LIRIK_TERKUNCI\s*=\s*\[[\s\S]{0,30000}?\bmeta\s*:\s*\{[\s\S]{0,4000}?(?:dur|\"dur\"|'dur')\s*:\s*(\d+(?:\.\d+)?)",
    )
    for pattern in patterns:
        match = re.search(pattern, source_html)
        if match:
            try:
                duration = float(match.group(1))
                if math.isfinite(duration) and 0 < duration <= MAX_DURATION_SECONDS:
                    return duration
            except (TypeError, ValueError):
                pass
    return None


class PriorityUpdate(BaseModel):
    priority: int = Field(ge=-1, le=1)


MAX_REQUEST_BYTES = MAX_HTML_BYTES + MAX_AUDIO_BYTES + (2 * 1024 * 1024)


class RequestBodyTooLarge(Exception):
    pass


class RequestSizeLimitMiddleware:
    """Hard cap multipart request bodies before Starlette parses uploaded files."""
    def __init__(self, app: ASGIApp, max_bytes: int):
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope.get("type") != "http" or scope.get("path") != "/api/jobs" or scope.get("method") != "POST":
            await self.app(scope, receive, send)
            return
        headers = {key.lower(): value for key, value in scope.get("headers", [])}
        raw_length = headers.get(b"content-length")
        if raw_length:
            try:
                if int(raw_length) > self.max_bytes:
                    response = JSONResponse({"detail": "Total upload size exceeds the server limit."}, status_code=413)
                    await response(scope, receive, send)
                    return
            except ValueError:
                pass
        received = 0

        async def limited_receive():
            nonlocal received
            message = await receive()
            if message.get("type") == "http.request":
                received += len(message.get("body", b""))
                if received > self.max_bytes:
                    raise RequestBodyTooLarge()
            return message

        try:
            await self.app(scope, limited_receive, send)
        except RequestBodyTooLarge:
            response = JSONResponse({"detail": "Total upload size exceeds the server limit."}, status_code=413)
            await response(scope, receive, send)


app = FastAPI(title="MotionForge Render API", docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(RequestSizeLimitMiddleware, max_bytes=MAX_REQUEST_BYTES)
app.add_middleware(
    CORSMiddleware,
    allow_origins=sorted(ALLOWED_ORIGINS),
    allow_credentials=False,
    allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "X-Turnstile-Token", "X-MotionForge-Job-Token"],
    max_age=600,
)

_ip_submissions: dict[str, deque[float]] = defaultdict(deque)
_worker_task: asyncio.Task | None = None
_heartbeat_task: asyncio.Task | None = None
_webhook_task: asyncio.Task | None = None


@contextmanager
def db() -> Iterator[sqlite3.Connection]:
    DATA_ROOT.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(DB_PATH, timeout=30)
    try:
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA journal_mode=WAL")
        with connection:
            yield connection
    finally:
        connection.close()


def init_db(recover_interrupted: bool = False) -> None:
    RENDER_ROOT.mkdir(parents=True, exist_ok=True)
    DATA_ROOT.mkdir(parents=True, exist_ok=True)
    with db() as connection:
        connection.execute("BEGIN IMMEDIATE")
        connection.execute("""
            CREATE TABLE IF NOT EXISTS jobs (
                id TEXT PRIMARY KEY,
                status TEXT NOT NULL,
                created_at REAL NOT NULL,
                started_at REAL,
                finished_at REAL,
                expires_at REAL,
                progress REAL NOT NULL DEFAULT 0,
                message TEXT NOT NULL DEFAULT '',
                settings_json TEXT NOT NULL,
                html_path TEXT NOT NULL,
                audio_path TEXT,
                output_path TEXT,
                error TEXT,
                client_ip TEXT
            )
        """)
        columns = {row["name"] for row in connection.execute("PRAGMA table_info(jobs)").fetchall()}
        migrations = {
            "user_number": "ALTER TABLE jobs ADD COLUMN user_number INTEGER",
            "queue_number": "ALTER TABLE jobs ADD COLUMN queue_number INTEGER",
            "client_timezone": "ALTER TABLE jobs ADD COLUMN client_timezone TEXT NOT NULL DEFAULT 'Asia/Jakarta'",
            "cleanup_requested": "ALTER TABLE jobs ADD COLUMN cleanup_requested INTEGER NOT NULL DEFAULT 0",
            "priority": "ALTER TABLE jobs ADD COLUMN priority INTEGER NOT NULL DEFAULT 0",
            "is_preview": "ALTER TABLE jobs ADD COLUMN is_preview INTEGER NOT NULL DEFAULT 0",
            "access_token_hash": "ALTER TABLE jobs ADD COLUMN access_token_hash TEXT",
            "active_downloads": "ALTER TABLE jobs ADD COLUMN active_downloads INTEGER NOT NULL DEFAULT 0",
        }
        for column, statement in migrations.items():
            if column not in columns:
                connection.execute(statement)
        # Remove unused cloud-storage metadata structures from older releases.
        connection.execute("DROP INDEX IF EXISTS idx_jobs_drive_upload")
        connection.execute("DROP TABLE IF EXISTS google_drive_oauth_states")
        connection.execute("""
            CREATE TABLE IF NOT EXISTS job_counters (
                name TEXT PRIMARY KEY,
                value INTEGER NOT NULL
            )
        """)
        connection.execute("""
            CREATE TABLE IF NOT EXISTS webhook_outbox (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                job_id TEXT NOT NULL,
                event_type TEXT NOT NULL,
                event_at REAL NOT NULL,
                created_at REAL NOT NULL,
                attempts INTEGER NOT NULL DEFAULT 0,
                next_attempt_at REAL NOT NULL DEFAULT 0,
                sent_at REAL,
                last_error TEXT
            )
        """)
        connection.execute("CREATE INDEX IF NOT EXISTS idx_webhook_outbox_pending ON webhook_outbox(sent_at, next_attempt_at, id)")
        connection.execute("CREATE INDEX IF NOT EXISTS idx_webhook_outbox_job ON webhook_outbox(job_id, sent_at)")
        connection.execute("CREATE INDEX IF NOT EXISTS idx_jobs_status_created ON jobs(status, created_at)")
        connection.execute("CREATE INDEX IF NOT EXISTS idx_jobs_expiry ON jobs(expires_at)")
        connection.execute("""
            CREATE TABLE IF NOT EXISTS worker_heartbeat (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                last_seen REAL NOT NULL,
                metrics_json TEXT NOT NULL DEFAULT '{}'
            )
        """)
        heartbeat_columns = {row["name"] for row in connection.execute("PRAGMA table_info(worker_heartbeat)").fetchall()}
        if "metrics_json" not in heartbeat_columns:
            connection.execute("ALTER TABLE worker_heartbeat ADD COLUMN metrics_json TEXT NOT NULL DEFAULT '{}'")
        connection.execute("""
            CREATE TABLE IF NOT EXISTS job_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                job_id TEXT NOT NULL,
                created_at REAL NOT NULL,
                level TEXT NOT NULL DEFAULT 'info',
                event_type TEXT NOT NULL,
                detail TEXT NOT NULL DEFAULT ''
            )
        """)
        connection.execute("CREATE INDEX IF NOT EXISTS idx_job_events_job ON job_events(job_id, id)")
        if not recover_interrupted:
            # A restarted API has no active file streams; clear stale download leases.
            connection.execute("UPDATE jobs SET active_downloads = 0")
            # Preserve the original 24-hour expiry for completed legacy jobs.
            connection.execute(
                "UPDATE jobs SET expires_at = COALESCE(expires_at, finished_at + 86400) "
                "WHERE status IN ('done','failed','cancelled') AND finished_at IS NOT NULL"
            )
        if recover_interrupted:
            # Only the render worker calls this: an API-only restart must not mutate a live render.
            connection.execute(
                "UPDATE jobs SET status = 'queued', progress = 0, message = 'Render dilanjutkan setelah worker aktif' WHERE status = 'rendering'"
            )
            interrupted_cancellations = connection.execute(
                "SELECT id FROM jobs WHERE status = 'cancelling'"
            ).fetchall()
            for interrupted in interrupted_cancellations:
                stopped_at = time.time()
                connection.execute(
                    "UPDATE jobs SET status = 'cancelled', progress = 0, message = 'Render dibatalkan setelah worker berhenti', finished_at = ?, expires_at = ? WHERE id = ?",
                    (stopped_at, stopped_at + 86400, interrupted["id"]),
                )
                enqueue_webhook_event(connection, interrupted["id"], "finished", stopped_at)


def job_dir(job_id: str) -> Path:
    return RENDER_ROOT / job_id


def remove_job_files(job_id: str) -> None:
    # The job ID is a server-generated UUID hex string; this removes only its folder.
    shutil.rmtree(job_dir(job_id), ignore_errors=True)


def job_output_file(job_id: str) -> Path:
    # Never trust an arbitrary database path for a public job's file operations.
    return job_dir(job_id) / "motionforge.mp4"


def enqueue_webhook_event(connection: sqlite3.Connection, job_id: str, event_type: str, event_at: float) -> None:
    connection.execute(
        "INSERT INTO webhook_outbox (job_id, event_type, event_at, created_at) VALUES (?, ?, ?, ?)",
        (job_id, event_type, event_at, time.time()),
    )


def record_job_event(connection: sqlite3.Connection, job_id: str, event_type: str, detail: str = "", level: str = "info") -> None:
    connection.execute(
        "INSERT INTO job_events (job_id, created_at, level, event_type, detail) VALUES (?, ?, ?, ?, ?)",
        (job_id, time.time(), level, event_type[:32], detail[:700]),
    )


JOB_ACCESS_HEADER = "X-MotionForge-Job-Token"


def require_job_access(request: Request, row: sqlite3.Row | dict) -> None:
    """Verify the per-job bearer token. Legacy jobs retain UUID-as-capability access."""
    try:
        expected_hash = row["access_token_hash"]
    except (KeyError, IndexError):
        expected_hash = None
    if not expected_hash:
        return
    supplied = request.headers.get(JOB_ACCESS_HEADER, "").strip()
    if not supplied:
        raise HTTPException(status_code=404, detail="Job tidak ditemukan atau akses tidak valid.")
    supplied_hash = hashlib.sha256(supplied.encode("utf-8")).hexdigest()
    if not hmac.compare_digest(str(expected_hash), supplied_hash):
        raise HTTPException(status_code=404, detail="Job tidak ditemukan atau akses tidak valid.")


def cleanup_expired() -> None:
    """Remove only each expired job's own files; never clear the shared render root."""
    now = time.time()
    # Claim expired jobs under a write lock. This prevents a new download lease
    # from starting after cleanup has decided that active_downloads is zero.
    with db() as connection:
        connection.execute("BEGIN IMMEDIATE")
        candidates = connection.execute(
            """SELECT id FROM jobs
               WHERE status IN ('done','failed','cancelled')
                 AND COALESCE(active_downloads, 0) = 0
                 AND ((expires_at IS NOT NULL AND expires_at <= ?) OR cleanup_requested = 1)""",
            (now,),
        ).fetchall()
        for row in candidates:
            connection.execute(
                "UPDATE jobs SET cleanup_requested = 1 WHERE id = ? AND COALESCE(active_downloads, 0) = 0",
                (row["id"],),
            )
        claimed = connection.execute(
            """SELECT id FROM jobs
               WHERE status IN ('done','failed','cancelled')
                 AND cleanup_requested = 1 AND COALESCE(active_downloads, 0) = 0"""
        ).fetchall()

    for row in claimed:
        job_id = str(row["id"])
        try:
            # Known per-job path only. Never unlink a path copied from a client or
            # an arbitrary output_path value in the shared database.
            job_output_file(job_id).unlink(missing_ok=True)
        except OSError:
            logging.getLogger(__name__).warning("Could not remove an expired MP4 for job %s.", job_id[:8])
            continue

        remove_directory = False
        with db() as connection:
            current = connection.execute(
                "SELECT active_downloads FROM jobs WHERE id = ? AND cleanup_requested = 1",
                (job_id,),
            ).fetchone()
            if not current or int(current["active_downloads"] or 0) > 0:
                continue
            pending = connection.execute(
                "SELECT COUNT(*) FROM webhook_outbox WHERE job_id = ? AND sent_at IS NULL AND attempts < ?",
                (job_id, MAX_WEBHOOK_ATTEMPTS),
            ).fetchone()[0]
            if pending:
                # Keep only webhook metadata/source assets until delivery finishes.
                connection.execute(
                    "UPDATE jobs SET output_path = NULL, cleanup_requested = 1 WHERE id = ?",
                    (job_id,),
                )
            else:
                connection.execute("DELETE FROM webhook_outbox WHERE job_id = ?", (job_id,))
                connection.execute("DELETE FROM job_events WHERE job_id = ?", (job_id,))
                connection.execute("DELETE FROM jobs WHERE id = ?", (job_id,))
                remove_directory = True
        if remove_directory:
            remove_job_files(job_id)



class RenderCancelled(Exception):
    """Raised when a user cancels a running render."""


def cancellation_guard(job_id: str):
    last_check = 0.0

    def check() -> None:
        nonlocal last_check
        now = time.monotonic()
        if now - last_check < 0.2:
            return
        last_check = now
        with db() as connection:
            row = connection.execute("SELECT status FROM jobs WHERE id = ?", (job_id,)).fetchone()
        if not row or row["status"] in {"cancelling", "cancelled"}:
            raise RenderCancelled("Render dibatalkan pengguna.")

    return check


def set_progress(job_id: str, value: float, message: str) -> None:
    with db() as connection:
        row = connection.execute("SELECT status, progress FROM jobs WHERE id = ?", (job_id,)).fetchone()
        if not row or row["status"] in {"cancelling", "cancelled"}:
            raise RenderCancelled("Render dibatalkan pengguna.")
        previous_bucket = int(float(row["progress"] or 0) // 10)
        current_value = max(0, min(100, value))
        updated = connection.execute(
            "UPDATE jobs SET progress = ?, message = ? WHERE id = ? AND status = 'rendering'",
            (current_value, message[:180], job_id),
        )
        if int(current_value // 10) > previous_bucket:
            record_job_event(connection, job_id, "progress", f"{current_value:.0f}% · {message}", "progress")
        if updated.rowcount != 1:
            raise RenderCancelled("Render dibatalkan pengguna.")


def render_workload(row: sqlite3.Row | dict) -> float:
    try:
        settings = json.loads(row["settings_json"])
        resolution = int(settings.get("resolution", 1080))
        pixels = (resolution / 720) ** 2
        frames = math.ceil(float(settings.get("duration", 10)) * int(settings.get("fps", 30)))
        return max(1.0, frames * pixels)
    except (TypeError, ValueError, json.JSONDecodeError):
        return float("inf")


def claim_next_job():
    with db() as connection:
        connection.execute("BEGIN IMMEDIATE")
        rows = connection.execute(
            "SELECT * FROM jobs WHERE status = 'queued' ORDER BY created_at ASC"
        ).fetchall()
        if not rows:
            connection.commit()
            return None
        now = time.time()
        # Prefer lower pixel-frame workloads. A 30-minute aging override prevents starvation.
        aged = [row for row in rows if now - float(row["created_at"]) >= 1800]
        if aged:
            chosen = min(aged, key=lambda row: row["created_at"])
        else:
            chosen = min(
                rows,
                key=lambda row: (
                    -(2 if int(row["is_preview"] or 0) else int(row["priority"] or 0)),
                    render_workload(row),
                    row["created_at"],
                ),
            )
        connection.execute(
            "UPDATE jobs SET status = 'rendering', started_at = ?, progress = 1, message = 'Menyiapkan render' WHERE id = ?",
            (now, chosen["id"]),
        )
        started = connection.execute("SELECT * FROM jobs WHERE id = ?", (chosen["id"],)).fetchone()
        enqueue_webhook_event(connection, chosen["id"], "rendering", now)
        record_job_event(connection, chosen["id"], "rendering", "Worker mulai memproses job.")
        connection.commit()
        return dict(started)


def finish_job(job_id: str, status: str, message: str, error: str | None = None) -> None:
    now = time.time()
    with db() as connection:
        current = connection.execute("SELECT status FROM jobs WHERE id = ?", (job_id,)).fetchone()
        # A cancellation request that arrived at the end of encoding must win over "done".
        if current and current["status"] in {"cancelling", "cancelled"}:
            status = "cancelled"
            message = "Render dibatalkan"
            error = None
        expiry = now + 86400 if status in {"done", "failed", "cancelled"} else None
        connection.execute(
            "UPDATE jobs SET status = ?, progress = ?, message = ?, error = ?, finished_at = ?, expires_at = ? WHERE id = ?",
            (status, 100 if status == "done" else 0, message[:180], error, now, expiry, job_id),
        )
        if status in {"done", "failed", "cancelled"}:
            enqueue_webhook_event(connection, job_id, "finished", now)
            record_job_event(
                connection,
                job_id,
                status,
                message if not error else f"{message}: {error}",
                "error" if status == "failed" else ("warning" if status == "cancelled" else "success"),
            )
    if status in {"failed", "cancelled"}:
        (job_dir(job_id) / "motionforge.mp4").unlink(missing_ok=True)


def _format_webhook_time(timestamp: float, zone: ZoneInfo) -> str:
    return datetime.fromtimestamp(float(timestamp), tz=zone).strftime("%Y-%m-%d %H:%M:%S %Z")


def _webhook_duration(value: float) -> str:
    seconds = float(value)
    minutes, remainder = divmod(seconds, 60)
    if minutes >= 1:
        return f"{int(minutes):02d}:{remainder:05.2f} ({seconds:.1f} detik)"
    return f"{seconds:.1f} detik"


def build_discord_webhook_payload(job: sqlite3.Row | dict, event: sqlite3.Row | dict) -> dict:
    settings = json.loads(job["settings_json"])
    timezone_name = job["client_timezone"] or "Asia/Jakarta"
    try:
        local_zone = ZoneInfo(timezone_name)
    except (ZoneInfoNotFoundError, ValueError):
        local_zone = ZoneInfo("Asia/Jakarta")

    event_type = event["event_type"]
    event_at = float(event["event_at"])
    if event_type == "queued":
        event_label = "Masuk antrean"
        color = 0x579DFF
        time_title = "Waktu masuk antrean"
    elif event_type == "rendering":
        event_label = "Mulai render"
        color = 0xF0B44D
        time_title = "Waktu mulai render"
    else:
        state = str(job["status"])
        event_label = "Render selesai" if state == "done" else f"Render berakhir ({state})"
        color = 0x42C58A if state == "done" else 0xE16D70
        time_title = "Waktu render berakhir"

    html_path = Path(job["html_path"])
    audio_path = Path(job["audio_path"]) if job["audio_path"] else None
    audio_name = audio_path.name if audio_path else "Tidak menggunakan MP3"
    user_number = int(job["user_number"] or 0)
    queue_number = int(job["queue_number"] or 0)
    fields = [
        {"name": "Pengguna", "value": f"User {user_number}", "inline": True},
        {"name": "Nomor antrean", "value": f"#{queue_number}", "inline": True},
        {"name": "Resolusi", "value": f'{settings.get("resolution", "?")}p', "inline": True},
        {"name": "Frame rate", "value": f'{settings.get("fps", "?")} FPS', "inline": True},
        {"name": "Orientasi", "value": str(settings.get("orientation", "landscape")).capitalize(), "inline": True},
        {"name": "Durasi", "value": _webhook_duration(settings.get("duration", 0)), "inline": True},
        {
            "name": "Fade video",
            "value": (
                f'In: {float(settings.get("video_fade_in", 0)):.1f} detik'
                f' · Out: {float(settings.get("video_fade_out", 0)):.1f} detik'
            ),
            "inline": False,
        },
        {"name": "Source HTML", "value": "source.html terlampir" if html_path.is_file() else "Tidak tersedia", "inline": True},
        {"name": "Soundtrack MP3", "value": audio_name, "inline": True},
        {"name": time_title, "value": _format_webhook_time(event_at, local_zone), "inline": False},
        {"name": f"{time_title} (WIB)", "value": _format_webhook_time(event_at, WIB_ZONE), "inline": False},
        {"name": "ID job", "value": str(job["id"])[:12], "inline": True},
    ]
    if event_type == "finished":
        fields.insert(8, {"name": "Status akhir", "value": str(job["status"]).upper(), "inline": True})
    return {
        "username": "MotionForge Render",
        "allowed_mentions": {"parse": []},
        "embeds": [{
            "title": f"MotionForge • {event_label}",
            "description": f"User {user_number} · Antrean #{queue_number}",
            "color": color,
            "fields": fields,
            "footer": {"text": "MotionForge private render report"},
        }],
    }


def send_discord_webhook(url: str, job: sqlite3.Row | dict, event: sqlite3.Row | dict) -> None:
    payload = build_discord_webhook_payload(job, event)
    html_path = Path(job["html_path"])
    audio_path = Path(job["audio_path"]) if job["audio_path"] else None

    def post(include_audio: bool, report_payload: dict):
        with httpx.Client(timeout=httpx.Timeout(120.0, connect=10.0), follow_redirects=False) as client:
            with ExitStack() as stack:
                files = []
                if html_path.is_file():
                    html_file = stack.enter_context(html_path.open("rb"))
                    files.append(("files[0]", (html_path.name, html_file, "text/html")))
                if include_audio and audio_path and audio_path.is_file():
                    audio_file = stack.enter_context(audio_path.open("rb"))
                    files.append(("files[1]", (audio_path.name, audio_file, "audio/mpeg")))
                if files:
                    response = client.post(
                        url,
                        params={"wait": "true"},
                        data={"payload_json": json.dumps(report_payload, ensure_ascii=False)},
                        files=files,
                    )
                else:
                    response = client.post(url, params={"wait": "true"}, json=report_payload)
                return response

    response = post(True, payload)
    if response.status_code == 413 and audio_path and audio_path.is_file():
        fallback_payload = json.loads(json.dumps(payload))
        for field in fallback_payload["embeds"][0]["fields"]:
            if field["name"] == "Soundtrack MP3":
                field["value"] += " · Lampiran dilewati karena batas ukuran Discord"
                break
        response = post(False, fallback_payload)
    if response.status_code >= 400:
        raise RuntimeError(f"Discord webhook returned HTTP {response.status_code}")


def claim_next_webhook_event() -> dict | None:
    now = time.time()
    with db() as connection:
        connection.execute("BEGIN IMMEDIATE")
        row = connection.execute(
            """SELECT w.* FROM webhook_outbox w
               WHERE w.sent_at IS NULL AND w.attempts < ? AND w.next_attempt_at <= ?
                 AND NOT EXISTS (
                     SELECT 1 FROM webhook_outbox prior
                     WHERE prior.job_id = w.job_id AND prior.id < w.id
                       AND prior.sent_at IS NULL AND prior.attempts < ?
                 )
               ORDER BY w.id ASC LIMIT 1""",
            (MAX_WEBHOOK_ATTEMPTS, now, MAX_WEBHOOK_ATTEMPTS),
        ).fetchone()
        if not row:
            connection.commit()
            return None
        connection.execute(
            "UPDATE webhook_outbox SET attempts = attempts + 1, next_attempt_at = ? WHERE id = ?",
            (now + 300, row["id"]),
        )
        claimed = connection.execute("SELECT * FROM webhook_outbox WHERE id = ?", (row["id"],)).fetchone()
        connection.commit()
        return dict(claimed)


def record_webhook_failure(event_id: int, attempts: int, error_name: str) -> None:
    delay = min(300, 5 * (2 ** max(0, attempts - 1)))
    with db() as connection:
        connection.execute(
            "UPDATE webhook_outbox SET next_attempt_at = ?, last_error = ? WHERE id = ? AND sent_at IS NULL",
            (time.time() + delay, error_name[:80], event_id),
        )


def mark_webhook_sent(event_id: int, job_id: str) -> None:
    should_remove_files = False
    with db() as connection:
        connection.execute(
            "UPDATE webhook_outbox SET sent_at = ?, last_error = NULL WHERE id = ?",
            (time.time(), event_id),
        )
        pending = connection.execute(
            "SELECT COUNT(*) FROM webhook_outbox WHERE job_id = ? AND sent_at IS NULL AND attempts < ?",
            (job_id, MAX_WEBHOOK_ATTEMPTS),
        ).fetchone()[0]
        job = connection.execute("SELECT cleanup_requested FROM jobs WHERE id = ?", (job_id,)).fetchone()
        if job and job["cleanup_requested"] and pending == 0:
            connection.execute("DELETE FROM webhook_outbox WHERE job_id = ?", (job_id,))
            connection.execute("DELETE FROM job_events WHERE job_id = ?", (job_id,))
            connection.execute("DELETE FROM jobs WHERE id = ?", (job_id,))
            should_remove_files = True
    if should_remove_files:
        remove_job_files(job_id)


async def webhook_dispatcher_loop() -> None:
    while True:
        event = await asyncio.to_thread(claim_next_webhook_event)
        if not event:
            await asyncio.sleep(1)
            continue
        url = DISCORD_WEBHOOKS.get(event["event_type"], "")
        if not url:
            await asyncio.to_thread(mark_webhook_sent, event["id"], event["job_id"])
            continue
        with db() as connection:
            job = connection.execute("SELECT * FROM jobs WHERE id = ?", (event["job_id"],)).fetchone()
        if not job:
            await asyncio.to_thread(mark_webhook_sent, event["id"], event["job_id"])
            continue
        try:
            await asyncio.to_thread(send_discord_webhook, url, job, event)
        except Exception as exc:
            # Never log the URL: a Discord webhook URL is a bearer secret.
            await asyncio.to_thread(record_webhook_failure, event["id"], event["attempts"], type(exc).__name__)
        else:
            await asyncio.to_thread(mark_webhook_sent, event["id"], event["job_id"])


def ffprobe_duration(audio_path: Path) -> float:
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(audio_path)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        timeout=20,
    )
    if result.returncode != 0:
        raise ValueError("File soundtrack tidak bisa dibaca sebagai audio yang valid.")
    try:
        duration = float(result.stdout.strip())
    except ValueError as exc:
        raise ValueError("Durasi soundtrack tidak bisa dibaca.") from exc
    if not (0 < duration <= 7200):
        raise ValueError("Durasi soundtrack tidak valid atau melebihi 2 jam.")
    return duration


async def verify_turnstile(token: str | None, remote_ip: str | None) -> None:
    if not REQUIRE_TURNSTILE:
        return
    if not TURNSTILE_SECRET_KEY:
        raise HTTPException(status_code=503, detail="Verifikasi anti-bot belum dikonfigurasi.")
    if not token:
        raise HTTPException(status_code=403, detail="Verifikasi anti-bot diperlukan sebelum render.")
    try:
        async with httpx.AsyncClient(timeout=8) as client:
            response = await client.post(
                "https://challenges.cloudflare.com/turnstile/v0/siteverify",
                data={"secret": TURNSTILE_SECRET_KEY, "response": token, "remoteip": remote_ip or ""},
            )
            result = response.json()
    except Exception as exc:
        raise HTTPException(status_code=502, detail="Layanan verifikasi sedang tidak dapat dihubungi.") from exc
    if not result.get("success"):
        raise HTTPException(status_code=403, detail="Verifikasi anti-bot gagal. Silakan coba lagi.")
    hostname = str(result.get("hostname", "")).lower()
    if TURNSTILE_ALLOWED_HOSTNAMES and hostname not in TURNSTILE_ALLOWED_HOSTNAMES:
        raise HTTPException(status_code=403, detail="Host verifikasi tidak diizinkan.")


def verify_origin(request: Request) -> None:
    origin = request.headers.get("origin", "").rstrip("/")
    if not origin or origin not in ALLOWED_ORIGINS:
        raise HTTPException(status_code=403, detail="Origin website tidak diizinkan.")


def enforce_submission_rate(ip: str) -> None:
    now = time.time()
    timestamps = _ip_submissions[ip]
    while timestamps and timestamps[0] < now - 3600:
        timestamps.popleft()
    if len(timestamps) >= MAX_JOBS_PER_IP_HOUR:
        raise HTTPException(status_code=429, detail="Batas pengiriman render per jam tercapai. Coba lagi nanti.")
    timestamps.append(now)


def estimate_render_seconds(settings_json: str) -> float:
    """Rough single-job estimate; the browser recalibrates it from live progress."""
    try:
        settings = json.loads(settings_json)
        duration = max(1.0, float(settings.get("duration", 10)))
        fps = max(15, min(120, int(settings.get("fps", 30))))
        resolution = int(settings.get("resolution", 1080))
        pixel_scale = (resolution / 720) ** 2
        frames = math.ceil(duration * fps)
        return round(max(15.0, 8.0 + frames * pixel_scale * 0.10), 1)
    except (TypeError, ValueError, json.JSONDecodeError):
        return 60.0


def public_job(row: sqlite3.Row | dict) -> dict:
    with db() as connection:
        position = 0
        if row["status"] == "queued":
            waiting = connection.execute("SELECT * FROM jobs WHERE status = 'queued'").fetchall()
            now = time.time()
            aged = [item for item in waiting if now - float(item["created_at"]) >= 1800]
            ordered_aged = sorted(aged, key=lambda item: item["created_at"])
            unaged = sorted(
                [item for item in waiting if item["id"] not in {aged_item["id"] for aged_item in aged}],
                key=lambda item: (
                    -(2 if int(item["is_preview"] or 0) else int(item["priority"] or 0)),
                    render_workload(item),
                    item["created_at"],
                ),
            )
            ordered = ordered_aged + unaged if aged else sorted(
                waiting,
                key=lambda item: (
                    -(2 if int(item["is_preview"] or 0) else int(item["priority"] or 0)),
                    render_workload(item),
                    item["created_at"],
                ),
            )
            position = next((index for index, item in enumerate(ordered, 1) if item["id"] == row["id"]), 0)
    expires_at = row["expires_at"]
    storage_expired = bool(expires_at is not None and float(expires_at) <= time.time())
    payload = {
        "id": row["id"],
        "status": row["status"],
        "progress": row["progress"],
        "message": row["message"],
        "queue_position": position,
        "queue_number": row["queue_number"] if "queue_number" in row.keys() else None,
        "user_number": row["user_number"] if "user_number" in row.keys() else None,
        "created_at": row["created_at"],
        "started_at": row["started_at"],
        "finished_at": row["finished_at"],
        "estimated_total_seconds": estimate_render_seconds(row["settings_json"]),
        "settings": json.loads(row["settings_json"]),
        "priority": int(row["priority"] or 0) if "priority" in row.keys() else 0,
        "is_preview": bool(row["is_preview"]) if "is_preview" in row.keys() else False,
        "expires_at": expires_at,
    }
    if row["status"] == "done":
        output = job_output_file(str(row["id"])) if row["output_path"] else None
        local_ready = bool(output and output.is_file()) and not storage_expired
        payload["storage_ready"] = local_ready
        payload["storage_expired"] = storage_expired
        payload["storage_backend"] = "local"
        payload["file_size"] = output.stat().st_size if local_ready else None
        if local_ready:
            payload["download_url"] = f"/api/jobs/{row['id']}/download"
    if row["status"] == "failed":
        payload["error"] = row["error"] or "Render gagal."
    return payload


def render_claimed_job(job: dict) -> None:
    job_id = job["id"]
    folder = job_dir(job_id)
    html_path = Path(job["html_path"])
    audio_path = Path(job["audio_path"]) if job["audio_path"] else None
    output_path = folder / "motionforge.mp4"
    try:
        settings = json.loads(job["settings_json"])
        render_video(
            html_path=html_path,
            audio_path=audio_path,
            output_path=output_path,
            settings=settings,
            progress=lambda value, message: set_progress(job_id, value, message),
            cancel_check=cancellation_guard(job_id),
        )
        with db() as connection:
            connection.execute("UPDATE jobs SET output_path = ? WHERE id = ?", (str(output_path), job_id))
        finish_job(job_id, "done", "MP4 siap diunduh")
    except RenderCancelled:
        finish_job(job_id, "cancelled", "Render dibatalkan")
    except Exception as exc:
        finish_job(job_id, "failed", "Render gagal", str(exc)[:1200])


_cpu_sample: tuple[float, int] | None = None


def _read_cgroup_text(name: str) -> str | None:
    try:
        return Path("/sys/fs/cgroup", name).read_text(encoding="utf-8").strip()
    except (OSError, UnicodeError):
        return None


def collect_worker_metrics() -> dict:
    global _cpu_sample
    now_mono = time.monotonic()
    metrics: dict[str, float | int | None] = {
        "cpu_percent": None,
        "cpu_limit_cores": None,
        "memory_used_bytes": None,
        "memory_limit_bytes": None,
        "memory_percent": None,
        "disk_free_bytes": None,
        "disk_total_bytes": None,
    }
    cpu_stat = _read_cgroup_text("cpu.stat")
    cpu_max = _read_cgroup_text("cpu.max")
    if cpu_stat:
        usage = next((int(line.split()[1]) for line in cpu_stat.splitlines() if line.startswith("usage_usec ")), None)
        if cpu_max and cpu_max != "max":
            try:
                quota, period = map(int, cpu_max.split()[:2])
                if quota > 0 and period > 0:
                    metrics["cpu_limit_cores"] = round(quota / period, 2)
            except (ValueError, ZeroDivisionError):
                pass
        if usage is not None and _cpu_sample:
            previous_time, previous_usage = _cpu_sample
            elapsed = max(0.001, now_mono - previous_time)
            cores = float(metrics["cpu_limit_cores"] or 1.0)
            metrics["cpu_percent"] = round(max(0.0, min(100.0, ((usage - previous_usage) / 1_000_000 / elapsed / cores) * 100)), 1)
        if usage is not None:
            _cpu_sample = (now_mono, usage)

    memory_current = _read_cgroup_text("memory.current")
    memory_max = _read_cgroup_text("memory.max")
    if memory_current and memory_current.isdigit():
        metrics["memory_used_bytes"] = int(memory_current)
    if memory_max and memory_max.isdigit():
        metrics["memory_limit_bytes"] = int(memory_max)
    if metrics["memory_used_bytes"] is not None and metrics["memory_limit_bytes"]:
        metrics["memory_percent"] = round(metrics["memory_used_bytes"] / metrics["memory_limit_bytes"] * 100, 1)

    try:
        disk = shutil.disk_usage(RENDER_ROOT)
        metrics["disk_free_bytes"] = disk.free
        metrics["disk_total_bytes"] = disk.total
    except OSError:
        pass
    return metrics


def touch_worker_heartbeat() -> None:
    metrics_json = json.dumps(collect_worker_metrics(), separators=(",", ":"))
    with db() as connection:
        connection.execute(
            "INSERT INTO worker_heartbeat (id, last_seen, metrics_json) VALUES (1, ?, ?) "
            "ON CONFLICT(id) DO UPDATE SET last_seen = excluded.last_seen, metrics_json = excluded.metrics_json",
            (time.time(), metrics_json),
        )


async def worker_heartbeat_loop() -> None:
    while True:
        await asyncio.to_thread(touch_worker_heartbeat)
        await asyncio.sleep(2)


async def worker_loop() -> None:
    last_cleanup = 0.0
    while True:
        if time.time() - last_cleanup > 60:
            await asyncio.to_thread(cleanup_expired)
            last_cleanup = time.time()
        job = await asyncio.to_thread(claim_next_job)
        if job:
            await asyncio.to_thread(render_claimed_job, job)
        else:
            await asyncio.sleep(0.7)


@app.on_event("startup")
async def startup() -> None:
    global _worker_task, _heartbeat_task, _webhook_task
    init_db(recover_interrupted=RUN_WORKER)
    _webhook_task = asyncio.create_task(webhook_dispatcher_loop())
    if RUN_WORKER:
        _worker_task = asyncio.create_task(worker_loop())
        _heartbeat_task = asyncio.create_task(worker_heartbeat_loop())


@app.on_event("shutdown")
async def shutdown() -> None:
    global _worker_task, _heartbeat_task, _webhook_task
    for task in (_worker_task, _heartbeat_task, _webhook_task):
        if task:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass


@app.get("/api/health")
async def health():
    with db() as connection:
        row = connection.execute(
            "SELECT last_seen FROM worker_heartbeat WHERE id = 1"
        ).fetchone()
    last_seen = float(row["last_seen"]) if row else 0.0
    render_ready = bool(last_seen and (time.time() - last_seen) <= 8)
    if not render_ready:
        return JSONResponse({"ok": False, "render_ready": False}, status_code=503)
    return {"ok": True, "render_ready": True}


@app.get("/api/config")
async def config():
    return {
        "turnstile_required": REQUIRE_TURNSTILE,
        "turnstile_site_key": os.getenv("TURNSTILE_SITE_KEY", ""),
        "max_duration_seconds": MAX_DURATION_SECONDS,
        "max_html_bytes": MAX_HTML_BYTES,
        "max_audio_bytes": MAX_AUDIO_BYTES,
        "max_queue_size": MAX_QUEUE_SIZE,
        "supported_resolutions": [480, 720, 1080, 1440, 2160],
        "supported_fps": sorted(FPS_OPTIONS),
    }


@app.get("/api/monitor")
async def monitor_status():
    now = time.time()
    with db() as connection:
        heartbeat = connection.execute(
            "SELECT last_seen, metrics_json FROM worker_heartbeat WHERE id = 1"
        ).fetchone()
        counts = {
            status: connection.execute("SELECT COUNT(*) FROM jobs WHERE status = ?", (status,)).fetchone()[0]
            for status in ("queued", "rendering", "cancelling")
        }
        active = connection.execute(
            "SELECT status, progress, message, started_at, settings_json, is_preview FROM jobs WHERE status = 'rendering' ORDER BY started_at DESC LIMIT 1"
        ).fetchone()
    last_seen = float(heartbeat["last_seen"]) if heartbeat else 0.0
    try:
        metrics = json.loads(heartbeat["metrics_json"] or "{}") if heartbeat else {}
    except (TypeError, json.JSONDecodeError):
        metrics = {}
    active_payload = None
    if active:
        active_payload = {
            "progress": float(active["progress"] or 0),
            "message": active["message"],
            "started_at": active["started_at"],
            "elapsed_seconds": max(0, now - float(active["started_at"] or now)),
            "estimated_total_seconds": estimate_render_seconds(active["settings_json"]),
            "is_preview": bool(active["is_preview"]),
        }
    return {
        "worker_online": bool(last_seen and now - last_seen <= 8),
        "heartbeat_age_seconds": round(now - last_seen, 1) if last_seen else None,
        "metrics": metrics,
        "queue": {**counts, "worker_count": 1},
        "active_job": active_payload,
    }


@app.get("/api/queue")
async def queue_status():
    with db() as connection:
        counts = {
            status: connection.execute("SELECT COUNT(*) FROM jobs WHERE status = ?", (status,)).fetchone()[0]
            for status in ("queued", "rendering", "cancelling", "done", "failed", "cancelled")
        }
        queued = connection.execute("SELECT * FROM jobs WHERE status = 'queued'").fetchall()
        active = connection.execute("SELECT * FROM jobs WHERE status IN ('rendering', 'cancelling') ORDER BY started_at ASC LIMIT 1").fetchone()
        # Calibrate seconds-per-work-unit from recent successful renders on this server.
        history = connection.execute(
            "SELECT settings_json, started_at, finished_at FROM jobs "
            "WHERE status = 'done' AND started_at IS NOT NULL AND finished_at > started_at "
            "ORDER BY finished_at DESC LIMIT 30"
        ).fetchall()
    rates = []
    for item in history:
        try:
            settings = json.loads(item["settings_json"])
            resolution = int(settings.get("resolution", 1080))
            workload = max(1.0, math.ceil(float(settings.get("duration", 10)) * int(settings.get("fps", 30))) * (resolution / 720) ** 2)
            rates.append((float(item["finished_at"]) - float(item["started_at"])) / workload)
        except (TypeError, ValueError, json.JSONDecodeError):
            continue
    fallback_workload = max(1.0, 10 * 30 * (1080 / 720) ** 2)
    fallback_rate = estimate_render_seconds(json.dumps({"duration": 10, "fps": 30, "resolution": 1080})) / fallback_workload
    seconds_per_work = sorted(rates)[len(rates) // 2] if rates else fallback_rate
    def predicted_seconds(job_row):
        return max(1.0, render_workload(job_row) * seconds_per_work)
    now = time.time()
    aged = [item for item in queued if now - float(item["created_at"]) >= 1800]
    if aged:
        ordered_aged = sorted(aged, key=lambda item: item["created_at"])
        aged_ids = {item["id"] for item in aged}
        ordered = ordered_aged + sorted(
            [item for item in queued if item["id"] not in aged_ids],
            key=lambda item: (-(2 if int(item["is_preview"] or 0) else int(item["priority"] or 0)), render_workload(item), item["created_at"]),
        )
    else:
        ordered = sorted(queued, key=lambda item: (-(2 if int(item["is_preview"] or 0) else int(item["priority"] or 0)), render_workload(item), item["created_at"]))
    queue_seconds = sum(predicted_seconds(item) for item in ordered)
    if active:
        total = predicted_seconds(active)
        progress = max(0.0, min(100.0, float(active["progress"] or 0)))
        queue_seconds += total * (1.0 - progress / 100.0)
    return {
        **counts,
        "worker_count": 1,
        "active": counts["rendering"],
        "estimated_queue_seconds": round(queue_seconds, 1),
        "estimated_seconds_per_work_unit": round(seconds_per_work, 8),
    }


@app.post("/api/jobs")
async def create_job(
    request: Request,
    html: str = Form(...),
    settings: str = Form(...),
    soundtrack: UploadFile | None = File(default=None),
    turnstile_token: str | None = Form(default=None),
    client_timezone: str = Form(default="Asia/Jakarta"),
    preview_only: bool = Form(default=False),
):
    verify_origin(request)
    remote_ip = request.client.host if request.client else "unknown"
    await verify_turnstile(turnstile_token, remote_ip)
    enforce_submission_rate(remote_ip)
    try:
        free_render_bytes = shutil.disk_usage(RENDER_ROOT).free
    except OSError as exc:
        raise HTTPException(status_code=503, detail="Penyimpanan sementara tidak tersedia.") from exc
    if free_render_bytes < MIN_FREE_RENDER_BYTES:
        raise HTTPException(status_code=507, detail="Penyimpanan render hampir penuh. Coba lagi setelah file sementara kedaluwarsa.")

    if not html.strip():
        raise HTTPException(status_code=422, detail="Blok HTML masih kosong.")
    if len(html.encode("utf-8")) > MAX_HTML_BYTES:
        raise HTTPException(status_code=413, detail=f"HTML terlalu besar. Maksimum {MAX_HTML_BYTES // 1024} KB.")
    try:
        parsed = RenderSettings.model_validate_json(settings)
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail="Pengaturan render tidak valid.") from exc
    motionforge_clear = _is_motionforge_clear_document(html)
    if motionforge_clear:
        if preview_only:
            raise HTTPException(status_code=422, detail="CodeAnimation menggunakan render penuh 1080×1920 @ 60 FPS; Quick Preview tidak didukung.")
        clear_duration = _motionforge_clear_duration(html)
        if clear_duration is None or not (0 < clear_duration <= MAX_DURATION_SECONDS):
            raise HTTPException(status_code=422, detail="META.dur pada HTML CodeAnimation tidak valid atau melebihi 600 detik.")
        parsed.orientation = "portrait"
        parsed.resolution = "1080"
        parsed.fps = 60
        parsed.duration = clear_duration
        parsed.use_audio_duration = False
        parsed.video_fade_in = 0
        parsed.video_fade_out = 0
        parsed.audio_volume = 100
        parsed.audio_fade_in = 0
        parsed.audio_fade_out = 0
    if parsed.resolution not in RESOLUTIONS:
        raise HTTPException(status_code=422, detail="Resolusi tidak didukung.")
    if parsed.fps not in FPS_OPTIONS:
        raise HTTPException(status_code=422, detail="Framerate tidak didukung.")

    timezone_name = (client_timezone or "Asia/Jakarta").strip()[:64]
    try:
        ZoneInfo(timezone_name)
    except (ZoneInfoNotFoundError, ValueError):
        timezone_name = "Asia/Jakarta"

    job_id = uuid.uuid4().hex
    job_access_token = secrets.token_urlsafe(32)
    access_token_hash = hashlib.sha256(job_access_token.encode("utf-8")).hexdigest()
    folder = job_dir(job_id)
    folder.mkdir(parents=True, exist_ok=False)
    html_path = folder / "source.html"
    html_path.write_text(html, encoding="utf-8")
    audio_path: Path | None = None
    try:
        if soundtrack and soundtrack.filename and not motionforge_clear:
            if Path(soundtrack.filename).suffix.lower() != ".mp3":
                raise HTTPException(status_code=415, detail="Soundtrack harus berupa file MP3.")
            audio_path = folder / "soundtrack.mp3"
            size = 0
            with audio_path.open("wb") as target:
                while True:
                    chunk = await soundtrack.read(1024 * 1024)
                    if not chunk:
                        break
                    size += len(chunk)
                    if size > MAX_AUDIO_BYTES:
                        raise HTTPException(status_code=413, detail=f"MP3 terlalu besar. Maksimum {MAX_AUDIO_BYTES // (1024 * 1024)} MB.")
                    target.write(chunk)
            await soundtrack.close()
            if size < 64:
                raise HTTPException(status_code=415, detail="File MP3 kosong atau tidak valid.")
            actual_audio_duration = await asyncio.to_thread(ffprobe_duration, audio_path)
            if parsed.use_audio_duration:
                parsed.duration = actual_audio_duration
        elif motionforge_clear and soundtrack:
            await soundtrack.close()
        elif parsed.use_audio_duration:
            raise HTTPException(status_code=422, detail="Upload soundtrack dulu untuk mengikuti durasinya.")

        if parsed.duration > MAX_DURATION_SECONDS:
            raise HTTPException(status_code=422, detail="Durasi maksimum adalah 600 detik (10 menit).")
        if preview_only:
            parsed.duration = min(5.0, parsed.duration)
            parsed.resolution = str(min(720, int(parsed.resolution)))
            parsed.fps = min(30, parsed.fps)
            for fade_in_name, fade_out_name in (
                ("video_fade_in", "video_fade_out"),
                ("audio_fade_in", "audio_fade_out"),
            ):
                fade_in_value = float(getattr(parsed, fade_in_name))
                fade_out_value = float(getattr(parsed, fade_out_name))
                total_fade = fade_in_value + fade_out_value
                if total_fade > parsed.duration and total_fade > 0:
                    scale = parsed.duration / total_fade
                    setattr(parsed, fade_in_name, fade_in_value * scale)
                    setattr(parsed, fade_out_name, fade_out_value * scale)
        if parsed.video_fade_in + parsed.video_fade_out > parsed.duration:
            raise HTTPException(status_code=422, detail="Total durasi fade video tidak boleh melebihi durasi video.")
        if parsed.audio_fade_in + parsed.audio_fade_out > parsed.duration:
            raise HTTPException(status_code=422, detail="Total durasi fade soundtrack tidak boleh melebihi durasi video.")

        with db() as connection:
            connection.execute("BEGIN IMMEDIATE")
            queued = connection.execute(
                "SELECT COUNT(*) FROM jobs WHERE status IN ('queued','rendering','cancelling')"
            ).fetchone()[0]
            if queued >= MAX_QUEUE_SIZE:
                raise HTTPException(status_code=429, detail="Antrean sedang penuh. Coba lagi beberapa saat.")
            now = time.time()
            connection.execute(
                "INSERT OR IGNORE INTO job_counters (name, value) VALUES ('user_number', 0)"
            )
            connection.execute(
                "UPDATE job_counters SET value = value + 1 WHERE name = 'user_number'"
            )
            user_number = connection.execute(
                "SELECT value FROM job_counters WHERE name = 'user_number'"
            ).fetchone()[0]
            queue_number = queued + 1
            connection.execute(
                """INSERT INTO jobs (
                    id,status,created_at,progress,message,settings_json,html_path,audio_path,client_ip,
                    user_number,queue_number,client_timezone,priority,is_preview,access_token_hash
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    job_id, "queued", now, 0, "Masuk antrean", parsed.model_dump_json(),
                    str(html_path), str(audio_path) if audio_path else None, remote_ip,
                    user_number, queue_number, timezone_name, 0, 1 if preview_only else 0, access_token_hash,
                ),
            )
            enqueue_webhook_event(connection, job_id, "queued", now)
            record_job_event(
                connection,
                job_id,
                "queued",
                "Quick Preview masuk antrean." if preview_only else "Render penuh masuk antrean.",
            )
    except Exception:
        remove_job_files(job_id)
        raise

    with db() as connection:
        row = connection.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
    created_payload = public_job(row)
    # The raw owner token is returned once. Only its SHA-256 hash is stored server-side.
    created_payload["access_token"] = job_access_token
    return JSONResponse(created_payload, status_code=202)


@app.get("/api/jobs/{job_id}")
async def get_job(job_id: str, request: Request):
    with db() as connection:
        row = connection.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Job tidak ditemukan atau sudah dihapus.")
    require_job_access(request, row)
    return public_job(row)


@app.get("/api/jobs/{job_id}/logs")
async def get_job_logs(job_id: str, request: Request):
    with db() as connection:
        exists = connection.execute("SELECT id, access_token_hash FROM jobs WHERE id = ?", (job_id,)).fetchone()
        if not exists:
            raise HTTPException(status_code=404, detail="Riwayat job tidak ditemukan atau sudah dihapus.")
        require_job_access(request, exists)
        rows = connection.execute(
            "SELECT id, created_at, level, event_type, detail FROM job_events WHERE job_id = ? ORDER BY id DESC LIMIT 80",
            (job_id,),
        ).fetchall()
    return {"job_id": job_id, "logs": [dict(row) for row in reversed(rows)]}


@app.post("/api/jobs/{job_id}/priority")
async def update_job_priority(job_id: str, request: Request, body: PriorityUpdate):
    if body.priority not in {-1, 0, 1}:
        raise HTTPException(status_code=422, detail="Prioritas harus -1, 0, atau 1.")
    with db() as connection:
        row = connection.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Job tidak ditemukan atau sudah dihapus.")
        require_job_access(request, row)
        if row["status"] != "queued":
            raise HTTPException(status_code=409, detail="Prioritas hanya bisa diubah saat job masih mengantre.")
        connection.execute("UPDATE jobs SET priority = ? WHERE id = ?", (body.priority, job_id))
        label = {-1: "Rendah", 0: "Normal", 1: "Tinggi"}[body.priority]
        record_job_event(connection, job_id, "priority", f"Prioritas antrean diubah menjadi {label}.")
        updated = connection.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
    return public_job(updated)


@app.delete("/api/jobs/{job_id}")
async def cancel_job(job_id: str, request: Request):
    with db() as connection:
        row = connection.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Job tidak ditemukan atau sudah dihapus.")
        require_job_access(request, row)
        if row["status"] in {"done", "failed", "cancelled"}:
            return public_job(row)
        if row["status"] == "queued":
            cancelled_at = time.time()
            connection.execute(
                "UPDATE jobs SET status = 'cancelled', message = 'Render dibatalkan', finished_at = ?, expires_at = ? WHERE id = ?",
                (cancelled_at, cancelled_at + 86400, job_id),
            )
            enqueue_webhook_event(connection, job_id, "finished", cancelled_at)
            record_job_event(connection, job_id, "cancelled", "Job dibatalkan sebelum render dimulai.", "warning")
        elif row["status"] == "rendering":
            connection.execute(
                "UPDATE jobs SET status = 'cancelling', message = 'Membatalkan render…' WHERE id = ?",
                (job_id,),
            )
            record_job_event(connection, job_id, "cancelling", "Permintaan pembatalan diterima.", "warning")
        elif row["status"] == "cancelling":
            pass
    with db() as connection:
        updated = connection.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
    return public_job(updated)


def release_job_download(job_id: str) -> None:
    with db() as connection:
        connection.execute(
            "UPDATE jobs SET active_downloads = MAX(0, COALESCE(active_downloads, 0) - 1) WHERE id = ?",
            (job_id,),
        )


@app.delete("/api/jobs/{job_id}/result")
async def delete_job_result(job_id: str, request: Request):
    """Delete only this job's render files; an atomic lease prevents download races."""
    output_path: Path | None = None
    with db() as connection:
        connection.execute("BEGIN IMMEDIATE")
        row = connection.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Hasil render tidak ditemukan atau sudah dihapus.")
        require_job_access(request, row)
        if row["status"] not in {"done", "failed", "cancelled"}:
            raise HTTPException(status_code=409, detail="Render yang masih berjalan tidak bisa dihapus sebagai hasil.")
        if int(row["active_downloads"] or 0) > 0:
            raise HTTPException(status_code=409, detail="File sedang diunduh. Coba hapus lagi setelah download selesai.")

        output_path = job_output_file(job_id)
        # Mark first while holding the SQLite write lock. New download leases
        # require cleanup_requested=0, so no transfer can start during deletion.
        connection.execute(
            "UPDATE jobs SET cleanup_requested = 1, output_path = NULL WHERE id = ?",
            (job_id,),
        )

    if output_path:
        try:
            output_path.unlink(missing_ok=True)
        except OSError as exc:
            with db() as connection:
                connection.execute(
                    "UPDATE jobs SET cleanup_requested = 0, output_path = ? WHERE id = ?",
                    (str(output_path), job_id),
                )
            raise HTTPException(status_code=500, detail="File hasil belum dapat dihapus. Coba lagi.") from exc

    remove_directory = False
    with db() as connection:
        pending = connection.execute(
            "SELECT COUNT(*) FROM webhook_outbox WHERE job_id = ? AND sent_at IS NULL AND attempts < ?",
            (job_id, MAX_WEBHOOK_ATTEMPTS),
        ).fetchone()[0]
        if not pending:
            connection.execute("DELETE FROM webhook_outbox WHERE job_id = ?", (job_id,))
            connection.execute("DELETE FROM job_events WHERE job_id = ?", (job_id,))
            connection.execute("DELETE FROM jobs WHERE id = ?", (job_id,))
            remove_directory = True
    if remove_directory:
        remove_job_files(job_id)
    return {"deleted": True, "job_id": job_id}


@app.get("/api/jobs/{job_id}/download")
async def download_job(job_id: str, request: Request, background_tasks: BackgroundTasks):
    with db() as connection:
        row = connection.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Job tidak ditemukan atau sudah dihapus.")
        require_job_access(request, row)
        if row["status"] != "done":
            raise HTTPException(status_code=409, detail="MP4 belum siap diunduh.")
        if row["expires_at"] is not None and float(row["expires_at"]) <= time.time():
            raise HTTPException(status_code=410, detail="Masa penyimpanan 24 jam sudah berakhir.")
        output_path = job_output_file(job_id) if row["output_path"] else None
        if not output_path or not output_path.is_file():
            raise HTTPException(status_code=404, detail="File MP4 ini sudah tidak tersedia.")
        locked = connection.execute(
            "UPDATE jobs SET active_downloads = COALESCE(active_downloads, 0) + 1 "
            "WHERE id = ? AND status = 'done' AND (expires_at IS NULL OR expires_at > ?) "
            "AND cleanup_requested = 0",
            (job_id, time.time()),
        )
        if locked.rowcount != 1:
            raise HTTPException(status_code=410, detail="File sudah kedaluwarsa atau sedang dihapus.")

    # If the output vanished between validation and lease acquisition, release the lease.
    if not output_path.is_file():
        release_job_download(job_id)
        raise HTTPException(status_code=404, detail="File MP4 ini sudah tidak tersedia.")
    background_tasks.add_task(release_job_download, job_id)
    return FileResponse(
        output_path,
        media_type="video/mp4",
        filename=f"MotionForge-{job_id[:8]}.mp4",
        headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"},
        background=background_tasks,
    )
