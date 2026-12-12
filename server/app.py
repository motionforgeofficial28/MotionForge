from __future__ import annotations

import asyncio
import json
import os
import hmac
import logging
import secrets
import shutil
import sqlite3
import subprocess
import time
import uuid
import math
from collections import defaultdict, deque
from contextlib import ExitStack, contextmanager
from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from typing import Iterator, Literal

import httpx
from fastapi import BackgroundTasks, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, StreamingResponse
from starlette.types import ASGIApp, Receive, Scope, Send
from pydantic import BaseModel, Field, ValidationError

from .renderer import render_video
from .google_drive import GoogleDrive, GoogleDriveError

ROOT = Path(__file__).resolve().parent.parent
RENDER_ROOT = Path(os.getenv("RENDER_DIR", str(ROOT / "web" / "renders_temp"))).resolve()
DATA_ROOT = Path(os.getenv("DATA_DIR", str(ROOT / "data"))).resolve()
DB_PATH = DATA_ROOT / "motionforge.sqlite3"
MAX_HTML_BYTES = int(os.getenv("MAX_HTML_BYTES", "524288"))
MAX_AUDIO_BYTES = int(os.getenv("MAX_AUDIO_BYTES", str(30 * 1024 * 1024)))
MAX_DURATION_SECONDS = 600
MAX_QUEUE_SIZE = int(os.getenv("MAX_QUEUE_SIZE", "12"))
MAX_JOBS_PER_IP_HOUR = int(os.getenv("MAX_JOBS_PER_IP_HOUR", "12"))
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
    allow_headers=["Content-Type", "X-Turnstile-Token", "X-MotionForge-Setup-Key"],
    max_age=600,
)

_ip_submissions: dict[str, deque[float]] = defaultdict(deque)
_worker_task: asyncio.Task | None = None
_heartbeat_task: asyncio.Task | None = None
_webhook_task: asyncio.Task | None = None
_drive_task: asyncio.Task | None = None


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
            "drive_file_id": "ALTER TABLE jobs ADD COLUMN drive_file_id TEXT",
            "drive_upload_status": "ALTER TABLE jobs ADD COLUMN drive_upload_status TEXT NOT NULL DEFAULT 'local'",
            "drive_upload_attempts": "ALTER TABLE jobs ADD COLUMN drive_upload_attempts INTEGER NOT NULL DEFAULT 0",
            "drive_upload_next_attempt_at": "ALTER TABLE jobs ADD COLUMN drive_upload_next_attempt_at REAL NOT NULL DEFAULT 0",
            "drive_uploaded_at": "ALTER TABLE jobs ADD COLUMN drive_uploaded_at REAL",
            "drive_upload_error": "ALTER TABLE jobs ADD COLUMN drive_upload_error TEXT",
            "drive_output_size_bytes": "ALTER TABLE jobs ADD COLUMN drive_output_size_bytes INTEGER",
            "drive_delete_pending": "ALTER TABLE jobs ADD COLUMN drive_delete_pending INTEGER NOT NULL DEFAULT 0",
            "drive_delete_requested_at": "ALTER TABLE jobs ADD COLUMN drive_delete_requested_at REAL NOT NULL DEFAULT 0",
            "drive_download_active": "ALTER TABLE jobs ADD COLUMN drive_download_active INTEGER NOT NULL DEFAULT 0",
        }
        for column, statement in migrations.items():
            if column not in columns:
                connection.execute(statement)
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
        connection.execute("CREATE INDEX IF NOT EXISTS idx_jobs_drive_upload ON jobs(status, drive_upload_status, drive_upload_next_attempt_at)")
        connection.execute("""
            CREATE TABLE IF NOT EXISTS google_drive_oauth_states (
                state TEXT PRIMARY KEY,
                created_at REAL NOT NULL
            )
        """)
        if not recover_interrupted:
            # If the API was restarted during a cloud upload, retry it safely. The
            # Drive uploader tags each file with its job ID to avoid duplicate files.
            connection.execute(
                "UPDATE jobs SET drive_upload_status = 'retry', drive_upload_next_attempt_at = 0, expires_at = NULL WHERE drive_upload_status = 'uploading'"
            )
            connection.execute(
                "UPDATE jobs SET expires_at = NULL WHERE status = 'done' AND output_path IS NOT NULL AND drive_file_id IS NULL AND drive_upload_status IN ('local','pending','retry')"
            )
            # An interrupted stream must not leave a transfer counter behind.
            connection.execute("UPDATE jobs SET drive_download_active = 0")
            # Older releases set drive_delete_pending after the first download.
            # Clear those legacy marks, but retain explicit user delete requests.
            connection.execute("UPDATE jobs SET drive_delete_pending = 0 WHERE drive_file_id IS NOT NULL AND drive_delete_requested_at <= 0")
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
    shutil.rmtree(job_dir(job_id), ignore_errors=True)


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


