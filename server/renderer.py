from __future__ import annotations

import math
import os
import re
import select
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Callable

from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
from playwright.sync_api import sync_playwright

RESOLUTIONS = {
    "480": (854, 480),
    "720": (1280, 720),
    "1080": (1920, 1080),
    "1440": (2560, 1440),
    "2160": (3840, 2160),
}


def _run_ffmpeg(
    command: list[str],
    error_label: str,
    progress: Callable[[float, str], None] | None = None,
) -> None:
    with tempfile.TemporaryFile() as error_file:
        process = subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=error_file)
        try:
            while process.poll() is None:
                if progress:
                    progress(90, "Menyelesaikan encoding MP4")
                time.sleep(1)
        except Exception:
            if process.poll() is None:
                process.kill()
                process.wait()
            raise
        if process.returncode != 0:
            error_file.seek(0)
            tail = error_file.read().decode("utf-8", "replace")[-1800:]
            raise RuntimeError(f"{error_label}. FFmpeg: {tail}")


def _write_pipe_cancellable(pipe, data: bytes, cancel_check: Callable[[], None] | None) -> None:
    """Write a frame without allowing a full FFmpeg pipe to hide cancellation."""
    if cancel_check is None:
        pipe.write(data)
        return
    descriptor = pipe.fileno()
    os.set_blocking(descriptor, False)
    remaining = memoryview(data)
    while remaining:
        cancel_check()
        try:
            written = os.write(descriptor, remaining)
            if written <= 0:
                raise BrokenPipeError("FFmpeg closed its input pipe.")
            remaining = remaining[written:]
        except BlockingIOError:
            select.select([], [descriptor], [], 0.2)


def _video_filters(duration: float, fade_in: float, fade_out: float) -> str:
    filters: list[str] = []
    if fade_in > 0:
        filters.append(f"fade=t=in:st=0:d={fade_in:.3f}")
    if fade_out > 0:
        filters.append(f"fade=t=out:st={max(0.0, duration - fade_out):.3f}:d={fade_out:.3f}")
    return ",".join(filters)


# MOTIONFORGE_RENDER_CSP_V1
_RENDER_CSP_CONTENT = (
    "default-src 'none'; "
    "script-src 'unsafe-inline' https://cdn.jsdelivr.net/npm/three@0.160.0/build/three.module.js; "
    "style-src 'unsafe-inline'; "
    "img-src data: blob:; "
    "font-src data: blob:; "
    "media-src data: blob:; "
    "connect-src 'none'; "
    "frame-src 'none'; "
    "child-src 'none'; "
    "object-src 'none'; "
    "worker-src 'none'; "
    "manifest-src 'none'; "
    "base-uri 'none'; "
    "form-action 'none'"
)


def _inject_render_csp(source_html: str) -> str:
    """Apply a restrictive policy before any submitted markup or script runs."""
    meta = f'<meta http-equiv="Content-Security-Policy" content="{_RENDER_CSP_CONTENT}">'
    head = re.search(r"<head\b[^>]*>", source_html, flags=re.IGNORECASE)
    if head:
        return source_html[:head.end()] + meta + source_html[head.end():]
    html = re.search(r"<html\b[^>]*>", source_html, flags=re.IGNORECASE)
    if html:
        return source_html[:html.end()] + f"<head>{meta}</head>" + source_html[html.end():]
    doctype = re.match(r"\s*<!doctype\s+html[^>]*>", source_html, flags=re.IGNORECASE)
    if doctype:
        return source_html[:doctype.end()] + meta + source_html[doctype.end():]
    return meta + source_html

