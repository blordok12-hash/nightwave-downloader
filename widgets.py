"""Reusable widgets for the Nightwave UI."""

from __future__ import annotations

import time
from pathlib import Path
from typing import TYPE_CHECKING

import customtkinter as ctk
from PIL import Image, ImageDraw

from sounds import play_click
from theme import (
    ACCENT,
    ACCENT_DIM,
    BG,
    BORDER,
    BORDER_SOFT,
    FAINT,
    FONT,
    FONT_SEMI,
    GREEN,
    MUTED,
    MONO,
    OUTLINE,
    RED,
    SURFACE,
    SURFACE_2,
    SURFACE_3,
    TEAL,
    TEXT,
    YELLOW,
)

if TYPE_CHECKING:
    from app import NightwaveApp
    from engine import Task


def make_logo_image(size: int = 128) -> Image.Image:
    """Draw the Nightwave mark: a graphite tile with a download arrow."""
    scale = 4
    width = size * scale
    image = Image.new("RGBA", (width, width), (0, 0, 0, 0))
    pixels = image.load()
    for y in range(width):
        for x in range(width):
            t = (x + y) / (2 * (width - 1))
            r = int(0x4E + (0x14 - 0x4E) * t)
            g = int(0x4E + (0x14 - 0x4E) * t)
            b = int(0x57 + (0x17 - 0x57) * t)
            pixels[x, y] = (r, g, b, 255)

    mask = Image.new("L", (width, width), 0)
    ImageDraw.Draw(mask).rounded_rectangle(
        (0, 0, width - 1, width - 1), radius=int(width * 0.26), fill=255
    )
    image.putalpha(mask)

    draw = ImageDraw.Draw(image)
    cx = width // 2
    top = int(width * 0.25)
    bottom = int(width * 0.61)
    stroke = max(2, int(width * 0.065))
    # soft shadow
    shadow = (12, 12, 26, 70)
    for dx, dy in ((1, 2), (2, 3)):
        draw.line((cx + dx, top + dy, cx + dx, bottom + dy), fill=shadow, width=stroke)
        draw.line(
            (
                int(width * 0.35) + dx,
                int(width * 0.47) + dy,
                cx + dx,
                bottom + dy,
                int(width * 0.65) + dx,
                int(width * 0.47) + dy,
            ),
            fill=shadow,
            width=stroke,
        )
    draw.line((cx, top, cx, bottom), fill=(255, 255, 255, 255), width=stroke)
    draw.line(
        (
            int(width * 0.35),
            int(width * 0.47),
            cx,
            bottom,
            int(width * 0.65),
            int(width * 0.47),
        ),
        fill=(255, 255, 255, 255),
        width=stroke,
        joint="curve",
    )
    draw.line(
        (int(width * 0.28), int(width * 0.74), int(width * 0.72), int(width * 0.74)),
        fill=(255, 255, 255, 235),
        width=max(2, int(width * 0.045)),
    )
    return image.resize((size, size), Image.LANCZOS)


def make_icon(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    image = make_logo_image(256)
    image.save(path, format="ICO", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])


class SoundButton(ctk.CTkButton):
    """A graphite button that reveals an outline on hover and clicks softly."""

    def __init__(self, master, *args, **kwargs):
        command = kwargs.pop("command", None)
        fg_color = kwargs.get("fg_color")
        provided_border = kwargs.get("border_color")

        if provided_border is not None:
            idle_border = provided_border
        elif isinstance(fg_color, str) and fg_color != "transparent":
            idle_border = fg_color
        else:
            idle_border = BORDER_SOFT

        kwargs["border_width"] = max(1, int(kwargs.get("border_width", 1) or 1))
        kwargs["border_color"] = idle_border

        super().__init__(master, *args, **kwargs)
        self._idle_border = idle_border

        if command is not None:
            def _run() -> None:
                play_click()
                command()

            self.configure(command=_run)

        self.bind("<Enter>", self._show_outline, add="+")
        self.bind("<Leave>", self._hide_outline, add="+")

    def _disabled(self) -> bool:
        try:
            return str(self.cget("state")) == "disabled"
        except Exception:  # noqa: BLE001 - cosmetic
            return False

    def _show_outline(self, _event=None) -> None:
        if self._disabled():
            return
        self.configure(border_color=OUTLINE)

    def _hide_outline(self, _event=None) -> None:
        self.configure(border_color=self._idle_border)