def cleanup_expired() -> None:
    now = time.time()
    with db() as connection:
        rows = connection.execute(
            """SELECT j.id FROM jobs j
               WHERE j.expires_at IS NOT NULL AND j.expires_at <= ?
                 AND j.status IN ('done','failed','cancelled')
                 AND j.drive_file_id IS NULL
                 AND NOT (j.status = 'done' AND j.output_path IS NOT NULL AND j.drive_upload_status IN ('local','pending','retry','uploading'))
                 AND NOT EXISTS (
                     SELECT 1 FROM webhook_outbox w
                     WHERE w.job_id = j.id AND w.sent_at IS NULL AND w.attempts < ?
                 )""",
            (now, MAX_WEBHOOK_ATTEMPTS),
        ).fetchall()
        for row in rows:
            remove_job_files(row["id"])
            connection.execute("DELETE FROM webhook_outbox WHERE job_id = ?", (row["id"],))
            connection.execute("DELETE FROM job_events WHERE job_id = ?", (row["id"],))
            connection.execute("DELETE FROM jobs WHERE id = ?", (row["id"],))


# Google Drive storage is managed by the network-enabled API process only.
def _drive_setup_key(request: Request) -> None:
    expected = os.getenv("GOOGLE_DRIVE_SETUP_KEY", "").strip()
    supplied = request.headers.get("X-MotionForge-Setup-Key", "").strip()
    if not expected:
        raise HTTPException(status_code=503, detail="Set GOOGLE_DRIVE_SETUP_KEY in the API .env before using Drive administration endpoints.")
    if not supplied or not hmac.compare_digest(supplied, expected):
        raise HTTPException(status_code=403, detail="Setup key tidak valid.")


def _drive_schedule_local_jobs() -> None:
    """Queue completed local MP4s for upload after OAuth is available."""
    with db() as connection:
        connection.execute(
            """UPDATE jobs SET drive_upload_status = 'pending', drive_upload_next_attempt_at = 0, expires_at = NULL
               WHERE status = 'done' AND output_path IS NOT NULL AND drive_file_id IS NULL
                 AND drive_upload_status = 'local'"""
        )

def _drive_claim_upload() -> dict | None:
    now = time.time()
    with db() as connection:
        connection.execute("BEGIN IMMEDIATE")
        row = connection.execute(
            """SELECT * FROM jobs
               WHERE status = 'done' AND output_path IS NOT NULL AND drive_file_id IS NULL
                 AND drive_upload_status IN ('pending','retry')
                 AND drive_upload_next_attempt_at <= ?
               ORDER BY finished_at ASC LIMIT 1""",
            (now,),
        ).fetchone()
        if not row:
            connection.commit()
            return None
        connection.execute(
            "UPDATE jobs SET drive_upload_status = 'uploading', drive_upload_attempts = drive_upload_attempts + 1, drive_upload_error = NULL, expires_at = NULL WHERE id = ?",
            (row["id"],),
        )
        claimed = connection.execute("SELECT * FROM jobs WHERE id = ?", (row["id"],)).fetchone()
        record_job_event(connection, row["id"], "drive_upload", "Mengunggah MP4 ke penyimpanan sementara Google Drive.")
        connection.commit()
        return dict(claimed)

def _drive_upload_failed(job: dict, exc: Exception) -> None:
    now = time.time()
    attempts = int(job.get("drive_upload_attempts") or 1)
    delay = min(3600, 15 * (2 ** min(max(0, attempts - 1), 8)))
    error_name = type(exc).__name__[:80]
    with db() as connection:
        connection.execute(
            """UPDATE jobs SET drive_upload_status = 'retry', drive_upload_next_attempt_at = ?,
               drive_upload_error = ?, expires_at = NULL WHERE id = ? AND drive_upload_status = 'uploading'""",
            (now + delay, error_name, job["id"]),
        )
        record_job_event(connection, job["id"], "drive_upload_retry", f"Upload Drive gagal ({error_name}); akan dicoba ulang.", "warning")

