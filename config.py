"""Settings and download-history storage for Nightwave."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

APP_NAME = "Nightwave"
APP_VERSION = "1.0.0"

VIDEO_QUALITIES = ["Best", "4K", "1080p", "720p", "480p"]
MP3_BITRATES = ["320", "256", "192", "128"]


def app_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def config_dir() -> Path:
    """Portable mode keeps everything next to the app; otherwise use AppData."""
    if (app_dir() / "portable.txt").is_file():
        return app_dir() / "settings"
    return Path(os.environ.get("APPDATA", Path.home())) / APP_NAME


def default_output_dir() -> Path:
    downloads = Path.home() / "Downloads"
    return downloads if downloads.is_dir() else Path.home()


def defaults() -> dict:
    return {
        "output_dir": str(default_output_dir()),
        "mode": "video",
        "video_quality": "1080p",
        "mp3_bitrate": "192",
        "playlist": False,
        "embed_cover": True,
        "ui_sounds": True,
        "filename_template": "%(title).150B [%(id)s].%(ext)s",
        "spotify_client_id": "",
        "spotify_client_secret": "",
    }


def _coerce(data: dict) -> dict:
    base = defaults()
    for key, fallback in base.items():
        value = data.get(key, fallback)
        if isinstance(fallback, bool):
            value = bool(value)
        elif isinstance(fallback, str):
            value = value if isinstance(value, str) else fallback
        base[key] = value

    if base["mode"] not in {"video", "audio"}:
        base["mode"] = "video"
    if base["video_quality"] not in VIDEO_QUALITIES:
        base["video_quality"] = "1080p"
    if base["mp3_bitrate"] not in MP3_BITRATES:
        base["mp3_bitrate"] = "192"
    if not base["filename_template"].strip():
        base["filename_template"] = defaults()["filename_template"]
    if not base["output_dir"].strip():
        base["output_dir"] = str(default_output_dir())
    return base


def load_settings() -> dict:
    path = config_dir() / "settings.json"
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            return _coerce(raw)
    except (OSError, ValueError):
        pass
    return defaults()


def save_settings(data: dict) -> None:
    folder = config_dir()
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "settings.json"
    tmp = folder / "settings.json.tmp"
    tmp.write_text(json.dumps(_coerce(data), indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def load_history() -> list[dict]:
    path = config_dir() / "history.json"
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(raw, list):
            return [item for item in raw if isinstance(item, dict) and item.get("title")]
    except (OSError, ValueError):
        pass
    return []


def save_history(items: list[dict]) -> None:
    folder = config_dir()
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "history.json"
    tmp = folder / "history.json.tmp"
    tmp.write_text(
        json.dumps(items[:200], indent=2, ensure_ascii=False), encoding="utf-8"
    )
    os.replace(tmp, path)