class Card(ctk.CTkFrame):
    """Rounded panel with a small uppercase heading."""

    def __init__(self, master, title: str, **kwargs):
        super().__init__(
            master,
            fg_color=SURFACE,
            corner_radius=16,
            border_width=1,
            border_color=BORDER,
            **kwargs,
        )
        self.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(
            self,
            text=title.upper(),
            font=(FONT_SEMI, 10),
            text_color=MUTED,
            anchor="w",
        ).grid(row=0, column=0, sticky="w", padx=18, pady=(13, 7))
        self.body = ctk.CTkFrame(self, fg_color="transparent")
        self.body.grid(row=1, column=0, sticky="nsew", padx=18, pady=(0, 16))
        self.body.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)


class EmptyState(ctk.CTkFrame):
    def __init__(self, master, icon: str, title: str, subtitle: str, **kwargs):
        super().__init__(master, fg_color="transparent", **kwargs)
        self.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(
            self,
            text=icon,
            font=(FONT, 34),
            text_color=FAINT,
        ).grid(row=0, column=0, pady=(28, 4))
        ctk.CTkLabel(
            self,
            text=title,
            font=(FONT_SEMI, 13),
            text_color=TEXT,
        ).grid(row=1, column=0, pady=(0, 3))
        ctk.CTkLabel(
            self,
            text=subtitle,
            font=(FONT, 10),
            text_color=MUTED,
            wraplength=260,
            justify="center",
        ).grid(row=2, column=0, pady=(0, 28))