def _drive_upload_succeeded(job: dict, drive_file_id: str, drive: GoogleDrive) -> None:
    output_path = Path(job["output_path"])
    size = int(job.get("drive_output_size_bytes") or (output_path.stat().st_size if output_path.is_file() else 0))
    uploaded_at = time.time()
    with db() as connection:
        updated = connection.execute(
            """UPDATE jobs SET drive_file_id = ?, drive_upload_status = 'uploaded', drive_uploaded_at = ?,\n               drive_output_size_bytes = ?, drive_upload_error = NULL, output_path = NULL,\n               expires_at = ?, message = 'MP4 siap diunduh dari Google Drive'\n               WHERE id = ? AND drive_upload_status = 'uploading'""",
            (drive_file_id, uploaded_at, size, uploaded_at + 86400, job["id"]),
        )
        if updated.rowcount:
            record_job_event(connection, job["id"], "drive_uploaded", "Upload MP4 terverifikasi. Salinan lokal dihapus; file Drive kedaluwarsa 24 jam setelah upload.", "success")
    if updated.rowcount:
        try:
            output_path.unlink(missing_ok=True)
        except OSError:
            logging.getLogger(__name__).warning("Could not remove the local MP4 after verified Drive upload.")
    else:
        # The job was removed or changed while the upload was finishing; do not
        # leave an orphaned cloud file behind.
        try:
            drive.delete_file(drive_file_id)
        except GoogleDriveError:
            logging.getLogger(__name__).warning("An unclaimed MotionForge Drive upload could not be deleted immediately.")


def _drive_cleanup_expired(drive: GoogleDrive) -> None:
    now = time.time()
    with db() as connection:
        rows = connection.execute(
            """SELECT id, drive_file_id FROM jobs WHERE drive_file_id IS NOT NULL\n               AND drive_download_active = 0\n               AND (drive_delete_requested_at > 0 OR (expires_at IS NOT NULL AND expires_at <= ?))\n               ORDER BY expires_at ASC LIMIT 20""",
            (now,),
        ).fetchall()
    for row in rows:
        job_id = str(row["id"])
        file_id = str(row["drive_file_id"])
        try:
            drive.delete_file(file_id)
        except GoogleDriveError:
            logging.getLogger(__name__).warning("Temporary Google Drive cleanup will be retried for a MotionForge job.")
            continue
        with db() as connection:
            connection.execute(
                "UPDATE jobs SET drive_file_id = NULL, drive_delete_pending = 0, drive_delete_requested_at = 0, drive_upload_status = 'expired' WHERE id = ? AND drive_file_id = ?",
                (job_id, file_id),
            )
            record_job_event(connection, job_id, "drive_deleted", "File sementara di Google Drive dihapus.", "success")
        # Existing webhook-aware cleanup still decides when job metadata and
        # retained source.html/soundtrack.mp3 can be removed.
        delete_downloaded_job(job_id)


def _drive_sync_once() -> None:
    drive = GoogleDrive()
    if not drive.configured() or not drive.connected():
        return
    _drive_schedule_local_jobs()
    job = _drive_claim_upload()
    if job:
        try:
            output_path = Path(job["output_path"])
            if not output_path.is_file():
                raise GoogleDriveError("Local MP4 disappeared before Drive upload.")
            file_id = drive.upload_file(output_path, str(job["id"]))
            _drive_upload_succeeded(job, file_id, drive)
        except Exception as exc:
            _drive_upload_failed(job, exc)
            logging.getLogger(__name__).warning("MotionForge Google Drive upload failed; local MP4 retained for retry (%s).", type(exc).__name__)
    _drive_cleanup_expired(drive)


async def drive_storage_loop() -> None:
    while True:
        try:
            await asyncio.to_thread(_drive_sync_once)
        except Exception as exc:
            logging.getLogger(__name__).warning("MotionForge Drive maintenance cycle failed (%s).", type(exc).__name__)
        await asyncio.sleep(5)


