"""Google Drive OAuth and resumable-upload helpers for MotionForge.

Only the API container imports and uses this module. The isolated render worker
never receives the OAuth credentials or a network route.
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
from pathlib import Path
from typing import Any

import httpx

SCOPES = ["https://www.googleapis.com/auth/drive.file"]
DRIVE_API = "https://www.googleapis.com/drive/v3"
DRIVE_UPLOAD_API = "https://www.googleapis.com/upload/drive/v3"
FOLDER_NAME = "Temporary Video Render"
CHUNK_SIZE = 8 * 1024 * 1024  # 8 MiB; a multiple of Google's 256 KiB chunk unit.
_TOKEN_LOCK = threading.RLock()


class GoogleDriveError(RuntimeError):
    """A sanitized Google Drive integration error."""


class GoogleDrive:
    def __init__(self) -> None:
        self.credentials_path = Path(
            os.getenv("GOOGLE_DRIVE_CREDENTIALS_FILE", "/run/secrets/google-drive/credentials.json")
        )
        self.token_path = Path(
            os.getenv("GOOGLE_DRIVE_TOKEN_FILE", "/var/lib/motionforge-google-drive/token.json")
        )
        self.redirect_uri = os.getenv("GOOGLE_DRIVE_REDIRECT_URI", "").strip()

    def _client_config(self) -> dict[str, Any]:
        if not self.credentials_path.is_file():
            raise GoogleDriveError("OAuth credentials file is missing from the API container.")
        try:
            raw = json.loads(self.credentials_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            raise GoogleDriveError("OAuth credentials file cannot be read.") from exc
        config = raw.get("web") or raw.get("installed")
        if not isinstance(config, dict):
            raise GoogleDriveError("OAuth credentials must contain a web or installed client.")
        required = ("client_id", "auth_uri", "token_uri")
        if any(not config.get(key) for key in required):
            raise GoogleDriveError("OAuth credentials are missing required fields.")
        if not config.get("client_secret"):
            raise GoogleDriveError("OAuth client secret is missing.")
        if not self.redirect_uri:
            raise GoogleDriveError("GOOGLE_DRIVE_REDIRECT_URI is not configured.")
        if not self.redirect_uri.startswith("https://"):
            raise GoogleDriveError("Google OAuth redirect URI must use HTTPS.")
        allowed_redirects = config.get("redirect_uris") or []
        if allowed_redirects and self.redirect_uri not in allowed_redirects:
            raise GoogleDriveError("GOOGLE_DRIVE_REDIRECT_URI must exactly match an OAuth client's authorized redirect URI.")
        return config

    def configured(self) -> bool:
        try:
            self._client_config()
            return True
        except GoogleDriveError:
            return False

    def authorization_url(self, state: str) -> str:
        config = self._client_config()
        params = {
            "client_id": config["client_id"],
            "redirect_uri": self.redirect_uri,
            "response_type": "code",
            "scope": " ".join(SCOPES),
            "access_type": "offline",
            "include_granted_scopes": "true",
            "prompt": "consent",
            "state": state,
        }
        return str(httpx.URL(config["auth_uri"]).copy_merge_params(params))

    def exchange_code(self, code: str) -> None:
        config = self._client_config()
        try:
            with httpx.Client(timeout=httpx.Timeout(30.0, connect=10.0)) as client:
                response = client.post(
                    config["token_uri"],
                    data={
                        "code": code,
                        "client_id": config["client_id"],
                        "client_secret": config["client_secret"],
                        "redirect_uri": self.redirect_uri,
                        "grant_type": "authorization_code",
                    },
                )
            response.raise_for_status()
            payload = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise GoogleDriveError("Google OAuth authorization-code exchange failed.") from exc
        if not payload.get("access_token") or not payload.get("refresh_token"):
            raise GoogleDriveError("Google did not return both access and refresh tokens. Reconnect and approve offline access.")
        payload["expires_at"] = time.time() + int(payload.get("expires_in", 3600))
        payload.pop("client_secret", None)
        self._write_token(payload)

    def _read_token(self) -> dict[str, Any] | None:
        with _TOKEN_LOCK:
            try:
                data = json.loads(self.token_path.read_text(encoding="utf-8"))
                return data if isinstance(data, dict) else None
            except FileNotFoundError:
                return None
            except (OSError, UnicodeError, json.JSONDecodeError) as exc:
                raise GoogleDriveError("Stored Google Drive token cannot be read.") from exc

    def _write_token(self, data: dict[str, Any]) -> None:
        with _TOKEN_LOCK:
            self.token_path.parent.mkdir(parents=True, exist_ok=True)
            temporary = self.token_path.with_suffix(self.token_path.suffix + ".tmp")
            temporary.write_text(json.dumps(data, separators=(",", ":")), encoding="utf-8")
            try:
                os.chmod(temporary, 0o600)
            except OSError:
                pass
            os.replace(temporary, self.token_path)
            try:
                os.chmod(self.token_path, 0o600)
            except OSError:
                pass

    def access_token(self, force_refresh: bool = False) -> str:
        with _TOKEN_LOCK:
            token = self._read_token()
            if not token:
                raise GoogleDriveError("Google Drive has not been connected yet.")
            if not force_refresh and token.get("access_token") and float(token.get("expires_at", 0)) > time.time() + 90:
                return str(token["access_token"])
            refresh_token = token.get("refresh_token")
            if not refresh_token:
                raise GoogleDriveError("Google Drive refresh token is missing. Reconnect the account.")
            config = self._client_config()
            try:
                with httpx.Client(timeout=httpx.Timeout(30.0, connect=10.0)) as client:
                    response = client.post(
                        config["token_uri"],
                        data={
                            "client_id": config["client_id"],
                            "client_secret": config["client_secret"],
                            "refresh_token": refresh_token,
                            "grant_type": "refresh_token",
                        },
                    )
                response.raise_for_status()
                payload = response.json()
            except (httpx.HTTPError, ValueError) as exc:
                raise GoogleDriveError("Google Drive token refresh failed. Reconnect the account if this persists.") from exc
            if not payload.get("access_token"):
                raise GoogleDriveError("Google did not return a refreshed access token.")
            token["access_token"] = payload["access_token"]
            token["expires_at"] = time.time() + int(payload.get("expires_in", 3600))
            if payload.get("refresh_token"):
                token["refresh_token"] = payload["refresh_token"]
            if payload.get("scope"):
                token["scope"] = payload["scope"]
            self._write_token(token)
            return str(token["access_token"])

    def connected(self) -> bool:
        try:
            self.access_token()
            return True
        except GoogleDriveError:
            return False

    def _ensure_folder(self, client: httpx.Client, access_token: str) -> str:
        token = self._read_token() or {}
        cached = token.get("folder_id")
        if cached and token.get("folder_name") == FOLDER_NAME:
            return str(cached)
        headers = {"Authorization": f"Bearer {access_token}"}
        escaped_name = FOLDER_NAME.replace("\\", "\\\\").replace("'", "\\'")
        query = f"name = '{escaped_name}' and mimeType = 'application/vnd.google-apps.folder' and trashed = false"
        try:
            response = client.get(
                f"{DRIVE_API}/files",
                headers=headers,
                params={"q": query, "pageSize": 10, "fields": "files(id,name)"},
            )
            response.raise_for_status()
            files = response.json().get("files", [])
            if files:
                folder_id = str(files[0]["id"])
            else:
                response = client.post(
                    f"{DRIVE_API}/files",
                    headers={**headers, "Content-Type": "application/json"},
                    json={"name": FOLDER_NAME, "mimeType": "application/vnd.google-apps.folder"},
                )
                response.raise_for_status()
                folder_id = str(response.json()["id"])
        except (httpx.HTTPError, ValueError, KeyError) as exc:
            raise GoogleDriveError("Unable to prepare the temporary MotionForge folder in Google Drive.") from exc
        token["folder_id"] = folder_id
        token["folder_name"] = FOLDER_NAME
        self._write_token(token)
        return folder_id

    def ensure_storage_folder(self) -> str:
        """Create the configured temporary folder immediately after OAuth connects."""
        access_token = self.access_token()
        with httpx.Client(timeout=httpx.Timeout(60.0, connect=10.0)) as client:
            return self._ensure_folder(client, access_token)

    def _find_job_file(self, client: httpx.Client, access_token: str, job_id: str) -> str | None:
        query = f"appProperties has {{ key='motionforge_job_id' and value='{job_id}' }} and trashed = false"
        try:
            response = client.get(
                f"{DRIVE_API}/files",
                headers={"Authorization": f"Bearer {access_token}"},
                params={"q": query, "pageSize": 5, "fields": "files(id,name,size)"},
            )
            response.raise_for_status()
            files = response.json().get("files", [])
            return str(files[0]["id"]) if files else None
        except (httpx.HTTPError, ValueError, KeyError) as exc:
            raise GoogleDriveError("Unable to check for a previous upload in Google Drive.") from exc

    @staticmethod
    def _accepted_offset(response: httpx.Response, fallback: int) -> int:
        match = re.search(r"bytes=\d+-(\d+)", response.headers.get("Range", ""))
        return int(match.group(1)) + 1 if match else fallback

    def upload_file(self, path: Path, job_id: str) -> str:
        if not path.is_file():
            raise GoogleDriveError("The local MP4 is no longer available for upload.")
        size = path.stat().st_size
        if size <= 0:
            raise GoogleDriveError("The local MP4 is empty.")
        access_token = self.access_token()
        timeout = httpx.Timeout(connect=20.0, read=300.0, write=300.0, pool=30.0)
        with httpx.Client(timeout=timeout, follow_redirects=False) as client:
            existing = self._find_job_file(client, access_token, job_id)
            if existing:
                return existing
            folder_id = self._ensure_folder(client, access_token)
            metadata = {
                "name": f"MotionForge-{job_id[:8]}.mp4",
                "mimeType": "video/mp4",
                "parents": [folder_id],
                "appProperties": {"motionforge_job_id": job_id},
            }
            try:
                response = client.post(
                    f"{DRIVE_UPLOAD_API}/files",
                    params={"uploadType": "resumable", "fields": "id,name,size"},
                    headers={
                        "Authorization": f"Bearer {access_token}",
                        "Content-Type": "application/json; charset=UTF-8",
                        "X-Upload-Content-Type": "video/mp4",
                        "X-Upload-Content-Length": str(size),
                    },
                    json=metadata,
                )
                response.raise_for_status()
                session_uri = response.headers.get("Location")
                if not session_uri:
                    raise GoogleDriveError("Google Drive did not return a resumable upload session.")
            except httpx.HTTPError as exc:
                raise GoogleDriveError("Unable to start the Google Drive resumable upload.") from exc

            offset = 0
            attempts = 0
            completed_payload: dict[str, Any] | None = None
            with path.open("rb") as source:
                while offset < size:
                    source.seek(offset)
                    chunk = source.read(min(CHUNK_SIZE, size - offset))
                    if not chunk:
                        raise GoogleDriveError("The local MP4 ended unexpectedly during upload.")
                    end = offset + len(chunk) - 1
                    try:
                        response = client.put(
                            session_uri,
                            content=chunk,
                            headers={
                                "Authorization": f"Bearer {access_token}",
                                "Content-Length": str(len(chunk)),
                                "Content-Range": f"bytes {offset}-{end}/{size}",
                            },
                        )
                    except httpx.TransportError:
                        attempts += 1
                        if attempts > 3:
                            raise GoogleDriveError("Google Drive upload connection was interrupted repeatedly.")
                        try:
                            probe = client.put(
                                session_uri,
                                content=b"",
                                headers={
                                    "Authorization": f"Bearer {access_token}",
                                    "Content-Length": "0",
                                    "Content-Range": f"bytes */{size}",
                                },
                            )
                        except httpx.HTTPError as exc:
                            raise GoogleDriveError("Unable to resume the Google Drive upload session.") from exc
                        if probe.status_code == 308:
                            offset = self._accepted_offset(probe, offset)
                            continue
                        if probe.status_code in (200, 201):
                            completed_payload = probe.json()
                            break
                        if probe.status_code == 401:
                            access_token = self.access_token(force_refresh=True)
                            continue
                        raise GoogleDriveError(f"Google Drive resumable session returned HTTP {probe.status_code}.")

                    if response.status_code == 401:
                        access_token = self.access_token(force_refresh=True)
                        continue
                    if response.status_code == 308:
                        offset = self._accepted_offset(response, end + 1)
                        attempts = 0
                        continue
                    if response.status_code in (200, 201):
                        try:
                            completed_payload = response.json()
                        except ValueError as exc:
                            raise GoogleDriveError("Google Drive returned an invalid upload confirmation.") from exc
                        break
                    raise GoogleDriveError(f"Google Drive upload returned HTTP {response.status_code}.")

            file_id = (completed_payload or {}).get("id")
            if not file_id:
                # The upload response may have been lost after Google committed it.
                found = self._find_job_file(client, access_token, job_id)
                if found:
                    return found
                raise GoogleDriveError("Google Drive did not confirm the uploaded MP4 file ID.")
            return str(file_id)

    def delete_file(self, file_id: str) -> None:
        access_token = self.access_token()
        try:
            with httpx.Client(timeout=httpx.Timeout(60.0, connect=10.0)) as client:
                response = client.delete(
                    f"{DRIVE_API}/files/{file_id}",
                    headers={"Authorization": f"Bearer {access_token}"},
                )
            if response.status_code not in (200, 204, 404):
                if response.status_code == 401:
                    access_token = self.access_token(force_refresh=True)
                    with httpx.Client(timeout=httpx.Timeout(60.0, connect=10.0)) as client:
                        response = client.delete(
                            f"{DRIVE_API}/files/{file_id}",
                            headers={"Authorization": f"Bearer {access_token}"},
                        )
                if response.status_code not in (200, 204, 404):
                    raise GoogleDriveError(f"Google Drive file deletion returned HTTP {response.status_code}.")
        except httpx.HTTPError as exc:
            raise GoogleDriveError("Google Drive file deletion request failed.") from exc