class JobCard(ctk.CTkFrame):
    """One queue entry with progress, status and a context action."""

    def __init__(self, master, app: "NightwaveApp", task: "Task"):
        super().__init__(
            master,
            fg_color=SURFACE_2,
            corner_radius=13,
            border_width=1,
            border_color=BORDER_SOFT,
        )
        self.app = app
        self.task = task
        self.status = task.status
        self.error = ""
        self.path = ""
        self.count = 0
        self._image = None
        self._last_detail = ""

        self.grid_columnconfigure(1, weight=1)

        self.thumb = ctk.CTkLabel(
            self,
            text="♫" if task.kind == "spotify" else ("♪" if task.kind == "audio" else "▶"),
            width=56,
            height=56,
            corner_radius=10,
            fg_color=SURFACE_3,
            text_color=TEAL if task.kind == "spotify" else ACCENT,
            font=(FONT, 19),
        )
        self.thumb.grid(row=0, column=0, rowspan=4, sticky="n", padx=(11, 10), pady=11)

        self.title = ctk.CTkLabel(
            self,
            text=self._short(task.display_title, 78),
            font=(FONT_SEMI, 12),
            text_color=TEXT,
            anchor="w",
            justify="left",
            wraplength=196,
        )
        self.title.grid(row=0, column=1, sticky="ew", pady=(10, 0))

        self.meta = ctk.CTkLabel(
            self,
            text=self._meta_text(),
            font=(FONT, 9),
            text_color=MUTED,
            anchor="w",
        )
        self.meta.grid(row=1, column=1, sticky="w", pady=(1, 5))

        self.bar = ctk.CTkProgressBar(
            self,
            height=5,
            corner_radius=3,
            fg_color=SURFACE_3,
            progress_color=BORDER,
        )
        self.bar.grid(row=2, column=1, sticky="ew")
        self.bar.set(0.0)

        self.detail = ctk.CTkLabel(
            self,
            text="Waiting…",
            font=(FONT, 9),
            text_color=FAINT,
            anchor="w",
            justify="left",
            wraplength=196,
        )
        self.detail.grid(row=3, column=1, sticky="ew", pady=(4, 10))

        side = ctk.CTkFrame(self, fg_color="transparent", width=38)
        side.grid(row=0, column=2, rowspan=4, sticky="ne", padx=(4, 9), pady=10)
        self.percent = ctk.CTkLabel(
            side,
            text="--",
            font=(MONO, 9),
            text_color=FAINT,
            width=34,
            anchor="e",
        )
        self.percent.pack(anchor="e")
        self.action = SoundButton(
            side,
            text="✕",
            width=28,
            height=28,
            corner_radius=8,
            fg_color="transparent",
            hover_color=SURFACE_3,
            text_color=MUTED,
            font=(FONT, 12),
            command=self._on_action,
        )
        self.action.pack(anchor="e", pady=(9, 0))

        for widget in (self.title, self.detail):
            widget.bind("<Button-1>", self._on_text_click)
        self.bind("<Double-Button-1>", self._on_double_click)

        self.apply({"status": task.status})

    # ------------------------------------------------------------------

    @staticmethod
    def _short(text: str, limit: int) -> str:
        text = (text or "").strip()
        return text if len(text) <= limit else text[: limit - 1] + "…"

    def _meta_text(self) -> str:
        if self.task.kind == "spotify":
            return f"Spotify  ·  MP3 {self.task.mp3_bitrate}k"
        if self.task.kind == "audio":
            return f"Audio  ·  MP3 {self.task.mp3_bitrate}k"
        return f"Video  ·  {self.task.quality}"

    def set_thumbnail(self, image) -> None:
        self._image = image
        self.thumb.configure(image=image, text="")

    def apply(self, patch: dict) -> None:
        if "title" in patch and patch["title"]:
            self.title.configure(text=self._short(patch["title"], 78))
        if "status" in patch:
            self.status = patch["status"]
        if "error" in patch:
            self.error = patch["error"] or ""
        if "path" in patch:
            self.path = patch["path"] or ""
        if "count" in patch:
            self.count = patch["count"] or 0

        progress = patch.get("progress", None)
        detail = patch.get("detail", None)

        if self.status == "done":
            self.bar.configure(progress_color=GREEN)
            self.bar.set(1.0)
            self.percent.configure(text="✓", text_color=GREEN)
            self.action.configure(
                text="↗", text_color=GREEN, hover_color=SURFACE_3, state="normal"
            )
            if detail:
                self.detail.configure(text=detail, text_color=FAINT)
            elif self.count > 1:
                self.detail.configure(text=f"{self.count} items saved", text_color=FAINT)
            else:
                self.detail.configure(text="Saved", text_color=FAINT)
        elif self.status == "error":
            self.bar.configure(progress_color=RED)
            self.percent.configure(text="!", text_color=RED)
            self.action.configure(
                text="↻", text_color=RED, hover_color=SURFACE_3, state="normal"
            )
            self.detail.configure(text="Failed — click for details", text_color=RED)
        elif self.status == "cancelled":
            self.bar.configure(progress_color=FAINT)
            self.percent.configure(text="—", text_color=FAINT)
            self.action.configure(
                text="↻", text_color=MUTED, hover_color=SURFACE_3, state="normal"
            )
            self.detail.configure(text="Cancelled", text_color=FAINT)
        elif self.status in {"downloading", "processing", "searching"}:
            self.bar.configure(progress_color=TEAL if self.status == "processing" else ACCENT)
            value = 0.0 if progress is None else max(0.0, min(1.0, progress))
            self.bar.set(value)
            self.percent.configure(
                text=f"{int(value * 100)}%", text_color=TEAL if self.status == "processing" else MUTED
            )
            self.action.configure(
                text="✕", text_color=MUTED, hover_color=SURFACE_3, state="normal"
            )
            if detail:
                self._last_detail = detail
                self.detail.configure(text=detail, text_color=FAINT)
        else:
            self.bar.configure(progress_color=BORDER)
            self.bar.set(0.0)
            self.percent.configure(text="--", text_color=FAINT)
            self.action.configure(
                text="✕", text_color=MUTED, hover_color=SURFACE_3, state="normal"
            )
            self.detail.configure(text="Waiting…", text_color=FAINT)

    def mark_cancelling(self) -> None:
        self.action.configure(state="disabled", text="…")
        self.detail.configure(text="Cancelling…", text_color=YELLOW)
        self.percent.configure(text="…", text_color=YELLOW)

    # ------------------------------------------------------------------

    def _on_action(self) -> None:
        if self.status == "done":
            self.app.open_path(self.path)
        elif self.status in {"error", "cancelled"}:
            self.app.retry_task(self.task.id)
        else:
            self.app.cancel_task(self.task.id)

    def _on_text_click(self, _event=None) -> None:
        if self.status == "error":
            self.app.show_error(self.task.id)

    def _on_double_click(self, _event=None) -> None:
        if self.status == "done":
            self.app.open_path(self.path)


