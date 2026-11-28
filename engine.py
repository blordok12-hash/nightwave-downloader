"""Download engine for Nightwave.

The engine is deliberately UI-free: the GUI submits ``Task`` objects and
receives progress through an event callback.  yt-dlp does the downloading and
ffmpeg does merging, MP3 conversion and tagging.
"""

from __future__ import annotations

import os
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import urllib.request
import uuid
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Callable

import yt_dlp

VIDEO_HEIGHTS = {
    "Best": None,
    "4K": 2160,
    "1080p": 1080,
    "720p": 720,
    "480p": 480,
}

DEFAULT_TEMPLATE = "%(title).150B [%(id)s].%(ext)s"

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


class DownloadCancelled(Exception):
    """Raised from a progress hook to stop the active download."""


@dataclass
class Task:
    id: str
    url: str
    kind: str  # "video" | "audio" | "spotify"
    title: str
    out_dir: Path
    quality: str = "1080p"
    playlist: bool = False
    mp3_bitrate: str = "192"
    embed_cover: bool = True
    filename_template: str = DEFAULT_TEMPLATE
    # Spotify-only fields
    artists: tuple[str, ...] = ()
    album: str = ""
    cover_url: str | None = None
    search_query: str = ""
    duration: int = 0
    # runtime
    thumb_url: str | None = None
    status: str = "queued"
    cancel: threading.Event = field(default_factory=threading.Event, repr=False)

    @property
    def artist_line(self) -> str:
        return ", ".join(a for a in self.artists if a)

    @property
    def display_title(self) -> str:
        if self.kind == "spotify" and self.artist_line:
            return f"{self.artist_line} - {self.title}"
        return self.title or self.url

    @property
    def quality_label(self) -> str:
        if self.kind == "video":
            return self.quality
        return f"MP3 {self.mp3_bitrate}k"

    def retry_copy(self) -> "Task":
        return replace(self, id=uuid.uuid4().hex, cancel=threading.Event(), status="queued")


def app_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def find_ffmpeg() -> str | None:
    """Locate ffmpeg, preferring a bundled copy next to the app."""
    env = os.environ.get("FFMPEG_LOCATION")
    if env:
        candidate = Path(env)
        if candidate.is_dir():
            candidate = candidate / ("ffmpeg.exe" if sys.platform == "win32" else "ffmpeg")
        if candidate.is_file():
            return str(candidate)

    folders = [app_dir(), app_dir() / "bin", app_dir() / "vendor" / "ffmpeg"]
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        folders += [Path(meipass), Path(meipass) / "bin"]
    for folder in folders:
        candidate = folder / ("ffmpeg.exe" if sys.platform == "win32" else "ffmpeg")
        if candidate.is_file():
            return str(candidate)

    on_path = shutil.which("ffmpeg")
    if on_path:
        return on_path

    local = os.environ.get("LOCALAPPDATA", "")
    program_files = os.environ.get("ProgramFiles", r"C:\Program Files")
    candidates = [
        Path(local) / "Programs" / "ffmpeg" / "bin" / "ffmpeg.exe",
        Path(local) / "Microsoft" / "WinGet" / "Links" / "ffmpeg.exe",
        Path(program_files) / "ffmpeg" / "bin" / "ffmpeg.exe",
        Path(r"C:\ffmpeg\bin\ffmpeg.exe"),
        Path("/usr/bin/ffmpeg"),
        Path("/usr/local/bin/ffmpeg"),
        Path("/opt/homebrew/bin/ffmpeg"),
    ]
    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)
    return None


def _fmt_bytes(value: float | None) -> str:
    if not value:
        return "?"
    units = ["B", "KB", "MB", "GB", "TB"]
    size = float(value)
    for unit in units:
        if size < 1024 or unit == units[-1]:
            return f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} TB"


def _fmt_eta(seconds: float | None) -> str:
    if seconds is None:
        return "--:--"
    seconds = int(seconds)
    hours, remainder = divmod(seconds, 3600)
    minutes, secs = divmod(remainder, 60)
    return f"{hours}:{minutes:02d}:{secs:02d}" if hours else f"{minutes:02d}:{secs:02d}"


