# Nightwave

A simple, graphite-themed desktop downloader for **video**, **MP3** and
**Spotify** links, built on [yt-dlp](https://github.com/yt-dlp/yt-dlp) and
[ffmpeg](https://ffmpeg.org/).

![Nightwave](screenshot.png)

## What it does

- **Video** — best quality or 4K / 1080p / 720p / 480p, merged to MP4.
- **MP3** — 320 / 256 / 192 / 128 kbps, with optional cover art and metadata.
- **Playlists** — one switch; every item lands in the chosen folder.
- **Spotify** — track, album, playlist and artist links become tagged MP3s.
  Spotify's own streams are DRM-protected, so the matching audio is downloaded
  from YouTube and tagged with the Spotify title, artist, album and cover art.
- **Queue** — live progress, speed, ETA, cancel, retry, "clear finished".
- **Save anywhere** — browse to any folder; Nightwave remembers it.
- **History** — every finished download with a one-click shortcut to open it.
- **Settings** — filename template, default quality/bitrate, optional Spotify
  API credentials, click-sound toggle, and a local activity log.
- **Graphite UI** — near-black surfaces, gray buttons that reveal a light
  outline on hover, and a soft tactile click sound on every button.
- **Local and private** — no account, no telemetry, settings stay on your PC.

## Install (Windows, recommended)

Download the latest installer from
[**Releases**](https://github.com/blordok12-hash/nightwave-downloader/releases/latest):

```
Nightwave-Setup-1.0.0.exe
```

The installer includes **everything** Nightwave needs:

- the Nightwave application,
- ffmpeg and ffprobe,
- the Deno JavaScript runtime used by yt-dlp,
- README and third-party notices.

No Python, ffmpeg, or other downloads are required. It installs per-user
without administrator rights, creates Start Menu and optional desktop
shortcuts, and includes an uninstaller.

The build is unsigned, so Windows SmartScreen may show a warning. Choose
**More info → Run anyway** if you trust the source.

A SHA-256 checksum is published next to the installer in the same release.

## Requirements

- Windows 10 1809 or later, 64-bit.
- An internet connection for downloading media.
- Only when running from source: Python 3.10+ and ffmpeg on `PATH` or next to
  the app (`winget install Gyan.FFmpeg`).

## Quick start (from source)

1. Run **`setup.bat`** once. It installs the Python packages and tries to
   install ffmpeg with winget.
2. Run **`run.bat`**.
3. Paste one or more links, pick Video or MP3, choose a folder, and press
   **Download**.

You can also start it from a terminal:

```bat
python -m pip install -r requirements.txt
python app.py
```

Check the environment without opening the window:

```bat
python app.py --selftest
```

## Spotify notes

Spotify is used for **metadata only**. Audio comes from YouTube.

- Single tracks resolve through Spotify's public oEmbed endpoint and work
  without an account. Missing artist, album, duration and higher-resolution
  cover art are filled in through Apple's public iTunes Search API.
- Albums, playlists and artists are read from Spotify's embed page where
  available. In regions where Spotify hides those pages, add a free
  **Client ID / Client Secret** in **Settings → Spotify API**
  ([developer.spotify.com/dashboard](https://developer.spotify.com/dashboard)).
  The credentials are stored locally in `settings.json`.
- Spotify links can be pasted into the main Download box; Nightwave opens the
  Spotify tab automatically.
- Matching is done with YouTube search. If a track cannot be found, the queue
  item fails individually and the rest of the playlist continues.

## Settings and files

Settings and history are stored in:

```
%APPDATA%\Nightwave\
  settings.json
  history.json
```

To make the app portable, put a file named `portable.txt` next to `app.py`
(or next to `Nightwave.exe`). Settings then live in `settings\` beside the app.

The filename template is a standard yt-dlp template. The default is:

```
%(title).150B [%(id)s].%(ext)s
```

## Build an .exe

```bat
build.bat
```

The result is `dist\Nightwave\Nightwave.exe`. A ready-to-run build is already
included in `dist\`. For a portable copy, put `ffmpeg.exe`, `ffprobe.exe`, and
`deno.exe` next to `Nightwave.exe`.

## Build the installer

```bat
installer\build_installer.bat
```

This rebuilds the app, downloads Deno if needed, copies ffmpeg/ffprobe and the
license files, generates the installer artwork, and compiles
`installer_output\Nightwave-Setup-1.0.0.exe` with Inno Setup 7.

If Inno Setup is missing, install it first:

```bat
winget install --id JRSoftware.InnoSetup.7 -e -s winget
```

## Project layout

```
app.py          Tk/CustomTkinter UI, queue cards, pages, event loop
engine.py       yt-dlp wrapper, ffmpeg discovery, MP3 conversion and tagging
spotify.py      Spotify metadata via API / embed page / oEmbed
widgets.py      reusable cards, logo, empty states
config.py       settings + history persistence
theme.py        palette and fonts
assets\         app icon
installer\      Inno Setup script, artwork, and installer build script
installer_output\  compiled Nightwave-Setup-1.0.0.exe
dist\           PyInstaller build and bundled runtimes
run.bat         install-on-demand launcher
setup.bat       one-time setup
build.bat       PyInstaller build
```

## Troubleshooting

**ffmpeg missing** — the installer already includes it. When running from
source, install it with `winget install Gyan.FFmpeg`, then use
**Settings → Recheck ffmpeg**. You can also put `ffmpeg.exe` next to the app.

**A site stopped working** — update yt-dlp:

```bat
python -m pip install --upgrade yt-dlp
```

**yt-dlp warns about a JavaScript runtime** — the installer already includes
Deno. When running from source, downloads still work but YouTube may hide some
formats. Install Deno (`winget install DenoLand.Deno`) and restart Nightwave to
unlock all qualities.

**Spotify playlist won't resolve** — add Spotify API credentials in Settings,
or paste individual track links.

**Video has no sound / merge fails** — ffmpeg is missing or blocked by security
software. Check the Activity log.

**SmartScreen or antivirus warns about the installer** — the installer is not
code-signed, so Windows may show "Unknown publisher". Choose **More info → Run
anyway** if you trust the source. PyInstaller executables are also sometimes
flagged heuristically. The source is plain Python and can be run directly with
`python app.py`.

## Legal

Download only content you have the right to save. Respect the terms of service
of the sites you use and the rights of copyright holders.