def _release_drive_download(job_id: str, drive_file_id: str) -> None:
    """Release one active stream; keep the MP4 available until its 24-hour expiry."""
    with db() as connection:
        connection.execute(
            "UPDATE jobs SET drive_download_active = CASE WHEN drive_download_active > 0 THEN drive_download_active - 1 ELSE 0 END WHERE id = ? AND drive_file_id = ?",
            (job_id, drive_file_id),
        )


def _complete_drive_download(job_id: str, drive_file_id: str) -> None:
    """Record a completed transfer without deleting the temporary Drive file."""
    with db() as connection:
        row = connection.execute("SELECT drive_file_id FROM jobs WHERE id = ?", (job_id,)).fetchone()
        if row and row["drive_file_id"] == drive_file_id:
            record_job_event(connection, job_id, "drive_downloaded", "MP4 berhasil dikirim dan tetap tersedia sampai masa 24 jam berakhir.", "success")
    _release_drive_download(job_id, drive_file_id)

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
        raise HTTPException(status_code=503, detail="Turnstile belum dikonfigurasi di server.")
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
        "expires_at": row["expires_at"],
    }
    if row["status"] == "done":
        output = Path(row["output_path"]) if row["output_path"] else None
        local_ready = bool(output and output.is_file())
        drive_ready = bool(row["drive_file_id"]) and not bool(row["drive_delete_pending"])
        uploading = str(row["drive_upload_status"] or "local") == "uploading"
        payload["storage_ready"] = bool(drive_ready or (local_ready and not uploading))
        payload["downloaded"] = str(row["drive_upload_status"] or "") == "downloaded"
        payload["storage_expired"] = str(row["drive_upload_status"] or "") == "expired"
        payload["storage_backend"] = "google_drive" if drive_ready else ("uploading" if uploading else "local")
        payload["file_size"] = (row["drive_output_size_bytes"] if drive_ready else (output.stat().st_size if local_ready else None))
        if payload["storage_ready"]:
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
    global _worker_task, _heartbeat_task, _webhook_task, _drive_task
    init_db(recover_interrupted=RUN_WORKER)
    _webhook_task = asyncio.create_task(webhook_dispatcher_loop())
    if not RUN_WORKER:
        _drive_task = asyncio.create_task(drive_storage_loop())
    if RUN_WORKER:
        _worker_task = asyncio.create_task(worker_loop())
        _heartbeat_task = asyncio.create_task(worker_heartbeat_loop())


@app.on_event("shutdown")
async def shutdown() -> None:
    global _worker_task, _heartbeat_task, _webhook_task, _drive_task
    for task in (_worker_task, _heartbeat_task, _webhook_task, _drive_task):
        if task:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass


@app.post("/api/google-drive/connect")
async def google_drive_connect(request: Request):
    _drive_setup_key(request)
    drive = GoogleDrive()
    try:
        if not drive.configured():
            raise GoogleDriveError("Google Drive OAuth credentials are not configured.")
        state = secrets.token_urlsafe(36)
        authorization_url = drive.authorization_url(state)
    except GoogleDriveError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    with db() as connection:
        connection.execute("DELETE FROM google_drive_oauth_states WHERE created_at <= ?", (time.time() - 900,))
        connection.execute("INSERT INTO google_drive_oauth_states (state, created_at) VALUES (?, ?)", (state, time.time()))
    return {"authorization_url": authorization_url, "redirect_uri": drive.redirect_uri}


@app.get("/api/google-drive/callback", response_class=HTMLResponse)
async def google_drive_callback(code: str | None = None, state: str | None = None, error: str | None = None):
    if error:
        return HTMLResponse("<h2>MotionForge Google Drive connection was not completed.</h2><p>You can close this tab and try connecting again.</p>", status_code=400)
    if not code or not state:
        raise HTTPException(status_code=400, detail="OAuth callback is missing its code or state.")
    with db() as connection:
        saved = connection.execute("SELECT created_at FROM google_drive_oauth_states WHERE state = ?", (state,)).fetchone()
        connection.execute("DELETE FROM google_drive_oauth_states WHERE state = ?", (state,))
    if not saved or time.time() - float(saved["created_at"]) > 900:
        raise HTTPException(status_code=400, detail="OAuth state is invalid or expired. Start the connection flow again.")
    try:
        drive = GoogleDrive()
        drive.exchange_code(code)
        drive.ensure_storage_folder()
    except GoogleDriveError as exc:
        logging.getLogger(__name__).warning("Google Drive OAuth callback failed (%s).", type(exc).__name__)
        return HTMLResponse("<h2>MotionForge could not finish connecting Google Drive.</h2><p>Check the OAuth redirect URI and try again.</p>", status_code=502)
    return HTMLResponse("<h2>Google Drive connected to MotionForge.</h2><p>Temporary render uploads are now enabled. You can close this tab.</p>")