def _video_format(quality: str) -> str:
    height = VIDEO_HEIGHTS.get(quality)
    if not height:
        return "bv*[ext=mp4]+ba[ext=m4a]/b[ext=mp4]/bv*+ba/b"
    return (
        f"bv*[height<={height}][ext=mp4]+ba[ext=m4a]/"
        f"b[height<={height}][ext=mp4]/"
        f"bv*[height<={height}]+ba/b[height<={height}]/b"
    )


_BAD_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_RESERVED = {
    "CON", "PRN", "AUX", "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
}


def safe_filename(text: str, limit: int = 120) -> str:
    cleaned = _BAD_CHARS.sub("", text or "")
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" .")
    if not cleaned:
        cleaned = "track"
    if cleaned.upper().split(".")[0] in _RESERVED:
        cleaned = "_" + cleaned
    return cleaned[:limit].strip(" .") or "track"


def unique_path(folder: Path, stem: str, suffix: str = ".mp3") -> Path:
    target = folder / (stem + suffix)
    counter = 2
    while target.exists():
        target = folder / f"{stem} ({counter}){suffix}"
        counter += 1
    return target


class _Logger:
    def __init__(self, emit: Callable[[dict], None]) -> None:
        self._emit = emit

    def debug(self, message: str) -> None:
        if message.startswith("[debug]"):
            return
        self._emit({"type": "log", "level": "debug", "message": message})

    info = debug

    def warning(self, message: str) -> None:
        self._emit({"type": "log", "level": "warning", "message": message})

    def error(self, message: str) -> None:
        self._emit({"type": "log", "level": "error", "message": message})