def render_video(
    *,
    html_path: Path,
    audio_path: Path | None,
    output_path: Path,
    settings: dict,
    progress: Callable[[float, str], None],
    cancel_check: Callable[[], None] | None = None,
) -> None:
    resolution = str(settings["resolution"])
    width, height = RESOLUTIONS[resolution]
    if settings["orientation"] == "portrait":
        width, height = height, width

    fps = int(settings["fps"])
    duration = float(settings["duration"])
    frame_count = math.ceil(duration * fps)
    fade_in = float(settings.get("video_fade_in", 0))
    fade_out = float(settings.get("video_fade_out", 0))
    audio_fade_in = float(settings.get("audio_fade_in", 0))
    audio_fade_out = float(settings.get("audio_fade_out", 0))
    volume = float(settings.get("audio_volume", 100)) / 100.0

    output_path.parent.mkdir(parents=True, exist_ok=True)
    base_video = output_path.with_name(output_path.stem + ".silent.mp4")
    ffmpeg_error_file = tempfile.TemporaryFile()
    ffmpeg_command = [
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
        "-f", "image2pipe", "-vcodec", "mjpeg", "-framerate", str(fps), "-i", "pipe:0",
        "-frames:v", str(frame_count), "-an", "-c:v", "libx264", "-preset", "ultrafast",
        "-crf", "20", "-pix_fmt", "yuv420p", "-threads", "2", "-movflags", "+faststart",
        str(base_video),
    ]

    if cancel_check:
        cancel_check()
    progress(3, "Menyiapkan browser render")
    try:
        with sync_playwright() as playwright:
            browser_options = {
                "headless": True,
                "args": [
                    "--disable-dev-shm-usage",
                    "--enable-webgl",
                    "--use-gl=angle",
                    "--use-angle=swiftshader",
                    "--enable-unsafe-swiftshader",
                ],
            }
            local_chromium = os.getenv("CHROMIUM_EXECUTABLE_PATH", "").strip()
            if local_chromium:
                browser_options["executable_path"] = local_chromium
            browser = playwright.chromium.launch(**browser_options)
            context = browser.new_context(
                viewport={"width": width, "height": height},
                device_scale_factor=1,
                service_workers="block",
            )

            THREE_MODULE_URL = "https://cdn.jsdelivr.net/npm/three@0.160.0/build/three.module.js"
            THREE_MODULE_FILE = Path(__file__).resolve().parent / "vendor" / "three.module.js"

            def block_network(route):
                from urllib.parse import urlsplit
                try:
                    parsed = urlsplit(route.request.url)
                    scheme = (parsed.scheme or "").lower()
                    host = (parsed.hostname or "").lower()
                    path = parsed.path or ""
                    is_three_module = (
                        scheme == "https"
                        and host == "cdn.jsdelivr.net"
                        and parsed.port in (None, 443)
                        and parsed.username is None
                        and parsed.password is None
                        and path == "/npm/three@0.160.0/build/three.module.js"
                    )
                    if is_three_module:
                        if THREE_MODULE_FILE.is_file():
                            route.fulfill(
                                path=str(THREE_MODULE_FILE),
                                content_type="application/javascript; charset=utf-8",
                                headers={"Access-Control-Allow-Origin": "*"},
                            )
                        else:
                            route.abort("failed")
                    elif scheme in {"data", "blob", "about"}:
                        route.continue_()
                    else:
                        route.abort("blockedbyclient")
                except Exception:
                    route.abort("blockedbyclient")

            context.route("**/*", block_network)
            page = context.new_page()
            page.set_default_timeout(10000)
            page.set_default_navigation_timeout(25000)
            page.on("dialog", lambda dialog: dialog.dismiss())
            page.on("popup", lambda popup: popup.close())
            page.on("download", lambda download: download.cancel())
            page.add_init_script("""(() => {
                try { Object.defineProperty(window, 'open', { value: () => null, configurable: false }); } catch (_) {}
                try { Object.defineProperty(navigator, 'sendBeacon', { value: () => false, configurable: false }); } catch (_) {}
            })();""")
            source_html = _inject_render_csp(html_path.read_text(encoding="utf-8"))
            try:
                page.set_content(source_html, wait_until="domcontentloaded", timeout=25000)
            except PlaywrightTimeoutError:
                if cancel_check:
                    cancel_check()
                raise RuntimeError("HTML tidak selesai dimuat dalam 25 detik.")
            if cancel_check:
                cancel_check()

            page.add_style_tag(content="""
                html, body { width: 100% !important; height: 100% !important; margin: 0 !important; }
                body { overflow: hidden !important; }
                *, *::before, *::after { box-sizing: border-box; }
            """)
            page.wait_for_timeout(250)
            if cancel_check:
                cancel_check()
            try:
                page.evaluate("""() => {
                    document.getAnimations({subtree: true}).forEach(animation => {
                        try { animation.pause(); animation.currentTime = 0; } catch (_) {}
                    });
                }""")
            except Exception:
                if cancel_check:
                    cancel_check()
                raise
            progress(7, "Browser siap · mengambil frame")

            ffmpeg = subprocess.Popen(
                ffmpeg_command,
                stdin=subprocess.PIPE,
                stdout=subprocess.DEVNULL,
                stderr=ffmpeg_error_file,
                bufsize=0,
            )
            try:
                assert ffmpeg.stdin is not None
                for frame_index in range(frame_count):
                    if cancel_check:
                        cancel_check()
                    timestamp_ms = (frame_index / fps) * 1000.0
                    try:
                        page.evaluate("""(timestamp) => {
                            document.getAnimations({subtree: true}).forEach(animation => {
                                try { animation.currentTime = timestamp; } catch (_) {}
                            });
                        }""", timestamp_ms)
                    except Exception:
                        if cancel_check:
                            cancel_check()
                        raise
                    try:
                        frame = page.screenshot(type="jpeg", quality=88, animations="allow", timeout=12000)
                    except Exception:
                        if cancel_check:
                            cancel_check()
                        raise
                    _write_pipe_cancellable(ffmpeg.stdin, frame, cancel_check)
                    if frame_index % max(1, fps // 2) == 0 or frame_index == frame_count - 1:
                        fraction = (frame_index + 1) / frame_count
                        progress(8 + fraction * 78, f"Merender frame {frame_index + 1:,}/{frame_count:,}")
                ffmpeg.stdin.close()
                encode_deadline = time.monotonic() + max(180, int(duration * 35))
                while ffmpeg.poll() is None:
                    progress(86, "Menyusun video sementara")
                    if time.monotonic() > encode_deadline:
                        raise TimeoutError("Waktu penyusunan video sementara habis.")
                    time.sleep(1)
                return_code = ffmpeg.returncode
                if return_code != 0:
                    ffmpeg_error_file.seek(0)
                    detail = ffmpeg_error_file.read().decode("utf-8", "replace")[-1800:]
                    raise RuntimeError(f"Gagal menyusun frame menjadi video: {detail}")
            except Exception:
                if ffmpeg.poll() is None:
                    ffmpeg.kill()
                    ffmpeg.wait()
                raise
            finally:
                page.close()
                context.close()
                browser.close()

        progress(88, "Menerapkan fade dan soundtrack")
        vf = _video_filters(duration, fade_in, fade_out)
        if audio_path and audio_path.exists():
            audio_chain = [f"volume={volume:.3f}"]
            if audio_fade_in > 0:
                audio_chain.append(f"afade=t=in:st=0:d={audio_fade_in:.3f}")
            if audio_fade_out > 0:
                audio_chain.append(
                    f"afade=t=out:st={max(0.0, duration - audio_fade_out):.3f}:d={audio_fade_out:.3f}"
                )
            audio_chain.extend([f"atrim=duration={duration:.3f}", "asetpts=PTS-STARTPTS"])
            video_chain = f"[0:v]{vf}[v]" if vf else "[0:v]null[v]"
            filter_complex = f"{video_chain};[1:a]{','.join(audio_chain)}[a]"
            final_command = [
                "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
                "-i", str(base_video), "-stream_loop", "-1", "-i", str(audio_path),
                "-filter_complex", filter_complex,
                "-map", "[v]", "-map", "[a]", "-t", f"{duration:.3f}",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "19", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", "192k", "-threads", "2", "-movflags", "+faststart",
                str(output_path),
            ]
        else:
            final_command = [
                "ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(base_video),
            ]
            if vf:
                final_command.extend(["-vf", vf])
            final_command.extend([
                "-t", f"{duration:.3f}", "-an", "-c:v", "libx264", "-preset", "veryfast",
                "-crf", "19", "-pix_fmt", "yuv420p", "-threads", "2", "-movflags", "+faststart",
                str(output_path),
            ])

        _run_ffmpeg(final_command, "Gagal membuat MP4 final", progress=progress)
        progress(98, "Memeriksa hasil MP4")
        if not output_path.exists() or output_path.stat().st_size < 1024:
            raise RuntimeError("File MP4 hasil render tidak valid atau terlalu kecil.")
        if cancel_check:
            cancel_check()
        progress(100, "Render selesai")
    finally:
        ffmpeg_error_file.close()
        try:
            base_video.unlink(missing_ok=True)
        except OSError:
            pass