@app.get("/api/google-drive/status")
async def google_drive_status(request: Request):
    _drive_setup_key(request)
    drive = GoogleDrive()
    configured = drive.configured()
    connected = await asyncio.to_thread(drive.connected) if configured else False
    folder_ready = False
    if connected:
        try:
            await asyncio.to_thread(drive.ensure_storage_folder)
            folder_ready = True
        except GoogleDriveError as exc:
            logging.getLogger(__name__).warning("Google Drive folder check failed (%s).", type(exc).__name__)
    with db() as connection:
        counts = {
            "pending_uploads": connection.execute("SELECT COUNT(*) FROM jobs WHERE drive_upload_status IN ('pending','retry','uploading') AND status = 'done'").fetchone()[0],
            "stored_files": connection.execute("SELECT COUNT(*) FROM jobs WHERE drive_file_id IS NOT NULL").fetchone()[0],
        }
    return {"configured": configured, "connected": connected, "folder_ready": folder_ready, "folder_name": "Temporary Video Render", **counts}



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
    return {**counts, "worker_count": 1, "active": counts["rendering"]}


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

    if not html.strip():
        raise HTTPException(status_code=422, detail="Blok HTML masih kosong.")
    if len(html.encode("utf-8")) > MAX_HTML_BYTES:
        raise HTTPException(status_code=413, detail=f"HTML terlalu besar. Maksimum {MAX_HTML_BYTES // 1024} KB.")
    try:
        parsed = RenderSettings.model_validate_json(settings)
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail="Pengaturan render tidak valid.") from exc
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
    folder = job_dir(job_id)
    folder.mkdir(parents=True, exist_ok=False)
    html_path = folder / "source.html"
    html_path.write_text(html, encoding="utf-8")
    audio_path: Path | None = None
    try:
        if soundtrack and soundtrack.filename:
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
                    user_number,queue_number,client_timezone,priority,is_preview
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    job_id, "queued", now, 0, "Masuk antrean", parsed.model_dump_json(),
                    str(html_path), str(audio_path) if audio_path else None, remote_ip,
                    user_number, queue_number, timezone_name, 0, 1 if preview_only else 0,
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
    return JSONResponse(public_job(row), status_code=202)


@app.get("/api/jobs/{job_id}")
async def get_job(job_id: str):
    with db() as connection:
        row = connection.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Job tidak ditemukan atau sudah dihapus.")
    return public_job(row)


@app.get("/api/jobs/{job_id}/logs")
async def get_job_logs(job_id: str):
    with db() as connection:
        exists = connection.execute("SELECT id FROM jobs WHERE id = ?", (job_id,)).fetchone()
        if not exists:
            raise HTTPException(status_code=404, detail="Riwayat job tidak ditemukan atau sudah dihapus.")
        rows = connection.execute(
            "SELECT id, created_at, level, event_type, detail FROM job_events WHERE job_id = ? ORDER BY id DESC LIMIT 80",
            (job_id,),
        ).fetchall()
    return {"job_id": job_id, "logs": [dict(row) for row in reversed(rows)]}


@app.post("/api/jobs/{job_id}/priority")
async def update_job_priority(job_id: str, body: PriorityUpdate):
    if body.priority not in {-1, 0, 1}:
        raise HTTPException(status_code=422, detail="Prioritas harus -1, 0, atau 1.")
    with db() as connection:
        row = connection.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Job tidak ditemukan atau sudah dihapus.")
        if row["status"] != "queued":
            raise HTTPException(status_code=409, detail="Prioritas hanya bisa diubah saat job masih mengantre.")
        connection.execute("UPDATE jobs SET priority = ? WHERE id = ?", (body.priority, job_id))
        label = {-1: "Rendah", 0: "Normal", 1: "Tinggi"}[body.priority]
        record_job_event(connection, job_id, "priority", f"Prioritas antrean diubah menjadi {label}.")
        updated = connection.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
    return public_job(updated)