def _pretty_size(size: int | float) -> str:
    if not size:
        return ""
    value = float(size)
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            return f"{value:.1f} {unit}"
        value /= 1024
    return ""


class HistoryCard(ctk.CTkFrame):
    def __init__(self, master, app: "NightwaveApp", entry: dict):
        super().__init__(
            master,
            fg_color=SURFACE_2,
            corner_radius=13,
            border_width=1,
            border_color=BORDER_SOFT,
        )
        self.app = app
        self.entry = entry
        self.grid_columnconfigure(1, weight=1)

        kind = entry.get("kind", "video")
        icon = "♫" if kind == "spotify" else ("≡" if kind == "playlist" else "▶")
        color = TEAL if kind == "spotify" else ACCENT
        ctk.CTkLabel(
            self,
            text=icon,
            width=46,
            height=46,
            corner_radius=10,
            fg_color=SURFACE_3,
            text_color=color,
            font=(FONT, 17),
        ).grid(row=0, column=0, rowspan=2, padx=(12, 11), pady=12)

        ctk.CTkLabel(
            self,
            text=entry.get("title", "Untitled"),
            font=(FONT_SEMI, 12),
            text_color=TEXT,
            anchor="w",
            justify="left",
            wraplength=520,
        ).grid(row=0, column=1, sticky="w", pady=(11, 0))

        meta_parts = [kind.capitalize()]
        if entry.get("ts"):
            meta_parts.append(time.strftime("%d %b %Y · %H:%M", time.localtime(entry["ts"])))
        if entry.get("size"):
            meta_parts.append(_pretty_size(entry["size"]))
        if entry.get("count", 1) > 1:
            meta_parts.append(f"{entry['count']} items")
        ctk.CTkLabel(
            self,
            text="  ·  ".join(meta_parts),
            font=(FONT, 9),
            text_color=MUTED,
            anchor="w",
        ).grid(row=1, column=1, sticky="w", pady=(1, 2))

        path_text = entry.get("path", "")
        ctk.CTkLabel(
            self,
            text=self._short_path(path_text),
            font=(MONO, 9),
            text_color=FAINT,
            anchor="w",
        ).grid(row=2, column=1, sticky="w", pady=(0, 11))

        actions = ctk.CTkFrame(self, fg_color="transparent")
        actions.grid(row=0, column=2, rowspan=3, sticky="e", padx=(10, 12), pady=10)
        SoundButton(
            actions,
            text="Open",
            width=64,
            height=30,
            corner_radius=8,
            fg_color=SURFACE_3,
            hover_color=BORDER,
            text_color=TEXT,
            font=(FONT, 10),
            command=lambda: self.app.open_path(path_text),
        ).pack(pady=(0, 5))
        SoundButton(
            actions,
            text="×",
            width=28,
            height=24,
            corner_radius=7,
            fg_color="transparent",
            hover_color=SURFACE_3,
            text_color=FAINT,
            font=(FONT, 12),
            command=lambda: self.app.remove_history(entry),
        ).pack(anchor="e")

    @staticmethod
    def _short_path(path: str) -> str:
        if not path:
            return ""
        return path if len(path) <= 78 else "…" + path[-77:]
