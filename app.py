"""Nightwave — a dark, simple video / MP3 / Spotify downloader."""

from __future__ import annotations

import io
import os
import queue
import subprocess
import sys
import threading
import time
import traceback
import urllib.request
import webbrowser
from pathlib import Path
from tkinter import filedialog, messagebox
import tkinter as tk

import customtkinter as ctk
from PIL import Image, ImageDraw, ImageOps

import config
import sounds
import spotify
from engine import DEFAULT_TEMPLATE, DownloadEngine, Task, find_ffmpeg
from theme import (
    ACCENT,
    ACCENT_DIM,
    ACCENT_HOVER,
    BG,
    BORDER,
    BORDER_SOFT,
    FAINT,
    FONT,
    FONT_SEMI,
    GREEN,
    MUTED,
    MONO,
    RED,
    SIDEBAR,
    SURFACE,
    SURFACE_2,
    SURFACE_3,
    TEAL,
    TEXT,
    YELLOW,
)
from widgets import (
    Card,
    EmptyState,
    HistoryCard,
    JobCard,
    SoundButton,
    make_icon,
    make_logo_image,
)

APP_TITLE = "Nightwave"
VERSION = config.APP_VERSION


def _count(count: int, noun: str) -> str:
    return f"{count} {noun}" if count == 1 else f"{count} {noun}s"


PAGE_INFO = {
    "download": ("Downloader", "Video, playlists and MP3s — all in one queue."),
    "spotify": ("Spotify", "Turn Spotify links into tagged MP3 files."),
    "history": ("History", "Everything you have saved, in one place."),
    "settings": ("Settings", "Make Nightwave work the way you like."),
}


