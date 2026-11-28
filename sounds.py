"""Small monochrome UI sounds for Nightwave."""

from __future__ import annotations

import math
import random
import tempfile
import wave
from pathlib import Path

_enabled = True
_resolved: Path | None = None
_tried = False


def set_enabled(value: bool) -> None:
    global _enabled
    _enabled = bool(value)


def is_enabled() -> bool:
    return _enabled


def _asset_path() -> Path:
    return Path(__file__).resolve().parent / "assets" / "click.wav"


def _write_click(path: Path) -> None:
    """Render a soft, tactile 'thock' instead of a piercing beep."""
    path.parent.mkdir(parents=True, exist_ok=True)
    rate = 44100
    duration = 0.09
    total = int(rate * duration)
    rng = random.Random(11)
    frames = bytearray()

    for index in range(total):
        t = index / rate
        body = math.sin(2 * math.pi * 168 * t) * math.exp(-t * 42)
        body += math.sin(2 * math.pi * 336 * t) * math.exp(-t * 58) * 0.35
        snap = math.sin(2 * math.pi * 820 * t) * math.exp(-t * 130) * 0.22
        air = rng.uniform(-1.0, 1.0) * math.exp(-t * 260) * 0.16
        fade = min(1.0, t / 0.0015) * min(1.0, (duration - t) / 0.012)
        sample = (body * 0.6 + snap + air) * fade
        sample = max(-1.0, min(1.0, sample))
        frames += int(sample * 0.72 * 32767).to_bytes(2, "little", signed=True)

    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        handle.writeframes(bytes(frames))


def _resolve() -> Path | None:
    global _resolved, _tried
    if _tried:
        return _resolved
    _tried = True

    asset = _asset_path()
    if asset.is_file():
        _resolved = asset
        return _resolved

    candidates = [asset, Path(tempfile.gettempdir()) / "nightwave-click.wav"]
    for candidate in candidates:
        try:
            if not candidate.is_file():
                _write_click(candidate)
            _resolved = candidate
            return _resolved
        except OSError:
            continue
    return None


def play_click() -> None:
    if not _enabled:
        return
    path = _resolve()
    if path is None:
        return
    try:
        import winsound

        winsound.PlaySound(
            str(path),
            winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT,
        )
    except Exception:  # noqa: BLE001 - audio is cosmetic
        return


if __name__ == "__main__":
    target = _asset_path()
    _write_click(target)
    print(f"wrote {target}")