class DownloadEngine:
    def __init__(self, emit: Callable[[dict], None], ffmpeg: str | None) -> None:
        self._emit = emit
        self.ffmpeg = ffmpeg
        self._queue: queue.Queue[Task | None] = queue.Queue()
        self._thread = threading.Thread(target=self._loop, name="nightwave-worker", daemon=True)
        self._thread.start()

    def submit(self, task: Task) -> None:
        task.status = "queued"
        self._queue.put(task)

    def stop(self) -> None:
        self._queue.put(None)

    # ------------------------------------------------------------- events

    def _log(self, message: str, level: str = "info") -> None:
        self._emit({"type": "log", "level": level, "message": message})

    def _job(self, task: Task, **patch) -> None:
        task.status = patch.get("status", task.status)
        self._emit({"type": "job", "id": task.id, "patch": patch})

    # -------------------------------------------------------------- worker

    def _loop(self) -> None:
        while True:
            task = self._queue.get()
            if task is None:
                return
            if task.cancel.is_set():
                self._job(task, status="cancelled", progress=0.0, detail="Cancelled")
                continue
            self._job(task, status="downloading", progress=0.0, detail="Starting…")
            try:
                if task.kind == "spotify":
                    self._run_spotify(task)
                else:
                    self._run_media(task)
            except DownloadCancelled:
                self._job(task, status="cancelled", detail="Cancelled")
                self._log(f"Cancelled: {task.display_title}", "warning")
            except Exception as exc:  # noqa: BLE001 - the UI must see every failure
                message = str(exc).strip() or exc.__class__.__name__
                self._job(task, status="error", detail=message[:240], error=message)
                self._log(f"Failed: {task.display_title} — {message}", "error")
                self._log(traceback.format_exc(), "debug")

    # --------------------------------------------------------------- media

    def _run_media(self, task: Task) -> None:
        task.out_dir.mkdir(parents=True, exist_ok=True)
        last_emit = [0.0]

        def progress_hook(data: dict) -> None:
            if task.cancel.is_set():
                raise DownloadCancelled
            status = data.get("status")
            info = data.get("info_dict") or {}
            patch: dict = {}

            if info:
                playlist_title = info.get("playlist_title")
                if playlist_title and task.title != playlist_title:
                    task.title = playlist_title
                    patch["title"] = playlist_title
                elif not info.get("playlist_index"):
                    title = info.get("title")
                    if title and task.title != title:
                        task.title = title
                        patch["title"] = title
                thumb = info.get("thumbnail")
                if thumb and task.thumb_url != thumb:
                    task.thumb_url = thumb
                    patch["thumb_url"] = thumb

            index = info.get("playlist_index")
            total = info.get("n_entries") or info.get("playlist_count")

            if status == "downloading":
                total_bytes = data.get("total_bytes") or data.get("total_bytes_estimate") or 0
                done = data.get("downloaded_bytes") or 0
                fraction = (done / total_bytes) if total_bytes else 0.0
                if index and total:
                    fraction = ((index - 1) + fraction) / total
                parts = [f"{_fmt_bytes(done)} / {_fmt_bytes(total_bytes)}"]
                if data.get("speed"):
                    parts.append(f"{_fmt_bytes(data.get('speed'))}/s")
                if data.get("eta") is not None:
                    parts.append(f"ETA {_fmt_eta(data.get('eta'))}")
                detail = "  ·  ".join(parts)
                if index and total:
                    detail = f"{index}/{total}  ·  {detail}"
                patch.update(status="downloading", progress=max(0.0, min(1.0, fraction)), detail=detail)
            elif status == "finished":
                patch.update(status="processing", progress=0.99, detail="Processing with ffmpeg…")

            if not patch:
                return
            important = "title" in patch or "thumb_url" in patch or status != "downloading"
            now = time.monotonic()
            if important or now - last_emit[0] >= 0.12:
                last_emit[0] = now
                self._job(task, **patch)

        def postprocessor_hook(data: dict) -> None:
            if task.cancel.is_set():
                raise DownloadCancelled
            if data.get("status") == "started":
                self._job(task, status="processing", progress=0.99, detail="Converting with ffmpeg…")
            elif data.get("status") == "finished":
                self._job(task, status="processing", progress=0.995, detail="Finishing…")

        template = task.filename_template.strip() or DEFAULT_TEMPLATE
        if "%(" not in template:
            template = template.rstrip(".") + ".%(ext)s"

        opts: dict = {
            "format": _video_format(task.quality) if task.kind == "video" else "ba/b",
            "paths": {"home": str(task.out_dir)},
            "outtmpl": template,
            "noplaylist": not task.playlist,
            "progress_hooks": [progress_hook],
            "postprocessor_hooks": [postprocessor_hook],
            "logger": _Logger(self._emit),
            "quiet": True,
            "noprogress": True,
            "windowsfilenames": sys.platform == "win32",
            "concurrent_fragment_downloads": 4,
            "retries": 10,
            "fragment_retries": 10,
            "socket_timeout": 30,
            "overwrites": False,
            "continuedl": True,
            "prefer_ffmpeg": True,
        }
        if self.ffmpeg:
            opts["ffmpeg_location"] = self.ffmpeg

        if task.kind == "video":
            opts["merge_output_format"] = "mp4"
            opts["postprocessors"] = [{"key": "FFmpegMetadata", "add_metadata": True}]
        else:
            opts["postprocessors"] = [
                {
                    "key": "FFmpegExtractAudio",
                    "preferredcodec": "mp3",
                    "preferredquality": task.mp3_bitrate,
                }
            ]
            if task.embed_cover:
                opts["writethumbnail"] = True
                opts["postprocessors"].append({"key": "EmbedThumbnail"})
            opts["postprocessors"].append({"key": "FFmpegMetadata", "add_metadata": True})

        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(task.url, download=True)

        if task.cancel.is_set():
            raise DownloadCancelled
        if not isinstance(info, dict):
            raise RuntimeError("yt-dlp returned no information for this link")

        if info.get("_type") == "playlist":
            paths = self._playlist_paths(info)
            title = info.get("title") or task.title
            task.title = title
            count = len(paths) or len(info.get("entries") or [])
            size = sum(p.stat().st_size for p in paths if p.is_file())
            self._job(
                task,
                status="done",
                progress=1.0,
                title=title,
                detail=f"{count} item(s) saved",
                path=str(task.out_dir),
                size=size,
                count=count,
                is_playlist=True,
            )
            self._log(f"Saved playlist: {title} ({count} items)", "success")
            return

        path = self._final_path(info)
        title = info.get("title") or task.title
        task.title = title
        size = path.stat().st_size if path and path.is_file() else 0
        detail = path.name if path else "Finished"
        self._job(
            task,
            status="done",
            progress=1.0,
            title=title,
            detail=detail,
            path=str(path) if path else "",
            size=size,
            count=1,
        )
        self._log(f"Saved: {path or title}", "success")

    def _final_path(self, info: dict) -> Path | None:
        candidates: list[Path] = []
        for key in ("filepath", "_filename"):
            value = info.get(key)
            if value:
                candidates.append(Path(value))
        for requested in info.get("requested_downloads") or []:
            value = requested.get("filepath")
            if value:
                candidates.append(Path(value))

        expanded: list[Path] = []
        for path in candidates:
            expanded.append(path)
            if path.suffix.lower() != ".mp3":
                expanded.append(path.with_suffix(".mp3"))
        for path in expanded:
            if path.is_file():
                return path

        for path in candidates:
            if path.parent.is_dir():
                for match in path.parent.glob(path.stem + ".*"):
                    if match.suffix.lower() in {".mp3", ".mp4", ".mkv", ".webm", ".m4a"}:
                        return match
        return None

    def _playlist_paths(self, info: dict) -> list[Path]:
        paths: list[Path] = []
        for entry in info.get("entries") or []:
            if not isinstance(entry, dict):
                continue
            path = self._final_path(entry)
            if path:
                paths.append(path)
        return paths

    # ------------------------------------------------------------- Spotify

    def _run_spotify(self, task: Task) -> None:
        if not self.ffmpeg:
            raise RuntimeError(
                "ffmpeg is required to create MP3s. Install it with: winget install Gyan.FFmpeg"
            )
        task.out_dir.mkdir(parents=True, exist_ok=True)
        temp_dir = Path(tempfile.mkdtemp(prefix="nightwave-"))
        stem = uuid.uuid4().hex
        last_emit = [0.0]
        last_error: Exception | None = None

        def progress_hook(data: dict) -> None:
            if task.cancel.is_set():
                raise DownloadCancelled
            status = data.get("status")
            if status == "downloading":
                total = data.get("total_bytes") or data.get("total_bytes_estimate") or 0
                done = data.get("downloaded_bytes") or 0
                fraction = (done / total) if total else 0.0
                parts = [f"{_fmt_bytes(done)} / {_fmt_bytes(total)}"]
                if data.get("speed"):
                    parts.append(f"{_fmt_bytes(data.get('speed'))}/s")
                if data.get("eta") is not None:
                    parts.append(f"ETA {_fmt_eta(data.get('eta'))}")
                now = time.monotonic()
                if now - last_emit[0] >= 0.12:
                    last_emit[0] = now
                    self._job(
                        task,
                        status="downloading",
                        progress=max(0.0, min(1.0, fraction)),
                        detail="  ·  ".join(parts),
                    )
            elif status == "finished":
                self._job(task, status="processing", progress=0.95, detail="Converting to MP3…")

        def postprocessor_hook(data: dict) -> None:
            if task.cancel.is_set():
                raise DownloadCancelled
            if data.get("status") == "started":
                self._job(task, status="processing", progress=0.96, detail="Converting to MP3…")

        base_opts: dict = {
            "format": "ba/b",
            "default_search": "ytsearch1",
            "noplaylist": True,
            "paths": {"home": str(temp_dir)},
            "outtmpl": stem + ".%(ext)s",
            "progress_hooks": [progress_hook],
            "postprocessor_hooks": [postprocessor_hook],
            "logger": _Logger(self._emit),
            "quiet": True,
            "noprogress": True,
            "windowsfilenames": True,
            "retries": 5,
            "socket_timeout": 30,
            "postprocessors": [
                {
                    "key": "FFmpegExtractAudio",
                    "preferredcodec": "mp3",
                    "preferredquality": task.mp3_bitrate,
                }
            ],
            "ffmpeg_location": self.ffmpeg,
        }

        queries: list[str] = []
        if task.search_query:
            queries.append(task.search_query)
        if task.artist_line:
            queries.append(f"{task.artist_line} {task.title} topic")
        queries.append(f"{task.title} audio")
        queries.append(task.title)
        unique_queries: list[str] = []
        for query in queries:
            if query and query.lower() not in {q.lower() for q in unique_queries}:
                unique_queries.append(query)

        mp3_path: Path | None = None
        try:
            for query in unique_queries[:3]:
                if task.cancel.is_set():
                    raise DownloadCancelled
                self._job(task, status="downloading", progress=0.0, detail="Searching YouTube…")
                self._log(f"Spotify search: {query}", "debug")
                try:
                    with yt_dlp.YoutubeDL(base_opts) as ydl:
                        ydl.extract_info("ytsearch1:" + query, download=True)
                except DownloadCancelled:
                    raise
                except Exception as exc:  # noqa: BLE001 - try the next query
                    last_error = exc
                    self._log(f"Search failed ({exc}); trying another match", "warning")
                    continue

                candidates = [
                    p for p in temp_dir.glob(stem + ".*")
                    if p.suffix.lower() in {".mp3", ".m4a", ".webm", ".opus", ".ogg", ".wav"}
                ]
                mp3 = next((p for p in candidates if p.suffix.lower() == ".mp3"), None)
                if mp3 and mp3.is_file():
                    mp3_path = mp3
                    break
                if candidates:
                    last_error = RuntimeError("YouTube audio could not be converted to MP3")
                else:
                    last_error = RuntimeError("no matching audio was found on YouTube")

            if not mp3_path:
                raise RuntimeError(
                    f"No matching audio found for “{task.display_title}”. "
                    f"{(str(last_error) if last_error else '')}".strip()
                )
            if task.cancel.is_set():
                raise DownloadCancelled

            base_name = task.display_title if task.kind == "spotify" else task.title
            final = unique_path(task.out_dir, safe_filename(base_name), ".mp3")
            os.replace(mp3_path, final)

            cover_path: Path | None = None
            if task.embed_cover and task.cover_url:
                self._job(task, status="processing", progress=0.97, detail="Adding cover art…")
                cover_path = self._download_cover(task.cover_url, temp_dir)
            if task.cancel.is_set():
                raise DownloadCancelled

            self._job(task, status="processing", progress=0.98, detail="Tagging MP3…")
            if not self._tag_mp3(final, task, cover_path):
                self._log(f"Could not write tags for {final.name}; audio is still saved", "warning")

            size = final.stat().st_size
            self._job(
                task,
                status="done",
                progress=1.0,
                title=task.display_title,
                detail=final.name,
                path=str(final),
                size=size,
                count=1,
            )
            self._log(f"Saved: {final}", "success")
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)

    def _download_cover(self, url: str, folder: Path) -> Path | None:
        try:
            request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(request, timeout=20) as response:
                data = response.read(8_000_000)
                content_type = (response.headers.get("Content-Type") or "").lower()
        except Exception as exc:  # noqa: BLE001 - cover art is optional
            self._log(f"Cover art unavailable ({exc})", "warning")
            return None
        if not data:
            return None
        if "png" in content_type:
            suffix = ".png"
        elif "webp" in content_type:
            suffix = ".webp"
        elif "gif" in content_type:
            suffix = ".gif"
        else:
            suffix = ".jpg"
        path = folder / ("cover" + suffix)
        try:
            path.write_bytes(data)
        except OSError as exc:
            self._log(f"Could not save cover art ({exc})", "warning")
            return None
        return path

    def _tag_mp3(self, path: Path, task: Task, cover: Path | None) -> bool:
        if not self.ffmpeg:
            return False
        target = path.with_name(path.stem + ".tagged.mp3")
        args = [self.ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-i", str(path)]
        if cover:
            args += ["-i", str(cover)]
        args += ["-map", "0:a"]
        if cover:
            args += [
                "-map", "1:v",
                "-c:v", "mjpeg",
                "-q:v", "2",
                "-disposition:v", "attached_pic",
            ]
        args += [
            "-map_metadata", "-1",
            "-c:a", "copy",
            "-id3v2_version", "3",
            "-write_id3v1", "1",
        ]
        metadata = {
            "title": task.title,
            "artist": task.artist_line,
            "album_artist": task.artist_line,
            "album": task.album,
        }
        for key, value in metadata.items():
            if value:
                clean = re.sub(r"[\r\n]+", " ", value)
                args += ["-metadata", f"{key}={clean}"]
        if cover:
            args += [
                "-metadata:s:v", "title=Album cover",
                "-metadata:s:v", "comment=Cover (front)",
            ]
        args += ["-f", "mp3", str(target)]

        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0
        try:
            result = subprocess.run(
                args,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                creationflags=flags,
                timeout=180,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            self._log(f"ffmpeg tagging failed ({exc})", "warning")
            target.unlink(missing_ok=True)
            return False

        if result.returncode != 0 or not target.is_file():
            detail = (result.stderr or b"").decode("utf-8", "replace").strip()
            self._log(f"ffmpeg tagging failed: {detail[:300]}", "warning")
            target.unlink(missing_ok=True)
            return False
        try:
            os.replace(target, path)
        except OSError:
            target.unlink(missing_ok=True)
            return False
        return True