@app.delete("/api/jobs/{job_id}")
async def cancel_job(job_id: str):
    with db() as connection:
        row = connection.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Job tidak ditemukan atau sudah dihapus.")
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


def delete_downloaded_job(job_id: str) -> None:
    should_remove_files = False
    with db() as connection:
        pending = connection.execute(
            "SELECT COUNT(*) FROM webhook_outbox WHERE job_id = ? AND sent_at IS NULL AND attempts < ?",
            (job_id, MAX_WEBHOOK_ATTEMPTS),
        ).fetchone()[0]
        if pending:
            connection.execute("UPDATE jobs SET cleanup_requested = 1 WHERE id = ?", (job_id,))
        else:
            connection.execute("DELETE FROM webhook_outbox WHERE job_id = ?", (job_id,))
            connection.execute("DELETE FROM job_events WHERE job_id = ?", (job_id,))
            connection.execute("DELETE FROM jobs WHERE id = ?", (job_id,))
            should_remove_files = True
    if should_remove_files:
        remove_job_files(job_id)


@app.delete("/api/jobs/{job_id}/result")
async def delete_job_result(job_id: str):
    """Delete exactly one render result and its own Drive file, never a shared folder."""
    with db() as connection:
        connection.execute("BEGIN IMMEDIATE")
        row = connection.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
        if not row:
            connection.commit()
            return {"deleted": True, "already_deleted": True, "scope": "job"}
        if row["status"] in {"queued", "rendering", "cancelling"}:
            connection.rollback()
            raise HTTPException(status_code=409, detail="Render yang masih berjalan tidak bisa dihapus sebagai hasil.")
        if str(row["drive_upload_status"] or "") == "uploading":
            connection.rollback()
            raise HTTPException(status_code=409, detail="MP4 masih dipindahkan ke penyimpanan sementara. Coba lagi setelah proses selesai.")

        drive_file_id = str(row["drive_file_id"]) if row["drive_file_id"] else None
        active_downloads = int(row["drive_download_active"] or 0)
        output_path = str(row["output_path"]) if row["output_path"] else None
        if drive_file_id:
            # Mark only this job's file for deletion; this blocks new downloads.
            connection.execute(
                "UPDATE jobs SET drive_delete_pending = 1, drive_delete_requested_at = ? WHERE id = ? AND drive_file_id = ?",
                (time.time(), job_id, drive_file_id),
            )
        else:
            # Stop the per-job uploader from claiming this local MP4 after this request.
            connection.execute(
                "UPDATE jobs SET drive_upload_status = 'deleted', output_path = NULL WHERE id = ? AND drive_file_id IS NULL",
                (job_id,),
            )
        connection.commit()

    if drive_file_id:
        if active_downloads > 0:
            return JSONResponse({"deleted": False, "pending": True, "scope": "job"}, status_code=202)
        try:
            drive = GoogleDrive()
            await asyncio.to_thread(drive.delete_file, drive_file_id)
        except GoogleDriveError:
            # Leave the per-job delete flag set. The API maintenance loop retries this exact ID.
            return JSONResponse({"deleted": False, "pending": True, "scope": "job"}, status_code=202)
        with db() as connection:
            connection.execute(
                "UPDATE jobs SET drive_file_id = NULL, drive_delete_pending = 0, drive_delete_requested_at = 0, drive_upload_status = 'deleted', output_path = NULL WHERE id = ? AND drive_file_id = ?",
                (job_id, drive_file_id),
            )
            record_job_event(connection, job_id, "drive_deleted_by_user", "Hasil render ini dihapus dari penyimpanan sementara.", "success")

    if output_path:
        try:
            Path(output_path).unlink(missing_ok=True)
        except OSError:
            logging.getLogger(__name__).warning("Could not remove a local MP4 after a per-job delete request.")
    delete_downloaded_job(job_id)
    return {"deleted": True, "pending": False, "scope": "job"}