class NightwaveApp(ctk.CTk):
    def __init__(self) -> None:
        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("dark-blue")
        super().__init__(fg_color=BG)

        self.settings = config.load_settings()
        self.history = config.load_history()
        self.ffmpeg = find_ffmpeg()
        self.events: queue.Queue = queue.Queue()
        self.engine = DownloadEngine(self._emit, self.ffmpeg)
        self.tasks: dict[str, Task] = {}
        self.cards: dict[str, JobCard] = {}
        self.history_cards: list[HistoryCard] = []
        self._history_ids: set[str] = set()
        self.thumb_cache: dict[str, ctk.CTkImage | None] = {}
        self.thumb_loading: set[str] = set()
        self.current_page = "download"
        self.spotify_resolution: spotify.Resolution | None = None
        self.resolve_token = 0
        self._spotify_cover_url: str | None = None
        self._log_lines: list[tuple[str, str, str]] = []
        self._log_window: ctk.CTkToplevel | None = None
        self._log_text: tk.Text | None = None
        self._url_placeholder = False
        self._closing = False

        self.title(f"{APP_TITLE} — Video & Music Downloader")
        self.geometry(self._center_geometry(1240, 840))
        self.minsize(1080, 760)
        self._set_icon()
        self._use_dark_titlebar()

        self.mode_var = tk.StringVar(value="Video" if self.settings["mode"] == "video" else "MP3")
        self.video_quality_var = tk.StringVar(value=self.settings["video_quality"])
        self.audio_bitrate_var = tk.StringVar(value=self.settings["mp3_bitrate"])
        self.playlist_var = tk.BooleanVar(value=self.settings["playlist"])
        self.cover_var = tk.BooleanVar(value=self.settings["embed_cover"])
        self.out_var = tk.StringVar(value=self.settings["output_dir"])

        # Settings-page variables are separate so changes only apply on Save.
        self.set_out_var = tk.StringVar(value=self.settings["output_dir"])
        self.set_quality_var = tk.StringVar(value=self.settings["video_quality"])
        self.set_bitrate_var = tk.StringVar(value=self.settings["mp3_bitrate"])
        self.set_template_var = tk.StringVar(value=self.settings["filename_template"])
        self.set_playlist_var = tk.BooleanVar(value=self.settings["playlist"])
        self.set_cover_var = tk.BooleanVar(value=self.settings["embed_cover"])
        self.set_sounds_var = tk.BooleanVar(value=self.settings["ui_sounds"])
        sounds.set_enabled(self.settings["ui_sounds"])
        self.set_client_id_var = tk.StringVar(value=self.settings["spotify_client_id"])
        self.set_client_secret_var = tk.StringVar(value=self.settings["spotify_client_secret"])

        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)
        self._build_sidebar()
        self._build_main()
        self._show_page("download")
        self._relayout_queue()
        self._refresh_history()
        self._update_engine_pills()
        self._append_log("info", f"{APP_TITLE} {VERSION} ready")
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.after(80, self._poll_events)

    # --------------------------------------------------------------- window

    def _center_geometry(self, width: int, height: int) -> str:
        try:
            screen_w = self.winfo_screenwidth()
            screen_h = self.winfo_screenheight()
        except tk.TclError:
            screen_w, screen_h = 1920, 1080
        x = max(0, (screen_w - width) // 2)
        y = max(0, (screen_h - height) // 2 - 20)
        return f"{width}x{height}+{x}+{y}"

    def _set_icon(self) -> None:
        icon = Path(__file__).resolve().parent / "assets" / "icon.ico"
        try:
            if not icon.is_file():
                make_icon(icon)
            self.iconbitmap(str(icon))
        except Exception:  # noqa: BLE001 - icon is cosmetic
            pass

    def _use_dark_titlebar(self, window=None) -> None:
        """Match the Windows title bar to the graphite theme."""
        if sys.platform != "win32":
            return
        try:
            import ctypes

            target = window or self
            enabled = ctypes.c_int(1)
            hwnd = ctypes.windll.user32.GetParent(target.winfo_id())
            for attribute in (20, 19):  # DWMWA_USE_IMMERSIVE_DARK_MODE
                result = ctypes.windll.dwmapi.DwmSetWindowAttribute(
                    hwnd, attribute, ctypes.byref(enabled), ctypes.sizeof(enabled)
                )
                if result == 0:
                    break
        except Exception:  # noqa: BLE001 - cosmetic
            pass

    # -------------------------------------------------------------- sidebar

    def _build_sidebar(self) -> None:
        self.sidebar = ctk.CTkFrame(
            self, width=228, corner_radius=0, fg_color=SIDEBAR, border_width=0
        )
        self.sidebar.grid(row=0, column=0, sticky="nsew")
        self.sidebar.grid_propagate(False)
        self.sidebar.grid_columnconfigure(0, weight=1)
        self.sidebar.grid_rowconfigure(5, weight=1)

        brand = ctk.CTkFrame(self.sidebar, fg_color="transparent")
        brand.grid(row=0, column=0, sticky="ew", padx=18, pady=(24, 30))
        brand.grid_columnconfigure(1, weight=1)
        logo = make_logo_image(80)
        self.logo_image = ctk.CTkImage(light_image=logo, dark_image=logo, size=(40, 40))
        ctk.CTkLabel(brand, text="", image=self.logo_image, width=40, height=40).grid(
            row=0, column=0, rowspan=2, sticky="w", padx=(0, 10)
        )
        ctk.CTkLabel(
            brand, text=APP_TITLE, font=(FONT_SEMI, 18), text_color=TEXT, anchor="w"
        ).grid(row=0, column=1, sticky="w")
        ctk.CTkLabel(
            brand, text=f"v{VERSION}", font=(FONT, 9), text_color=FAINT, anchor="w"
        ).grid(row=1, column=1, sticky="w", pady=(1, 0))

        ctk.CTkLabel(
            self.sidebar,
            text="WORKSPACE",
            font=(FONT_SEMI, 8),
            text_color=FAINT,
            anchor="w",
        ).grid(row=1, column=0, sticky="ew", padx=22, pady=(0, 7))

        self.nav_buttons: dict[str, ctk.CTkButton] = {}
        items = [
            ("download", "↓", "Download"),
            ("spotify", "♫", "Spotify"),
            ("history", "◷", "History"),
        ]
        for row, (key, icon, label) in enumerate(items, start=2):
            button = SoundButton(
                self.sidebar,
                text=f"  {icon}    {label}",
                height=42,
                corner_radius=10,
                fg_color="transparent",
                hover_color=SURFACE_2,
                text_color=MUTED,
                font=(FONT, 12),
                anchor="w",
                command=lambda page=key: self._show_page(page),
            )
            button.grid(row=row, column=0, sticky="ew", padx=12, pady=2)
            self.nav_buttons[key] = button

        settings_button = SoundButton(
            self.sidebar,
            text="  ⚙    Settings",
            height=42,
            corner_radius=10,
            fg_color="transparent",
            hover_color=SURFACE_2,
            text_color=MUTED,
            font=(FONT, 12),
            anchor="w",
            command=lambda: self._show_page("settings"),
        )
        settings_button.grid(row=6, column=0, sticky="ew", padx=12, pady=(6, 10))
        self.nav_buttons["settings"] = settings_button

        status = ctk.CTkFrame(
            self.sidebar,
            fg_color=SURFACE,
            corner_radius=12,
            border_width=1,
            border_color=BORDER_SOFT,
        )
        status.grid(row=7, column=0, sticky="ew", padx=14, pady=(0, 10))
        status.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(
            status,
            text="ENGINE",
            font=(FONT_SEMI, 8),
            text_color=FAINT,
            anchor="w",
        ).grid(row=0, column=0, sticky="w", padx=12, pady=(10, 2))
        self.side_ytdlp = ctk.CTkLabel(
            status,
            text="yt-dlp",
            font=(MONO, 9),
            text_color=MUTED,
            anchor="w",
        )
        self.side_ytdlp.grid(row=1, column=0, sticky="w", padx=12)
        self.side_ffmpeg = ctk.CTkLabel(
            status,
            text="● ffmpeg",
            font=(MONO, 9),
            text_color=MUTED,
            anchor="w",
        )
        self.side_ffmpeg.grid(row=2, column=0, sticky="w", padx=12, pady=(2, 10))

        ctk.CTkLabel(
            self.sidebar,
            text="local · private · no account",
            font=(FONT, 8),
            text_color=FAINT,
            anchor="center",
        ).grid(row=8, column=0, sticky="ew", padx=10, pady=(0, 16))

    # ----------------------------------------------------------------- main

    def _build_main(self) -> None:
        self.main = ctk.CTkFrame(self, fg_color=BG, corner_radius=0)
        self.main.grid(row=0, column=1, sticky="nsew")
        self.main.grid_columnconfigure(0, weight=1)
        self.main.grid_rowconfigure(1, weight=1)

        header = ctk.CTkFrame(self.main, fg_color=BG)
        header.grid(row=0, column=0, sticky="ew", padx=26, pady=(22, 12))
        header.grid_columnconfigure(0, weight=1)

        titles = ctk.CTkFrame(header, fg_color="transparent")
        titles.grid(row=0, column=0, sticky="w")
        self.header_title = ctk.CTkLabel(
            titles, text="Downloader", font=(FONT_SEMI, 24), text_color=TEXT, anchor="w"
        )
        self.header_title.pack(anchor="w")
        self.header_sub = ctk.CTkLabel(
            titles,
            text=PAGE_INFO["download"][1],
            font=(FONT, 11),
            text_color=MUTED,
            anchor="w",
        )
        self.header_sub.pack(anchor="w", pady=(2, 0))

        pills = ctk.CTkFrame(header, fg_color="transparent")
        pills.grid(row=0, column=1, sticky="e")
        self.ytdlp_pill = ctk.CTkLabel(
            pills,
            text="yt-dlp",
            font=(MONO, 9),
            text_color=MUTED,
            fg_color=SURFACE,
            corner_radius=10,
            padx=11,
            pady=6,
        )
        self.ytdlp_pill.pack(side="left", padx=(0, 7))
        self.ffmpeg_pill = ctk.CTkLabel(
            pills,
            text="● ffmpeg",
            font=(MONO, 9),
            text_color=MUTED,
            fg_color=SURFACE,
            corner_radius=10,
            padx=11,
            pady=6,
        )
        self.ffmpeg_pill.pack(side="left")

        self.header_line = tk.Canvas(header, height=2, bg=BG, highlightthickness=0, bd=0)
        self.header_line.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(14, 0))
        self.header_line.bind("<Configure>", self._paint_gradient)

        self.body = ctk.CTkFrame(self.main, fg_color=BG, corner_radius=0)
        self.body.grid(row=1, column=0, sticky="nsew", padx=26, pady=(0, 12))
        self.body.grid_columnconfigure(0, weight=1)
        self.body.grid_rowconfigure(0, weight=1)

        self.page_host = ctk.CTkFrame(self.body, fg_color=BG, corner_radius=0)
        self.page_host.grid(row=0, column=0, sticky="nsew")
        self.page_host.grid_columnconfigure(0, weight=1)
        self.page_host.grid_rowconfigure(0, weight=1)

        self.pages: dict[str, ctk.CTkFrame] = {
            "download": self._build_download_page(),
            "spotify": self._build_spotify_page(),
            "history": self._build_history_page(),
            "settings": self._build_settings_page(),
        }
        for page in self.pages.values():
            page.grid(row=0, column=0, sticky="nsew")
            page.grid_remove()

        self.queue_panel = self._build_queue_panel()
        self.queue_panel.grid(row=0, column=1, sticky="nsew", padx=(18, 0))

        border = ctk.CTkFrame(self.main, fg_color=BORDER_SOFT, height=1, corner_radius=0)
        border.grid(row=2, column=0, sticky="ew")
        self._build_statusbar()

    def _paint_gradient(self, _event=None) -> None:
        width = max(2, self.header_line.winfo_width())
        self.header_line.delete("all")
        for x in range(width):
            t = x / max(1, width - 1)
            r = int(0x6A + (0x20 - 0x6A) * t)
            g = int(0x6A + (0x20 - 0x6A) * t)
            b = int(0x73 + (0x24 - 0x73) * t)
            self.header_line.create_line(x, 0, x, 2, fill=f"#{r:02x}{g:02x}{b:02x}")

    def _build_statusbar(self) -> None:
        bar = ctk.CTkFrame(self.main, fg_color=SIDEBAR, corner_radius=0, height=34)
        bar.grid(row=3, column=0, sticky="ew")
        bar.grid_propagate(False)
        bar.grid_columnconfigure(1, weight=1)
        self.status_dot = ctk.CTkLabel(
            bar, text="●", font=(FONT, 9), text_color=GREEN, width=12
        )
        self.status_dot.grid(row=0, column=0, padx=(26, 7))
        self.status_text = ctk.CTkLabel(
            bar,
            text="Ready",
            font=(FONT, 9),
            text_color=MUTED,
            anchor="w",
        )
        self.status_text.grid(row=0, column=1, sticky="w")
        SoundButton(
            bar,
            text="Activity log",
            width=82,
            height=24,
            corner_radius=7,
            fg_color="transparent",
            hover_color=SURFACE_2,
            text_color=FAINT,
            font=(FONT, 9),
            command=self._open_log,
        ).grid(row=0, column=2, padx=(8, 20))

    # -------------------------------------------------------------- pages

    def _page(self) -> ctk.CTkFrame:
        return ctk.CTkFrame(self.page_host, fg_color=BG, corner_radius=0)

    def _build_download_page(self) -> ctk.CTkFrame:
        page = self._page()
        page.grid_columnconfigure(0, weight=1)
        page.grid_rowconfigure(6, weight=1)

        links = Card(page, "Links")
        links.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        body = links.body
        body.grid_columnconfigure(0, weight=1)

        self.url_text = ctk.CTkTextbox(
            body,
            height=92,
            corner_radius=10,
            border_width=1,
            border_color=BORDER,
            fg_color=BG,
            text_color=TEXT,
            font=(MONO, 10),
            wrap="none",
            activate_scrollbars=True,
            scrollbar_button_color=SURFACE_3,
            scrollbar_button_hover_color=BORDER,
        )
        self.url_text.grid(row=0, column=0, sticky="ew")
        self.url_text.bind("<Control-Return>", lambda _e: self._start_download())
        self.url_text.bind("<FocusIn>", self._url_focus_in, add="+")
        self.url_text.bind("<FocusOut>", self._url_focus_out, add="+")
        self._show_url_placeholder()

        side = ctk.CTkFrame(body, fg_color="transparent")
        side.grid(row=0, column=1, sticky="n", padx=(9, 0))
        SoundButton(
            side,
            text="Paste",
            width=64,
            height=31,
            corner_radius=8,
            fg_color=SURFACE_2,
            hover_color=SURFACE_3,
            border_width=1,
            border_color=BORDER,
            text_color=TEXT,
            font=(FONT, 10),
            command=self._paste_url,
        ).pack(pady=(0, 6))
        SoundButton(
            side,
            text="Clear",
            width=64,
            height=31,
            corner_radius=8,
            fg_color="transparent",
            hover_color=SURFACE_2,
            text_color=FAINT,
            font=(FONT, 10),
            command=self._clear_url,
        ).pack()

        ctk.CTkLabel(
            body,
            text="One link per line  ·  YouTube, Vimeo, TikTok, X, SoundCloud, direct files  ·  Ctrl+Enter starts",
            font=(FONT, 9),
            text_color=FAINT,
            anchor="w",
        ).grid(row=1, column=0, columnspan=2, sticky="w", pady=(8, 0))

        fmt = Card(page, "Format")
        fmt.grid(row=1, column=0, sticky="ew", pady=(0, 10))
        fbody = fmt.body
        fbody.grid_columnconfigure(2, weight=1)

        ctk.CTkLabel(
            fbody, text="Mode", font=(FONT, 10), text_color=MUTED, width=58, anchor="w"
        ).grid(row=0, column=0, sticky="w")
        self.mode_seg = ctk.CTkSegmentedButton(
            fbody,
            values=["Video", "MP3"],
            variable=self.mode_var,
            command=self._on_mode_change,
            height=32,
            corner_radius=9,
            border_width=0,
            fg_color=SURFACE_2,
            selected_color=ACCENT,
            selected_hover_color=ACCENT_HOVER,
            unselected_color=SURFACE_2,
            unselected_hover_color=BORDER,
            text_color=TEXT,
            font=(FONT, 11),
        )
        self.mode_seg.grid(row=0, column=1, sticky="w")
        self.playlist_switch = ctk.CTkSwitch(
            fbody,
            text="Allow playlists",
            variable=self.playlist_var,
            font=(FONT, 10),
            text_color=MUTED,
            progress_color=ACCENT,
            button_color=TEXT,
            button_hover_color="#FFFFFF",
        )
        self.playlist_switch.grid(row=0, column=2, sticky="e", padx=(10, 0))

        ctk.CTkLabel(
            fbody,
            text="Quality",
            font=(FONT, 10),
            text_color=MUTED,
            width=58,
            anchor="w",
        ).grid(row=1, column=0, sticky="w", pady=(10, 0))
        self.video_seg = ctk.CTkSegmentedButton(
            fbody,
            values=config.VIDEO_QUALITIES,
            variable=self.video_quality_var,
            height=32,
            corner_radius=9,
            border_width=0,
            fg_color=SURFACE_2,
            selected_color=ACCENT,
            selected_hover_color=ACCENT_HOVER,
            unselected_color=SURFACE_2,
            unselected_hover_color=BORDER,
            text_color=TEXT,
            font=(FONT, 10),
        )
        self.video_seg.grid(row=1, column=1, sticky="w", pady=(10, 0))
        self.audio_seg = ctk.CTkSegmentedButton(
            fbody,
            values=config.MP3_BITRATES,
            variable=self.audio_bitrate_var,
            height=32,
            corner_radius=9,
            border_width=0,
            fg_color=SURFACE_2,
            selected_color=ACCENT,
            selected_hover_color=ACCENT_HOVER,
            unselected_color=SURFACE_2,
            unselected_hover_color=BORDER,
            text_color=TEXT,
            font=(FONT, 10),
        )
        self.audio_seg.grid(row=1, column=1, sticky="w", pady=(10, 0))
        self.bitrate_unit = ctk.CTkLabel(
            fbody, text="kbps", font=(FONT, 9), text_color=FAINT, anchor="w"
        )
        self.bitrate_unit.grid(row=1, column=2, sticky="w", padx=(8, 0), pady=(10, 0))

        self.options_row = ctk.CTkFrame(fbody, fg_color="transparent")
        self.options_row.grid(row=2, column=0, columnspan=3, sticky="ew", pady=(10, 0))
        ctk.CTkLabel(
            self.options_row,
            text="Options",
            font=(FONT, 10),
            text_color=MUTED,
            width=58,
            anchor="w",
        ).pack(side="left")
        self.cover_switch = ctk.CTkSwitch(
            self.options_row,
            text="Embed cover art",
            variable=self.cover_var,
            font=(FONT, 10),
            text_color=MUTED,
            progress_color=ACCENT,
            button_color=TEXT,
            button_hover_color="#FFFFFF",
        )
        self.cover_switch.pack(side="left")

        output = Card(page, "Save to")
        output.grid(row=2, column=0, sticky="ew", pady=(0, 12))
        obody = output.body
        obody.grid_columnconfigure(0, weight=1)
        ctk.CTkEntry(
            obody,
            textvariable=self.out_var,
            height=38,
            corner_radius=9,
            fg_color=BG,
            border_color=BORDER,
            text_color=TEXT,
            font=(MONO, 9),
        ).grid(row=0, column=0, sticky="ew")
        SoundButton(
            obody,
            text="Browse",
            width=82,
            height=38,
            corner_radius=9,
            fg_color=SURFACE_2,
            hover_color=SURFACE_3,
            border_width=1,
            border_color=BORDER,
            text_color=TEXT,
            font=(FONT, 10),
            command=self._choose_folder,
        ).grid(row=0, column=1, padx=(8, 0))
        SoundButton(
            obody,
            text="Open",
            width=62,
            height=38,
            corner_radius=9,
            fg_color="transparent",
            hover_color=SURFACE_2,
            text_color=FAINT,
            font=(FONT, 10),
            command=self._open_output,
        ).grid(row=0, column=2, padx=(6, 0))

        self.download_btn = SoundButton(
            page,
            text="Download",
            height=48,
            corner_radius=12,
            font=(FONT_SEMI, 14),
            fg_color=ACCENT,
            hover_color=ACCENT_HOVER,
            text_color="#FFFFFF",
            command=self._start_download,
        )
        self.download_btn.grid(row=3, column=0, sticky="ew", pady=(0, 5))

        ctk.CTkLabel(
            page,
            text="Video is merged to MP4 · audio is converted and tagged with ffmpeg",
            font=(FONT, 9),
            text_color=FAINT,
            anchor="w",
        ).grid(row=4, column=0, sticky="w", pady=(0, 2))

        SoundButton(
            page,
            text="Spotify link? Use the Spotify tab  →",
            height=24,
            corner_radius=7,
            fg_color="transparent",
            hover_color=SURFACE_2,
            text_color=TEAL,
            font=(FONT, 9),
            anchor="w",
            command=lambda: self._show_page("spotify"),
        ).grid(row=5, column=0, sticky="w", pady=(0, 0))

        self._on_mode_change(self.mode_var.get(), save=False)
        return page

    def _build_spotify_page(self) -> ctk.CTkFrame:
        page = self._page()
        page.grid_columnconfigure(0, weight=1)
        page.grid_rowconfigure(2, weight=1)

        banner = ctk.CTkFrame(
            page,
            fg_color=SURFACE_2,
            corner_radius=12,
            border_width=1,
            border_color=BORDER,
        )
        banner.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        ctk.CTkLabel(
            banner,
            text="Spotify streams are DRM-protected. Nightwave finds each track on YouTube, converts it to MP3 and writes Spotify's title, artist, album and cover art into the file.",
            font=(FONT, 9),
            text_color=MUTED,
            anchor="w",
            justify="left",
            wraplength=760,
        ).pack(anchor="w", padx=14, pady=10)

        link = Card(page, "Spotify link")
        link.grid(row=1, column=0, sticky="ew", pady=(0, 10))
        lbody = link.body
        lbody.grid_columnconfigure(0, weight=1)
        self.spotify_entry = ctk.CTkEntry(
            lbody,
            placeholder_text="https://open.spotify.com/track/…",
            placeholder_text_color=FAINT,
            height=38,
            corner_radius=9,
            fg_color=BG,
            border_color=BORDER,
            text_color=TEXT,
            font=(FONT, 10),
        )
        self.spotify_entry.grid(row=0, column=0, sticky="ew")
        self.spotify_entry.bind("<Return>", lambda _e: self._resolve_spotify())
        SoundButton(
            lbody,
            text="Paste",
            width=64,
            height=38,
            corner_radius=9,
            fg_color=SURFACE_2,
            hover_color=SURFACE_3,
            border_width=1,
            border_color=BORDER,
            text_color=TEXT,
            font=(FONT, 10),
            command=self._paste_spotify,
        ).grid(row=0, column=1, padx=(8, 0))
        self.resolve_btn = SoundButton(
            lbody,
            text="Resolve",
            width=92,
            height=38,
            corner_radius=9,
            fg_color=ACCENT,
            hover_color=ACCENT_HOVER,
            text_color="#FFFFFF",
            font=(FONT_SEMI, 10),
            command=self._resolve_spotify,
        )
        self.resolve_btn.grid(row=0, column=2, padx=(8, 0))
        ctk.CTkLabel(
            lbody,
            text="Tracks, albums, playlists and artists  ·  one link at a time",
            font=(FONT, 9),
            text_color=FAINT,
            anchor="w",
        ).grid(row=1, column=0, columnspan=3, sticky="w", pady=(8, 0))

        result = Card(page, "Tracks")
        result.grid(row=2, column=0, sticky="nsew", pady=(0, 10))
        result.grid_rowconfigure(1, weight=1)
        rbody = result.body
        rbody.grid_columnconfigure(1, weight=1)
        rbody.grid_rowconfigure(2, weight=1)

        self.spotify_cover = ctk.CTkLabel(
            rbody,
            text="♫",
            width=46,
            height=46,
            corner_radius=10,
            fg_color=SURFACE_3,
            text_color=TEAL,
            font=(FONT, 18),
        )
        self.spotify_cover.grid(row=0, column=0, rowspan=2, sticky="nw", padx=(0, 10))
        self.spotify_name = ctk.CTkLabel(
            rbody,
            text="No link resolved",
            font=(FONT_SEMI, 12),
            text_color=TEXT,
            anchor="w",
        )
        self.spotify_name.grid(row=0, column=1, sticky="w")
        self.spotify_source = ctk.CTkLabel(
            rbody,
            text="Paste a link and press Resolve",
            font=(FONT, 9),
            text_color=MUTED,
            anchor="w",
        )
        self.spotify_source.grid(row=1, column=1, sticky="w", pady=(1, 8))

        preview_frame = ctk.CTkFrame(rbody, fg_color=SURFACE_2, corner_radius=9)
        preview_frame.grid(row=2, column=0, columnspan=2, sticky="nsew")
        preview_frame.grid_columnconfigure(0, weight=1)
        preview_frame.grid_rowconfigure(0, weight=1)
        self.spotify_text = tk.Text(
            preview_frame,
            height=7,
            bg=SURFACE_2,
            fg=TEXT,
            insertbackground=TEXT,
            selectbackground=ACCENT_DIM,
            relief="flat",
            borderwidth=0,
            highlightthickness=0,
            wrap="none",
            font=(FONT, 10),
            padx=12,
            pady=9,
            state="disabled",
        )
        self.spotify_text.grid(row=0, column=0, sticky="nsew")
        preview_scroll = ctk.CTkScrollbar(
            preview_frame,
            command=self.spotify_text.yview,
            width=11,
            button_color=SURFACE_3,
            button_hover_color=BORDER,
        )
        preview_scroll.grid(row=0, column=1, sticky="ns")
        self.spotify_text.configure(yscrollcommand=preview_scroll.set)
        self.spotify_text.tag_configure("muted", foreground=FAINT, font=(FONT, 10))
        self.spotify_text.tag_configure("idx", foreground=ACCENT, font=(MONO, 9))
        self.spotify_text.tag_configure("title", foreground=TEXT, font=(FONT_SEMI, 10))
        self.spotify_text.tag_configure("artist", foreground=MUTED, font=(FONT, 9))
        self.spotify_text.tag_configure("dur", foreground=FAINT, font=(MONO, 9))
        self._set_spotify_preview_empty()

        controls = Card(page, "Output")
        controls.grid(row=3, column=0, sticky="ew", pady=(0, 10))
        cbody = controls.body
        cbody.grid_columnconfigure(1, weight=1)
        ctk.CTkLabel(
            cbody, text="Save to", font=(FONT, 10), text_color=MUTED, width=54, anchor="w"
        ).grid(row=0, column=0, sticky="w")
        ctk.CTkEntry(
            cbody,
            textvariable=self.out_var,
            height=36,
            corner_radius=9,
            fg_color=BG,
            border_color=BORDER,
            text_color=TEXT,
            font=(MONO, 9),
        ).grid(row=0, column=1, sticky="ew")
        SoundButton(
            cbody,
            text="Browse",
            width=78,
            height=36,
            corner_radius=9,
            fg_color=SURFACE_2,
            hover_color=SURFACE_3,
            border_width=1,
            border_color=BORDER,
            text_color=TEXT,
            font=(FONT, 10),
            command=self._choose_folder,
        ).grid(row=0, column=2, padx=(8, 0))
        ctk.CTkLabel(
            cbody, text="Bitrate", font=(FONT, 10), text_color=MUTED, width=54, anchor="w"
        ).grid(row=1, column=0, sticky="w", pady=(10, 0))
        self.spotify_bitrate = ctk.CTkSegmentedButton(
            cbody,
            values=config.MP3_BITRATES,
            variable=self.audio_bitrate_var,
            height=32,
            corner_radius=9,
            border_width=0,
            fg_color=SURFACE_2,
            selected_color=ACCENT,
            selected_hover_color=ACCENT_HOVER,
            unselected_color=SURFACE_2,
            unselected_hover_color=BORDER,
            text_color=TEXT,
            font=(FONT, 10),
        )
        self.spotify_bitrate.grid(row=1, column=1, sticky="w", pady=(10, 0))
        self.spotify_cover_switch = ctk.CTkSwitch(
            cbody,
            text="Cover art",
            variable=self.cover_var,
            font=(FONT, 10),
            text_color=MUTED,
            progress_color=ACCENT,
            button_color=TEXT,
            button_hover_color="#FFFFFF",
        )
        self.spotify_cover_switch.grid(row=1, column=2, sticky="e", pady=(10, 0))

        self.spotify_download_btn = SoundButton(
            page,
            text="Download all as MP3",
            height=48,
            corner_radius=12,
            font=(FONT_SEMI, 14),
            fg_color=ACCENT,
            hover_color=ACCENT_HOVER,
            text_color="#FFFFFF",
            state="disabled",
            command=self._download_spotify,
        )
        self.spotify_download_btn.grid(row=4, column=0, sticky="ew", pady=(0, 5))
        ctk.CTkLabel(
            page,
            text="Audio is matched on YouTube · use a VPN or API keys in Settings if Spotify is blocked in your region",
            font=(FONT, 9),
            text_color=FAINT,
            anchor="w",
        ).grid(row=5, column=0, sticky="w")
        return page

    def _build_history_page(self) -> ctk.CTkFrame:
        page = self._page()
        page.grid_columnconfigure(0, weight=1)
        page.grid_rowconfigure(1, weight=1)
        toolbar = ctk.CTkFrame(page, fg_color="transparent")
        toolbar.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        toolbar.grid_columnconfigure(0, weight=1)
        self.history_count = ctk.CTkLabel(
            toolbar,
            text="0 downloads",
            font=(FONT, 10),
            text_color=MUTED,
            anchor="w",
        )
        self.history_count.grid(row=0, column=0, sticky="w")
        SoundButton(
            toolbar,
            text="Clear history",
            width=104,
            height=30,
            corner_radius=8,
            fg_color="transparent",
            hover_color=SURFACE_2,
            text_color=FAINT,
            font=(FONT, 9),
            command=self._clear_history,
        ).grid(row=0, column=1, sticky="e")

        self.history_scroll = ctk.CTkScrollableFrame(
            page,
            fg_color="transparent",
            corner_radius=0,
            scrollbar_button_color=SURFACE_3,
            scrollbar_button_hover_color=BORDER,
        )
        self.history_scroll.grid(row=1, column=0, sticky="nsew")
        self.history_scroll.grid_columnconfigure(0, weight=1)
        return page

    def _build_settings_page(self) -> ctk.CTkFrame:
        page = self._page()
        page.grid_columnconfigure(0, weight=1)
        page.grid_rowconfigure(0, weight=1)

        scroll = ctk.CTkScrollableFrame(
            page,
            fg_color="transparent",
            corner_radius=0,
            scrollbar_button_color=SURFACE_3,
            scrollbar_button_hover_color=BORDER,
        )
        scroll.grid(row=0, column=0, sticky="nsew")
        scroll.grid_columnconfigure(0, weight=1)
        content = ctk.CTkFrame(scroll, fg_color="transparent")
        content.grid(row=0, column=0, sticky="ew", padx=(0, 4))
        content.grid_columnconfigure(0, weight=1)
        content.grid_columnconfigure(1, weight=1)

        downloads = Card(content, "Downloads")
        downloads.grid(row=0, column=0, sticky="nsew", padx=(0, 8), pady=(0, 10))
        d = downloads.body
        d.grid_columnconfigure(1, weight=1)
        self._setting_label(d, "Default folder", 0)
        ctk.CTkEntry(
            d,
            textvariable=self.set_out_var,
            height=36,
            corner_radius=9,
            fg_color=BG,
            border_color=BORDER,
            text_color=TEXT,
            font=(MONO, 9),
        ).grid(row=0, column=1, sticky="ew")
        SoundButton(
            d,
            text="Browse",
            width=74,
            height=36,
            corner_radius=9,
            fg_color=SURFACE_2,
            hover_color=SURFACE_3,
            border_width=1,
            border_color=BORDER,
            text_color=TEXT,
            font=(FONT, 9),
            command=self._choose_settings_folder,
        ).grid(row=0, column=2, padx=(7, 0))

        self._setting_label(d, "Video quality", 1)
        ctk.CTkOptionMenu(
            d,
            values=config.VIDEO_QUALITIES,
            variable=self.set_quality_var,
            height=34,
            corner_radius=9,
            fg_color=SURFACE_2,
            button_color=SURFACE_3,
            button_hover_color=BORDER,
            dropdown_fg_color=SURFACE_2,
            dropdown_hover_color=SURFACE_3,
            text_color=TEXT,
            font=(FONT, 10),
            dropdown_font=(FONT, 10),
        ).grid(row=1, column=1, sticky="w", pady=(10, 0))

        self._setting_label(d, "MP3 bitrate", 2)
        ctk.CTkOptionMenu(
            d,
            values=config.MP3_BITRATES,
            variable=self.set_bitrate_var,
            height=34,
            corner_radius=9,
            fg_color=SURFACE_2,
            button_color=SURFACE_3,
            button_hover_color=BORDER,
            dropdown_fg_color=SURFACE_2,
            dropdown_hover_color=SURFACE_3,
            text_color=TEXT,
            font=(FONT, 10),
            dropdown_font=(FONT, 10),
        ).grid(row=2, column=1, sticky="w", pady=(10, 0))

        self._setting_label(d, "Filename", 3)
        ctk.CTkEntry(
            d,
            textvariable=self.set_template_var,
            height=36,
            corner_radius=9,
            fg_color=BG,
            border_color=BORDER,
            text_color=TEXT,
            font=(MONO, 9),
        ).grid(row=3, column=1, columnspan=2, sticky="ew", pady=(10, 0))
        ctk.CTkLabel(
            d,
            text="yt-dlp template · %(title)s [%(id)s].%(ext)s",
            font=(FONT, 8),
            text_color=FAINT,
            anchor="w",
        ).grid(row=4, column=1, columnspan=2, sticky="w", pady=(4, 0))

        ctk.CTkSwitch(
            d,
            text="Allow playlists by default",
            variable=self.set_playlist_var,
            font=(FONT, 9),
            text_color=MUTED,
            progress_color=ACCENT,
            button_color=TEXT,
            button_hover_color="#FFFFFF",
        ).grid(row=5, column=1, columnspan=2, sticky="w", pady=(12, 0))
        ctk.CTkSwitch(
            d,
            text="Embed cover art in MP3s",
            variable=self.set_cover_var,
            font=(FONT, 9),
            text_color=MUTED,
            progress_color=ACCENT,
            button_color=TEXT,
            button_hover_color="#FFFFFF",
        ).grid(row=6, column=1, columnspan=2, sticky="w", pady=(7, 0))
        ctk.CTkSwitch(
            d,
            text="Button click sounds",
            variable=self.set_sounds_var,
            command=self._toggle_sounds,
            font=(FONT, 9),
            text_color=MUTED,
            progress_color=ACCENT,
            button_color=TEXT,
            button_hover_color="#FFFFFF",
        ).grid(row=7, column=1, columnspan=2, sticky="w", pady=(7, 0))

        spotify_card = Card(content, "Spotify API")
        spotify_card.grid(row=0, column=1, sticky="nsew", padx=(8, 0), pady=(0, 10))
        s = spotify_card.body
        s.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(
            s,
            text="Optional. Spotify hides playlist and album details in some regions. A free developer app makes list lookups reliable; single tracks work without it.",
            font=(FONT, 9),
            text_color=MUTED,
            justify="left",
            wraplength=330,
            anchor="w",
        ).grid(row=0, column=0, sticky="w")
        ctk.CTkLabel(
            s, text="Client ID", font=(FONT, 9), text_color=FAINT, anchor="w"
        ).grid(row=1, column=0, sticky="w", pady=(12, 3))
        ctk.CTkEntry(
            s,
            textvariable=self.set_client_id_var,
            height=34,
            corner_radius=9,
            fg_color=BG,
            border_color=BORDER,
            text_color=TEXT,
            font=(MONO, 9),
        ).grid(row=2, column=0, sticky="ew")
        ctk.CTkLabel(
            s, text="Client Secret", font=(FONT, 9), text_color=FAINT, anchor="w"
        ).grid(row=3, column=0, sticky="w", pady=(9, 3))
        ctk.CTkEntry(
            s,
            textvariable=self.set_client_secret_var,
            height=34,
            corner_radius=9,
            fg_color=BG,
            border_color=BORDER,
            text_color=TEXT,
            font=(MONO, 9),
            show="•",
        ).grid(row=4, column=0, sticky="ew")
        SoundButton(
            s,
            text="Open Spotify Developer Dashboard ↗",
            height=32,
            corner_radius=8,
            fg_color="transparent",
            hover_color=SURFACE_2,
            text_color=TEAL,
            font=(FONT, 9),
            anchor="w",
            command=lambda: webbrowser.open("https://developer.spotify.com/dashboard"),
        ).grid(row=5, column=0, sticky="w", pady=(10, 0))
        ctk.CTkLabel(
            s,
            text="Stored locally in settings.json — never sent anywhere except accounts.spotify.com.",
            font=(FONT, 8),
            text_color=FAINT,
            justify="left",
            wraplength=330,
            anchor="w",
        ).grid(row=6, column=0, sticky="w", pady=(4, 0))

        system = Card(content, "System")
        system.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(0, 10))
        sysbody = system.body
        sysbody.grid_columnconfigure(1, weight=1)
        self.sys_ytdlp = ctk.CTkLabel(
            sysbody,
            text="",
            font=(MONO, 9),
            text_color=MUTED,
            anchor="w",
            justify="left",
            wraplength=720,
        )
        self.sys_ytdlp.grid(row=0, column=0, columnspan=2, sticky="w")
        self.sys_ffmpeg = ctk.CTkLabel(
            sysbody,
            text="",
            font=(MONO, 9),
            text_color=MUTED,
            anchor="w",
            justify="left",
            wraplength=720,
        )
        self.sys_ffmpeg.grid(row=1, column=0, columnspan=2, sticky="w", pady=(4, 0))
        self.sys_config = ctk.CTkLabel(
            sysbody,
            text="",
            font=(MONO, 9),
            text_color=MUTED,
            anchor="w",
            justify="left",
            wraplength=720,
        )
        self.sys_config.grid(row=2, column=0, columnspan=2, sticky="w", pady=(4, 0))
        buttons = ctk.CTkFrame(sysbody, fg_color="transparent")
        buttons.grid(row=3, column=0, columnspan=2, sticky="w", pady=(10, 0))
        SoundButton(
            buttons,
            text="Recheck ffmpeg",
            width=116,
            height=30,
            corner_radius=8,
            fg_color=SURFACE_2,
            hover_color=SURFACE_3,
            border_width=1,
            border_color=BORDER,
            text_color=TEXT,
            font=(FONT, 9),
            command=self._recheck_ffmpeg,
        ).pack(side="left")
        SoundButton(
            buttons,
            text="Open config folder",
            width=132,
            height=30,
            corner_radius=8,
            fg_color="transparent",
            hover_color=SURFACE_2,
            text_color=FAINT,
            font=(FONT, 9),
            command=self._open_config,
        ).pack(side="left", padx=(8, 0))

        actions = ctk.CTkFrame(content, fg_color="transparent")
        actions.grid(row=2, column=0, columnspan=2, sticky="ew")
        actions.grid_columnconfigure(2, weight=1)
        SoundButton(
            actions,
            text="Save changes",
            width=140,
            height=38,
            corner_radius=10,
            fg_color=ACCENT,
            hover_color=ACCENT_HOVER,
            text_color="#FFFFFF",
            font=(FONT_SEMI, 11),
            command=self._save_settings,
        ).grid(row=0, column=0, sticky="w")
        SoundButton(
            actions,
            text="Reset defaults",
            width=116,
            height=38,
            corner_radius=10,
            fg_color="transparent",
            hover_color=SURFACE_2,
            border_width=1,
            border_color=BORDER,
            text_color=FAINT,
            font=(FONT, 9),
            command=self._reset_settings,
        ).grid(row=0, column=1, sticky="w", padx=(8, 0))
        self.settings_saved = ctk.CTkLabel(
            actions,
            text="",
            font=(FONT, 9),
            text_color=GREEN,
            anchor="w",
        )
        self.settings_saved.grid(row=0, column=2, sticky="w", padx=(14, 0))
        self._refresh_system_info()
        return page

    @staticmethod
    def _setting_label(parent, text: str, row: int) -> None:
        ctk.CTkLabel(
            parent,
            text=text,
            font=(FONT, 9),
            text_color=MUTED,
            width=86,
            anchor="w",
        ).grid(row=row, column=0, sticky="w", pady=(0 if row == 0 else 10, 0))

    def _build_queue_panel(self) -> ctk.CTkFrame:
        panel = ctk.CTkFrame(
            self.body,
            fg_color=SURFACE,
            corner_radius=16,
            border_width=1,
            border_color=BORDER,
        )
        panel.grid_columnconfigure(0, weight=1)
        panel.grid_rowconfigure(1, weight=1)

        header = ctk.CTkFrame(panel, fg_color="transparent")
        header.grid(row=0, column=0, sticky="ew", padx=16, pady=(14, 8))
        header.grid_columnconfigure(1, weight=1)
        ctk.CTkLabel(
            header, text="Queue", font=(FONT_SEMI, 14), text_color=TEXT, anchor="w"
        ).grid(row=0, column=0, sticky="w")
        self.queue_count = ctk.CTkLabel(
            header,
            text="0",
            font=(MONO, 9),
            text_color=FAINT,
            fg_color=SURFACE_2,
            corner_radius=8,
            padx=7,
            pady=2,
        )
        self.queue_count.grid(row=0, column=1, sticky="w", padx=(7, 0))
        self.queue_stop = SoundButton(
            header,
            text="Stop all",
            width=56,
            height=24,
            corner_radius=7,
            fg_color="transparent",
            hover_color=SURFACE_2,
            text_color=MUTED,
            font=(FONT, 8),
            command=self._cancel_all,
        )
        self.queue_stop.grid(row=0, column=2, sticky="e", padx=(4, 0))
        SoundButton(
            header,
            text="Clear",
            width=44,
            height=24,
            corner_radius=7,
            fg_color="transparent",
            hover_color=SURFACE_2,
            text_color=MUTED,
            font=(FONT, 8),
            command=self._clear_finished,
        ).grid(row=0, column=3, sticky="e", padx=(4, 0))

        self.queue_scroll = ctk.CTkScrollableFrame(
            panel,
            fg_color="transparent",
            corner_radius=0,
            scrollbar_button_color=SURFACE_3,
            scrollbar_button_hover_color=BORDER,
        )
        self.queue_scroll.grid(row=1, column=0, sticky="nsew", padx=(10, 6), pady=(0, 10))
        self.queue_scroll.grid_columnconfigure(0, weight=1)
        self.queue_empty = EmptyState(
            self.queue_scroll,
            "◎",
            "Queue is clear",
            "Paste a link and hit Download. Progress shows up here.",
        )
        return panel

    # ------------------------------------------------------------- pages

    def _show_page(self, name: str) -> None:
        if name not in self.pages:
            return
        for key, page in self.pages.items():
            if key == name:
                page.grid()
                page.tkraise()
            else:
                page.grid_remove()
        self.current_page = name
        title, subtitle = PAGE_INFO[name]
        self.header_title.configure(text=title)
        self.header_sub.configure(text=subtitle)
        for key, button in self.nav_buttons.items():
            active = key == name
            button.configure(
                fg_color=ACCENT_DIM if active else "transparent",
                text_color=TEXT if active else MUTED,
                font=(FONT_SEMI, 12) if active else (FONT, 12),
            )
        show_queue = name in {"download", "spotify"}
        if show_queue:
            self.queue_panel.grid(row=0, column=1, sticky="nsew", padx=(18, 0))
            self.body.grid_columnconfigure(1, minsize=380)
        else:
            self.queue_panel.grid_remove()
            self.body.grid_columnconfigure(1, minsize=0)
        if name == "history":
            self._refresh_history()
        if name == "settings":
            self._refresh_system_info()

    # --------------------------------------------------------- placeholder

    def _show_url_placeholder(self) -> None:
        if self.url_text.get("1.0", "end").strip():
            return
        self._url_placeholder = True
        self.url_text.insert("1.0", "Paste a video or playlist link here…")
        self.url_text.configure(text_color=FAINT)

    def _url_focus_in(self, _event=None) -> None:
        if self._url_placeholder:
            self._url_placeholder = False
            self.url_text.delete("1.0", "end")
            self.url_text.configure(text_color=TEXT)

    def _url_focus_out(self, _event=None) -> None:
        if not self.url_text.get("1.0", "end").strip():
            self._show_url_placeholder()

    def _url_value(self) -> str:
        if self._url_placeholder:
            return ""
        return self.url_text.get("1.0", "end").strip()

    def _clear_url(self) -> None:
        self._url_placeholder = False
        self.url_text.delete("1.0", "end")
        self._url_placeholder = False
        self._show_url_placeholder()

    def _paste_url(self) -> None:
        try:
            text = self.clipboard_get()
        except tk.TclError:
            return
        if not text.strip():
            return
        if self._url_placeholder:
            self._url_placeholder = False
            self.url_text.delete("1.0", "end")
            self.url_text.configure(text_color=TEXT)
        current = self.url_text.get("1.0", "end").strip()
        if current:
            self.url_text.insert("end", "\n")
        self.url_text.insert("end", text.strip())
        self.url_text.see("end")

    def _paste_spotify(self) -> None:
        try:
            text = self.clipboard_get().strip()
        except tk.TclError:
            return
        if text:
            self.spotify_entry.delete(0, "end")
            self.spotify_entry.insert(0, text.splitlines()[0].strip())

    # ------------------------------------------------------------ options

    def _on_mode_change(self, value: str, save: bool = True) -> None:
        audio = value == "MP3"
        if audio:
            self.video_seg.grid_remove()
            self.audio_seg.grid()
            self.bitrate_unit.grid()
            self.options_row.grid()
        else:
            self.audio_seg.grid_remove()
            self.bitrate_unit.grid_remove()
            self.video_seg.grid()
            self.options_row.grid_remove()
        if save:
            self._remember_quick_settings()

    def _choose_folder(self) -> None:
        chosen = filedialog.askdirectory(initialdir=self.out_var.get() or None)
        if chosen:
            self.out_var.set(chosen)
            self._remember_quick_settings()

    def _choose_settings_folder(self) -> None:
        chosen = filedialog.askdirectory(initialdir=self.set_out_var.get() or None)
        if chosen:
            self.set_out_var.set(chosen)

    def _open_output(self) -> None:
        self.open_path(self.out_var.get())

    def _remember_quick_settings(self) -> None:
        self.settings.update(
            {
                "output_dir": self.out_var.get().strip() or str(config.default_output_dir()),
                "mode": "video" if self.mode_var.get() == "Video" else "audio",
                "video_quality": self.video_quality_var.get(),
                "mp3_bitrate": self.audio_bitrate_var.get(),
                "playlist": bool(self.playlist_var.get()),
                "embed_cover": bool(self.cover_var.get()),
            }
        )
        try:
            config.save_settings(self.settings)
        except OSError:
            pass

    # ------------------------------------------------------------- downloads

    def _read_urls(self) -> list[str]:
        raw = self._url_value()
        urls: list[str] = []
        for line in raw.splitlines():
            value = line.strip().strip('"').strip("'")
            if not value:
                continue
            if "://" not in value and " " not in value:
                value = "https://" + value
            if value.startswith(("http://", "https://")):
                urls.append(value)
        return urls

    def _start_download(self) -> None:
        urls = self._read_urls()
        if not urls:
            messagebox.showwarning(APP_TITLE, "Paste at least one link first.")
            return

        spotify_links = [url for url in urls if spotify.is_spotify_link(url)]
        if spotify_links:
            if len(urls) == 1:
                self.spotify_entry.delete(0, "end")
                self.spotify_entry.insert(0, urls[0])
                self._clear_url()
                self._show_page("spotify")
                self._resolve_spotify()
                return
            messagebox.showinfo(
                APP_TITLE,
                "Spotify links are handled on the Spotify tab, one link at a time. "
                "Remove them from this box or switch tabs.",
            )
            return

        audio = self.mode_var.get() == "MP3"
        if audio and not self.ffmpeg:
            messagebox.showerror(
                APP_TITLE,
                "ffmpeg is required to create MP3s.\n\n"
                "Install it with:  winget install Gyan.FFmpeg\n"
                "Then reopen Nightwave.",
            )
            return

        out_dir = self._validated_output()
        if out_dir is None:
            return

        quality = self.video_quality_var.get()
        bitrate = self.audio_bitrate_var.get()
        playlist = bool(self.playlist_var.get())
        embed_cover = bool(self.cover_var.get())
        template = self.settings.get("filename_template", DEFAULT_TEMPLATE)

        added = 0
        for url in urls:
            task = Task(
                id=self._new_id(),
                url=url,
                kind="audio" if audio else "video",
                title=url,
                out_dir=out_dir,
                quality=quality,
                playlist=playlist,
                mp3_bitrate=bitrate,
                embed_cover=embed_cover,
                filename_template=template,
            )
            self._add_task(task)
            added += 1

        self._clear_url()
        self._remember_quick_settings()
        self._set_status(f"Added {added} download(s) to the queue", "success")
        self._append_log("info", f"Queued {added} download(s) → {out_dir}")
        self._relayout_queue()

    def _new_id(self) -> str:
        import uuid

        return uuid.uuid4().hex

    def _validated_output(self) -> Path | None:
        raw = self.out_var.get().strip()
        if not raw:
            raw = str(config.default_output_dir())
        path = Path(raw).expanduser()
        try:
            path.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            messagebox.showerror(APP_TITLE, f"Cannot use that folder:\n{exc}")
            return None
        if not path.is_dir():
            messagebox.showerror(APP_TITLE, "That path is not a folder.")
            return None
        self.out_var.set(str(path))
        return path

    def _add_task(self, task: Task) -> None:
        self.tasks[task.id] = task
        card = JobCard(self.queue_scroll, self, task)
        self.cards[task.id] = card
        if task.thumb_url:
            image = self.thumb_cache.get(task.thumb_url)
            if image:
                card.set_thumbnail(image)
            else:
                self._load_thumb(task.thumb_url)
        self.engine.submit(task)
        self._relayout_queue()

    def _relayout_queue(self) -> None:
        if not hasattr(self, "queue_empty"):
            return
        cards = list(self.cards.values())
        if cards:
            self.queue_empty.grid_remove()
        else:
            self.queue_empty.grid(row=0, column=0, sticky="ew", pady=(10, 0))
        for index, card in enumerate(cards):
            card.grid(row=index, column=0, sticky="ew", padx=(0, 4), pady=(0, 8))
        self.queue_count.configure(text=str(len(cards)))
        active = sum(
            1 for task in self.tasks.values() if task.status in {"downloading", "processing"}
        )
        self.queue_stop.configure(text_color=YELLOW if active else FAINT)

    def _cancel_task(self, task_id: str) -> None:
        task = self.tasks.get(task_id)
        card = self.cards.get(task_id)
        if not task or not card:
            return
        if task.status == "queued":
            task.cancel.set()
            self.tasks.pop(task_id, None)
            self.cards.pop(task_id, None)
            card.destroy()
            self._relayout_queue()
            self._set_status("Removed from queue", "info")
            return
        task.cancel.set()
        card.mark_cancelling()
        self._set_status("Cancelling…", "warning")

    def _cancel_all(self) -> None:
        for task_id in list(self.tasks):
            task = self.tasks[task_id]
            if task.status in {"done", "error", "cancelled"}:
                continue
            self._cancel_task(task_id)

    def _clear_finished(self) -> None:
        for task_id, task in list(self.tasks.items()):
            if task.status in {"done", "error", "cancelled"}:
                card = self.cards.pop(task_id, None)
                self.tasks.pop(task_id, None)
                if card:
                    card.destroy()
        self._relayout_queue()

    def _retry_task(self, task_id: str) -> None:
        old = self.tasks.get(task_id)
        old_card = self.cards.get(task_id)
        if not old:
            return
        new = old.retry_copy()
        if old_card:
            old_card.destroy()
        self.tasks.pop(task_id, None)
        self.cards.pop(task_id, None)
        self._add_task(new)
        self._set_status("Retrying…", "info")

    def _show_error(self, task_id: str) -> None:
        task = self.tasks.get(task_id)
        card = self.cards.get(task_id)
        if not task:
            return
        messagebox.showerror(
            f"{APP_TITLE} — download failed",
            f"{task.display_title}\n\n{card.error if card else 'Unknown error'}",
        )

    # Public hooks used by the queue cards.
    def cancel_task(self, task_id: str) -> None:
        self._cancel_task(task_id)

    def retry_task(self, task_id: str) -> None:
        self._retry_task(task_id)

    def show_error(self, task_id: str) -> None:
        self._show_error(task_id)

    # -------------------------------------------------------------- Spotify

    def _set_spotify_preview_empty(self) -> None:
        self.spotify_text.configure(state="normal")
        self.spotify_text.delete("1.0", "end")
        self.spotify_text.insert(
            "end",
            "Paste a Spotify link and press Resolve.\n\n"
            "Single tracks work without an account. Playlists and albums may need "
            "free API keys in Settings when Spotify hides them in your region.",
            "muted",
        )
        self.spotify_text.configure(state="disabled")

    def _resolve_spotify(self) -> None:
        url = self.spotify_entry.get().strip()
        if not url:
            messagebox.showwarning(APP_TITLE, "Paste a Spotify link first.")
            return
        if not spotify.is_spotify_link(url):
            messagebox.showwarning(APP_TITLE, "That does not look like a Spotify link.")
            return

        self.resolve_token += 1
        token = self.resolve_token
        self.spotify_resolution = None
        self._spotify_cover_url = None
        self.spotify_cover.configure(image=None, text="♫")
        self.spotify_name.configure(text="Resolving…")
        self.spotify_source.configure(text="Reading Spotify metadata")
        self.spotify_download_btn.configure(state="disabled", text="Download all as MP3")
        self.resolve_btn.configure(state="disabled", text="Resolving…")
        self._set_spotify_preview_empty()
        self._set_status("Reading Spotify link…", "info")

        client_id = self.settings.get("spotify_client_id", "")
        client_secret = self.settings.get("spotify_client_secret", "")

        def work() -> None:
            try:
                result = spotify.resolve(
                    url,
                    client_id=client_id,
                    client_secret=client_secret,
                    on_log=lambda message, level: self._emit(
                        {"type": "log", "level": level, "message": message}
                    ),
                )
                self._emit({"type": "spotify_result", "token": token, "resolution": result})
            except Exception as exc:  # noqa: BLE001 - report to the UI
                self._emit({"type": "spotify_error", "token": token, "message": str(exc)})

        threading.Thread(target=work, name="spotify-resolve", daemon=True).start()

    def _handle_spotify_result(self, event: dict) -> None:
        if event.get("token") != self.resolve_token:
            return
        resolution: spotify.Resolution = event["resolution"]
        self.spotify_resolution = resolution
        self.resolve_btn.configure(state="normal", text="Resolve")
        self.spotify_name.configure(text=resolution.name or "Spotify")
        source = resolution.source or "Spotify"
        count = len(resolution.tracks)
        self.spotify_source.configure(text=f"{source}  ·  {_count(count, 'track')}")
        self.spotify_download_btn.configure(
            state="normal",
            text=f"Download {_count(count, 'track')} as MP3",
        )
        self.spotify_text.configure(state="normal")
        self.spotify_text.delete("1.0", "end")
        for index, track in enumerate(resolution.tracks, start=1):
            self.spotify_text.insert("end", f"{index:>2}  ", "idx")
            self.spotify_text.insert("end", track.title, "title")
            if track.artist_line:
                self.spotify_text.insert("end", f"  —  {track.artist_line}", "artist")
            if track.duration:
                minutes, seconds = divmod(track.duration, 60)
                self.spotify_text.insert("end", f"    {minutes}:{seconds:02d}", "dur")
            self.spotify_text.insert("end", "\n")
        self.spotify_text.configure(state="disabled")
        if resolution.cover:
            self._spotify_cover_url = resolution.cover
            self._load_thumb(resolution.cover)
        self._set_status(f"Found {_count(count, 'track')}", "success")
        self._append_log(
            "info",
            f"Spotify resolved: {resolution.name} ({_count(count, 'track')}, {source})",
        )

    def _handle_spotify_error(self, event: dict) -> None:
        if event.get("token") != self.resolve_token:
            return
        self.resolve_btn.configure(state="normal", text="Resolve")
        self.spotify_name.configure(text="Could not resolve")
        self.spotify_source.configure(text="Check the link or Settings")
        self._set_spotify_preview_empty()
        self.spotify_download_btn.configure(state="disabled", text="Download all as MP3")
        message = event.get("message", "Unknown error")
        self._set_status("Spotify lookup failed", "error")
        self._append_log("error", f"Spotify lookup failed: {message}")
        messagebox.showerror(f"{APP_TITLE} — Spotify", message)

    def _download_spotify(self) -> None:
        if not self.spotify_resolution or not self.spotify_resolution.tracks:
            return
        if not self.ffmpeg:
            messagebox.showerror(
                APP_TITLE,
                "ffmpeg is required to create MP3s.\n\n"
                "Install it with:  winget install Gyan.FFmpeg\n"
                "Then reopen Nightwave.",
            )
            return
        out_dir = self._validated_output()
        if out_dir is None:
            return
        bitrate = self.audio_bitrate_var.get()
        embed_cover = bool(self.cover_var.get())
        template = self.settings.get("filename_template", DEFAULT_TEMPLATE)
        count = 0
        for track in self.spotify_resolution.tracks:
            task = Task(
                id=self._new_id(),
                url=self.spotify_entry.get().strip(),
                kind="spotify",
                title=track.title,
                out_dir=out_dir,
                quality="Best",
                mp3_bitrate=bitrate,
                embed_cover=embed_cover,
                filename_template=template,
                artists=track.artists,
                album=track.album,
                cover_url=track.cover,
                thumb_url=track.cover,
                search_query=track.search_query,
                duration=track.duration,
            )
            self._add_task(task)
            count += 1
        self._remember_quick_settings()
        self._set_status(f"Added {_count(count, 'Spotify track')} to the queue", "success")
        self._append_log("info", f"Queued {_count(count, 'Spotify track')} → {out_dir}")
        self._relayout_queue()

    # ------------------------------------------------------------- history

    def _refresh_history(self) -> None:
        if not hasattr(self, "history_scroll"):
            return
        for child in self.history_scroll.winfo_children():
            child.destroy()
        self.history_cards.clear()
        if not self.history:
            EmptyState(
                self.history_scroll,
                "◷",
                "Nothing saved yet",
                "Downloads you finish will be listed here, with a shortcut to open them.",
            ).grid(row=0, column=0, sticky="ew", pady=(20, 0))
        else:
            for index, entry in enumerate(self.history):
                card = HistoryCard(self.history_scroll, self, entry)
                card.grid(row=index, column=0, sticky="ew", padx=(0, 4), pady=(0, 8))
                self.history_cards.append(card)
        self.history_count.configure(text=f"{len(self.history)} download(s)")

    def _add_history(self, task: Task, patch: dict) -> None:
        if task.id in self._history_ids:
            return
        self._history_ids.add(task.id)
        is_playlist = bool(patch.get("is_playlist"))
        if is_playlist:
            kind = "playlist"
        elif task.kind == "spotify":
            kind = "spotify"
        elif task.kind == "audio":
            kind = "audio"
        else:
            kind = "video"
        entry = {
            "title": patch.get("title") or task.display_title,
            "path": patch.get("path") or str(task.out_dir),
            "kind": kind,
            "ts": time.time(),
            "size": patch.get("size", 0),
            "count": patch.get("count", 1),
        }
        self.history.insert(0, entry)
        self.history = self.history[:200]
        try:
            config.save_history(self.history)
        except OSError:
            pass
        if self.current_page == "history":
            self._refresh_history()

    def remove_history(self, entry: dict) -> None:
        self.history = [item for item in self.history if item is not entry]
        try:
            config.save_history(self.history)
        except OSError:
            pass
        self._refresh_history()

    def _clear_history(self) -> None:
        if not self.history:
            return
        if not messagebox.askyesno(APP_TITLE, "Clear the download history?\n\nFiles stay on disk."):
            return
        self.history = []
        try:
            config.save_history(self.history)
        except OSError:
            pass
        self._refresh_history()

    # -------------------------------------------------------------- settings

    def _refresh_system_info(self) -> None:
        if not hasattr(self, "sys_ytdlp"):
            return
        import yt_dlp

        self.sys_ytdlp.configure(text=f"yt-dlp       {yt_dlp.version.__version__}")
        self.sys_ffmpeg.configure(
            text=f"ffmpeg       {self.ffmpeg or 'NOT FOUND — install with: winget install Gyan.FFmpeg'}"
        )
        self.sys_config.configure(text=f"settings     {config.config_dir()}")
        self.settings_saved.configure(text="")

    def _save_settings(self) -> None:
        raw = self.set_out_var.get().strip()
        if not raw:
            raw = str(config.default_output_dir())
        path = Path(raw).expanduser()
        try:
            path.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            messagebox.showerror(APP_TITLE, f"Cannot use that folder:\n{exc}")
            return
        self.settings.update(
            {
                "output_dir": str(path),
                "mode": "video" if self.mode_var.get() == "Video" else "audio",
                "video_quality": self.set_quality_var.get(),
                "mp3_bitrate": self.set_bitrate_var.get(),
                "playlist": bool(self.set_playlist_var.get()),
                "embed_cover": bool(self.set_cover_var.get()),
                "ui_sounds": bool(self.set_sounds_var.get()),
                "filename_template": self.set_template_var.get().strip() or DEFAULT_TEMPLATE,
                "spotify_client_id": self.set_client_id_var.get().strip(),
                "spotify_client_secret": self.set_client_secret_var.get().strip(),
            }
        )
        try:
            config.save_settings(self.settings)
        except OSError as exc:
            messagebox.showerror(APP_TITLE, f"Could not save settings:\n{exc}")
            return
        self.out_var.set(str(path))
        self.video_quality_var.set(self.settings["video_quality"])
        self.audio_bitrate_var.set(self.settings["mp3_bitrate"])
        self.playlist_var.set(self.settings["playlist"])
        self.cover_var.set(self.settings["embed_cover"])
        sounds.set_enabled(self.settings["ui_sounds"])
        self.settings_saved.configure(text="✓ Saved", text_color=GREEN)
        self._set_status("Settings saved", "success")
        self._append_log("info", "Settings saved")

    def _toggle_sounds(self) -> None:
        enabled = bool(self.set_sounds_var.get())
        sounds.set_enabled(enabled)
        if enabled:
            sounds.play_click()

    def _reset_settings(self) -> None:
        if not messagebox.askyesno(APP_TITLE, "Reset all settings to their defaults?"):
            return
        base = config.defaults()
        self.set_out_var.set(base["output_dir"])
        self.set_quality_var.set(base["video_quality"])
        self.set_bitrate_var.set(base["mp3_bitrate"])
        self.set_template_var.set(base["filename_template"])
        self.set_playlist_var.set(base["playlist"])
        self.set_cover_var.set(base["embed_cover"])
        self.set_sounds_var.set(base["ui_sounds"])
        self.set_client_id_var.set("")
        self.set_client_secret_var.set("")
        self._save_settings()

    def _recheck_ffmpeg(self) -> None:
        self.ffmpeg = find_ffmpeg()
        self.engine.ffmpeg = self.ffmpeg
        self._update_engine_pills()
        self._refresh_system_info()
        if self.ffmpeg:
            self._set_status("ffmpeg found", "success")
            self._append_log("success", f"ffmpeg: {self.ffmpeg}")
        else:
            self._set_status("ffmpeg not found", "error")
            messagebox.showwarning(
                APP_TITLE,
                "ffmpeg was not found.\n\nInstall it with:  winget install Gyan.FFmpeg\n"
                "or put ffmpeg.exe next to Nightwave.",
            )

    def _open_config(self) -> None:
        folder = config.config_dir()
        try:
            folder.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            messagebox.showerror(APP_TITLE, f"Could not create the config folder:\n{exc}")
            return
        self.open_path(str(folder))

    def _update_engine_pills(self) -> None:
        import yt_dlp

        version = yt_dlp.version.__version__
        self.ytdlp_pill.configure(text=f"yt-dlp {version}")
        self.side_ytdlp.configure(text=f"yt-dlp {version}")
        if self.ffmpeg:
            self.ffmpeg_pill.configure(text="● ffmpeg ready", text_color=GREEN)
            self.side_ffmpeg.configure(text="● ffmpeg ready", text_color=GREEN)
        else:
            self.ffmpeg_pill.configure(text="● ffmpeg missing", text_color=RED)
            self.side_ffmpeg.configure(text="● ffmpeg missing", text_color=RED)

    # ---------------------------------------------------------------- events

    def _emit(self, event: dict) -> None:
        self.events.put(event)

    def _poll_events(self) -> None:
        if self._closing:
            return
        try:
            for _ in range(150):
                event = self.events.get_nowait()
                try:
                    self._handle_event(event)
                except Exception:  # noqa: BLE001 - never let one event kill the UI
                    self._append_log("debug", traceback.format_exc())
        except queue.Empty:
            pass
        self.after(80, self._poll_events)

    def _handle_event(self, event: dict) -> None:
        kind = event.get("type")
        if kind == "log":
            self._append_log(event.get("level", "info"), event.get("message", ""))
        elif kind == "job":
            self._handle_job(event)
        elif kind == "spotify_result":
            self._handle_spotify_result(event)
        elif kind == "spotify_error":
            self._handle_spotify_error(event)
        elif kind == "thumb":
            self._handle_thumb(event)

    def _handle_job(self, event: dict) -> None:
        task_id = event.get("id")
        patch = event.get("patch") or {}
        task = self.tasks.get(task_id)
        card = self.cards.get(task_id)
        if not task or not card:
            return
        if "title" in patch and patch["title"]:
            task.title = patch["title"]
        if "thumb_url" in patch and patch["thumb_url"]:
            task.thumb_url = patch["thumb_url"]
            self._load_thumb(task.thumb_url)
        old_status = task.status
        if "status" in patch:
            task.status = patch["status"]
        card.apply(patch)
        if "thumb_url" in patch and patch["thumb_url"]:
            image = self.thumb_cache.get(patch["thumb_url"])
            if image:
                card.set_thumbnail(image)
        if task.status == "done":
            self._add_history(task, patch)
            self._set_status(f"Saved: {task.display_title}", "success")
        elif task.status == "error":
            self._set_status(f"Failed: {task.display_title}", "error")
        elif task.status == "cancelled":
            self._set_status(f"Cancelled: {task.display_title}", "warning")
        if task.status != old_status:
            self._relayout_queue()

    def _load_thumb(self, url: str) -> None:
        if not url or url in self.thumb_cache or url in self.thumb_loading:
            if url in self.thumb_cache:
                self._apply_thumb(url)
            return
        self.thumb_loading.add(url)

        def work() -> None:
            try:
                request = urllib.request.Request(
                    url,
                    headers={
                        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
                    },
                )
                with urllib.request.urlopen(request, timeout=20) as response:
                    data = response.read(5_000_000)
                self._emit({"type": "thumb", "url": url, "data": data})
            except Exception:  # noqa: BLE001 - thumbnails are optional
                self._emit({"type": "thumb", "url": url, "data": None})

        threading.Thread(target=work, name="thumb", daemon=True).start()

    def _handle_thumb(self, event: dict) -> None:
        url = event.get("url", "")
        data = event.get("data")
        self.thumb_loading.discard(url)
        image: ctk.CTkImage | None = None
        if data:
            try:
                pil = Image.open(io.BytesIO(data)).convert("RGB")
                pil = ImageOps.fit(pil, (56, 56), method=Image.Resampling.LANCZOS)
                mask = Image.new("L", (56, 56), 0)
                ImageDraw.Draw(mask).rounded_rectangle((0, 0, 55, 55), radius=10, fill=255)
                pil.putalpha(mask)
                image = ctk.CTkImage(light_image=pil, dark_image=pil, size=(56, 56))
            except Exception:  # noqa: BLE001
                image = None
        self.thumb_cache[url] = image
        self._apply_thumb(url)

    def _apply_thumb(self, url: str) -> None:
        image = self.thumb_cache.get(url)
        if not image:
            return
        for card in self.cards.values():
            if card.task.thumb_url == url:
                card.set_thumbnail(image)
        if self._spotify_cover_url == url:
            self.spotify_cover.configure(image=image, text="")

    # ----------------------------------------------------------------- log

    def _set_status(self, message: str, level: str = "info") -> None:
        colors = {
            "info": MUTED,
            "success": GREEN,
            "warning": YELLOW,
            "error": RED,
            "debug": FAINT,
        }
        self.status_text.configure(text=message)
        self.status_dot.configure(text_color=colors.get(level, MUTED))

    def _append_log(self, level: str, message: str) -> None:
        if not message:
            return
        stamp = time.strftime("%H:%M:%S")
        self._log_lines.append((stamp, level, message))
        self._log_lines = self._log_lines[-600:]
        if level != "debug":
            self._set_status(message.splitlines()[0][:180], level)
        if self._log_text is not None:
            try:
                self._insert_log_line(self._log_text, stamp, level, message)
            except tk.TclError:
                self._log_text = None

    def _insert_log_line(self, widget: tk.Text, stamp: str, level: str, message: str) -> None:
        widget.configure(state="normal")
        widget.insert("end", f"{stamp}  ", "time")
        widget.insert(
            "end",
            message.rstrip() + "\n",
            level if level in {"error", "warning", "success", "debug"} else "info",
        )
        widget.see("end")
        widget.configure(state="disabled")

    def _open_log(self) -> None:
        if self._log_window is not None and self._log_window.winfo_exists():
            self._log_window.lift()
            return
        window = ctk.CTkToplevel(self)
        window.title(f"{APP_TITLE} — Activity log")
        window.geometry(self._center_geometry(760, 520))
        window.configure(fg_color=BG)
        window.transient(self)
        self._use_dark_titlebar(window)
        window.grid_columnconfigure(0, weight=1)
        window.grid_rowconfigure(1, weight=1)
        window.protocol("WM_DELETE_WINDOW", self._close_log)

        header = ctk.CTkFrame(window, fg_color=BG)
        header.grid(row=0, column=0, sticky="ew", padx=18, pady=(16, 8))
        header.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(
            header, text="Activity log", font=(FONT_SEMI, 15), text_color=TEXT, anchor="w"
        ).grid(row=0, column=0, sticky="w")
        SoundButton(
            header,
            text="Copy",
            width=64,
            height=28,
            corner_radius=8,
            fg_color=SURFACE_2,
            hover_color=SURFACE_3,
            text_color=TEXT,
            font=(FONT, 9),
            command=self._copy_log,
        ).grid(row=0, column=1, sticky="e", padx=(6, 0))
        SoundButton(
            header,
            text="Close",
            width=64,
            height=28,
            corner_radius=8,
            fg_color="transparent",
            hover_color=SURFACE_2,
            text_color=FAINT,
            font=(FONT, 9),
            command=self._close_log,
        ).grid(row=0, column=2, sticky="e", padx=(6, 0))

        frame = ctk.CTkFrame(
            window, fg_color=SURFACE, corner_radius=12, border_width=1, border_color=BORDER
        )
        frame.grid(row=1, column=0, sticky="nsew", padx=18, pady=(0, 18))
        frame.grid_columnconfigure(0, weight=1)
        frame.grid_rowconfigure(0, weight=1)
        text = tk.Text(
            frame,
            bg=SURFACE,
            fg=TEXT,
            insertbackground=TEXT,
            selectbackground=ACCENT_DIM,
            relief="flat",
            borderwidth=0,
            highlightthickness=0,
            wrap="word",
            font=(MONO, 9),
            padx=10,
            pady=10,
            state="disabled",
        )
        text.grid(row=0, column=0, sticky="nsew")
        scroll = ctk.CTkScrollbar(
            frame,
            command=text.yview,
            width=12,
            button_color=SURFACE_3,
            button_hover_color=BORDER,
        )
        scroll.grid(row=0, column=1, sticky="ns")
        text.configure(yscrollcommand=scroll.set)
        text.tag_configure("time", foreground=FAINT, font=(MONO, 8))
        text.tag_configure("info", foreground=MUTED)
        text.tag_configure("debug", foreground=FAINT)
        text.tag_configure("success", foreground=GREEN)
        text.tag_configure("warning", foreground=YELLOW)
        text.tag_configure("error", foreground=RED)
        self._log_window = window
        self._log_text = text
        for stamp, level, message in self._log_lines:
            self._insert_log_line(text, stamp, level, message)

    def _close_log(self) -> None:
        if self._log_window is not None:
            try:
                self._log_window.destroy()
            except tk.TclError:
                pass
        self._log_window = None
        self._log_text = None

    def _copy_log(self) -> None:
        try:
            self.clipboard_clear()
            self.clipboard_append(
                "\n".join(f"{stamp}  {message}" for stamp, _level, message in self._log_lines)
            )
        except tk.TclError:
            pass

    # ----------------------------------------------------------------- misc

    def open_path(self, path: str) -> None:
        if not path:
            messagebox.showwarning(APP_TITLE, "No file path is available for this item.")
            return
        target = Path(path)
        if not target.exists():
            messagebox.showwarning(APP_TITLE, f"This item no longer exists:\n{target}")
            return
        try:
            if sys.platform == "win32":
                os.startfile(str(target))  # type: ignore[attr-defined]
            elif sys.platform == "darwin":
                subprocess.Popen(["open", str(target)])
            else:
                subprocess.Popen(["xdg-open", str(target)])
        except OSError as exc:
            messagebox.showerror(APP_TITLE, f"Could not open:\n{exc}")

    def _settings_payload(self) -> dict:
        data = dict(self.settings)
        raw = self.out_var.get().strip()
        if raw:
            data["output_dir"] = raw
        data.update(
            {
                "mode": "video" if self.mode_var.get() == "Video" else "audio",
                "video_quality": self.video_quality_var.get(),
                "mp3_bitrate": self.audio_bitrate_var.get(),
                "playlist": bool(self.playlist_var.get()),
                "embed_cover": bool(self.cover_var.get()),
                "ui_sounds": bool(self.set_sounds_var.get()),
                "filename_template": self.set_template_var.get().strip() or DEFAULT_TEMPLATE,
                "spotify_client_id": self.set_client_id_var.get().strip(),
                "spotify_client_secret": self.set_client_secret_var.get().strip(),
            }
        )
        return data

    def _on_close(self) -> None:
        active = [task for task in self.tasks.values() if task.status in {"queued", "downloading", "processing"}]
        if active:
            if not messagebox.askyesno(
                APP_TITLE, "Downloads are still running. Quit and cancel them?"
            ):
                return
            for task in active:
                task.cancel.set()
        self._closing = True
        try:
            config.save_settings(self._settings_payload())
        except OSError:
            pass
        try:
            config.save_history(self.history)
        except OSError:
            pass
        self.engine.stop()
        self.destroy()


def main() -> None:
    if "--selftest" in sys.argv:
        import yt_dlp

        ffmpeg = find_ffmpeg()
        print(f"{APP_TITLE} {VERSION}")
        print(f"yt-dlp  {yt_dlp.version.__version__}")
        print(f"ffmpeg  {ffmpeg or 'NOT FOUND'}")
        print(f"config  {config.config_dir()}")
        raise SystemExit(0 if ffmpeg else 1)

    try:
        app = NightwaveApp()
        app.mainloop()
    except Exception:  # noqa: BLE001 - last-resort dialog for a windowed app
        details = traceback.format_exc()
        try:
            root = tk.Tk()
            root.withdraw()
            messagebox.showerror(APP_TITLE, details)
            root.destroy()
        except Exception:
            print(details, file=sys.stderr)


if __name__ == "__main__":
    main()