@app.get("/api/jobs/{job_id}/download")
async def download_job(job_id: str):
    with db() as connection:
        row = connection.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
    if not row or row["status"] != "done":
        raise HTTPException(status_code=409, detail="MP4 belum siap atau sudah tidak tersedia.")

    drive_file_id = row["drive_file_id"]
    if drive_file_id:
        if row["drive_delete_pending"]:
            raise HTTPException(status_code=409, detail="File sedang dihapus atau sudah tidak tersedia.")
        if row["expires_at"] is not None and float(row["expires_at"]) <= time.time():
            raise HTTPException(status_code=410, detail="Masa penyimpanan MP4 di Google Drive sudah berakhir.")
        drive = GoogleDrive()
        try:
            token = await asyncio.to_thread(drive.access_token)
        except GoogleDriveError as exc:
            raise HTTPException(status_code=503, detail="Google Drive sementara tidak dapat diakses. Coba lagi setelah koneksi Drive dipulihkan.") from exc

        # Claim the transfer before opening the remote stream so expiry cleanup
        # cannot delete the file while Google is preparing the response.
        with db() as connection:
            claimed = connection.execute(
                "UPDATE jobs SET drive_download_active = drive_download_active + 1 WHERE id = ? AND drive_file_id = ? AND drive_delete_pending = 0 AND (expires_at IS NULL OR expires_at > ?)",
                (job_id, drive_file_id, time.time()),
            )
        if claimed.rowcount != 1:
            raise HTTPException(status_code=409, detail="File sedang dihapus atau sudah kedaluwarsa.")

        client = httpx.AsyncClient(timeout=httpx.Timeout(connect=20.0, read=300.0, write=60.0, pool=20.0))
        request = client.build_request(
            "GET",
            f"https://www.googleapis.com/drive/v3/files/{drive_file_id}",
            params={"alt": "media"},
            headers={"Authorization": f"Bearer {token}"},
        )
        response = None
        try:
            response = await client.send(request, stream=True)
            if response.status_code == 401:
                await response.aclose()
                token = await asyncio.to_thread(drive.access_token, True)
                request = client.build_request(
                    "GET",
                    f"https://www.googleapis.com/drive/v3/files/{drive_file_id}",
                    params={"alt": "media"},
                    headers={"Authorization": f"Bearer {token}"},
                )
                response = await client.send(request, stream=True)
            if response.status_code != 200:
                status_code = response.status_code
                await response.aread()
                raise HTTPException(status_code=502, detail=f"Google Drive gagal mengirim MP4 (HTTP {status_code}).")
        except HTTPException:
            if response is not None:
                await response.aclose()
            await client.aclose()
            await asyncio.to_thread(_release_drive_download, job_id, str(drive_file_id))
            raise
        except Exception as exc:
            if response is not None:
                await response.aclose()
            await client.aclose()
            await asyncio.to_thread(_release_drive_download, job_id, str(drive_file_id))
            raise HTTPException(status_code=502, detail="Tidak dapat membuka stream MP4 dari Google Drive.") from exc

        async def drive_body():
            complete = False
            try:
                async for chunk in response.aiter_bytes(1024 * 1024):
                    yield chunk
                complete = True
            finally:
                await response.aclose()
                await client.aclose()
                if complete:
                    await asyncio.to_thread(_complete_drive_download, job_id, str(drive_file_id))
                else:
                    await asyncio.to_thread(_release_drive_download, job_id, str(drive_file_id))

        headers = {"Content-Disposition": f'attachment; filename="MotionForge-{job_id[:8]}.mp4"'}
        if row["drive_output_size_bytes"]:
            headers["Content-Length"] = str(int(row["drive_output_size_bytes"]))
        return StreamingResponse(drive_body(), media_type="video/mp4", headers=headers)

    output_path = Path(row["output_path"]) if row["output_path"] else None
    if not output_path or not output_path.is_file():
        if str(row["drive_upload_status"] or "") == "uploading":
            raise HTTPException(status_code=425, detail="MP4 sedang diunggah ke Google Drive. Coba download lagi sebentar.")
        raise HTTPException(status_code=404, detail="File MP4 sudah tidak tersedia.")
    if str(row["drive_upload_status"] or "") == "uploading":
        raise HTTPException(status_code=425, detail="MP4 sedang dipindahkan ke Google Drive. Coba download lagi sebentar.")
    # Do not remove the local fallback after a download: keep it available until
    # a verified Drive upload succeeds and the API deletes the local MP4.
    return FileResponse(
        output_path,
        media_type="video/mp4",
        filename=f"MotionForge-{job_id[:8]}.mp4",
    )
