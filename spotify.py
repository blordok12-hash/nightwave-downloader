"""Spotify metadata resolution for Nightwave.

Spotify's audio streams are DRM protected, so this module only resolves the
*metadata* behind a Spotify link.  The download engine then finds the matching
audio on YouTube, converts it to MP3 and writes the Spotify title/artist/album
and cover art into the file.

Resolution order:

1. the official Web API, when a free Client ID/Secret is configured;
2. Spotify's public embed page (no account needed where available);
3. Spotify's oEmbed endpoint (single tracks, works in more regions).

No third-party packages are required.
"""

from __future__ import annotations

import base64
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field, replace
from typing import Callable

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

LINK_RE = re.compile(
    r"(?:https?://)?(?:open\.spotify\.com/(?:intl-[a-z-]+/)?|spotify:)"
    r"(track|album|playlist|artist)[/:]([A-Za-z0-9]{10,})",
    re.IGNORECASE,
)

LogFn = Callable[[str, str], None]

_token_cache: dict[str, tuple[str, float]] = {}


class SpotifyError(Exception):
    """Raised when a Spotify link cannot be resolved."""


@dataclass(frozen=True)
class Track:
    title: str
    artists: tuple[str, ...] = ()
    album: str = ""
    cover: str | None = None
    duration: int = 0

    @property
    def artist_line(self) -> str:
        return ", ".join(a for a in self.artists if a)

    @property
    def search_query(self) -> str:
        if self.artist_line:
            return f"{self.artist_line} - {self.title}"
        return self.title

    @property
    def display_title(self) -> str:
        if self.artist_line:
            return f"{self.artist_line} - {self.title}"
        return self.title


@dataclass(frozen=True)
class Resolution:
    kind: str
    name: str
    tracks: list[Track] = field(default_factory=list)
    source: str = ""
    cover: str | None = None


def parse_link(url: str) -> tuple[str, str] | None:
    match = LINK_RE.search(url or "")
    if not match:
        return None
    return match.group(1).lower(), match.group(2)


def is_spotify_link(url: str) -> bool:
    return parse_link(url) is not None


# --------------------------------------------------------------- transport


def _request(url: str, headers: dict | None = None, data: bytes | None = None) -> bytes:
    last_error: Exception | None = None
    for attempt in range(1, 4):
        request = urllib.request.Request(
            url,
            data=data,
            headers={
                "User-Agent": USER_AGENT,
                "Accept-Language": "en-US,en;q=0.9",
                **(headers or {}),
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=25) as response:
                return response.read()
        except urllib.error.HTTPError as exc:
            if exc.code == 429 and attempt < 3:
                try:
                    wait = min(float(exc.headers.get("Retry-After", "1")), 5)
                except (TypeError, ValueError):
                    wait = 1
                time.sleep(wait)
                last_error = exc
                continue
            if 500 <= exc.code < 600 and attempt < 3:
                time.sleep(0.7 * attempt)
                last_error = exc
                continue
            detail = ""
            try:
                detail = exc.read(300).decode("utf-8", "replace").strip()
            except OSError:
                pass
            suffix = f" — {detail[:160]}" if detail else ""
            raise SpotifyError(f"Spotify answered {exc.code}{suffix}") from exc
        except urllib.error.URLError as exc:
            last_error = exc
            if attempt < 3:
                time.sleep(0.6 * attempt)
                continue
            raise SpotifyError(f"cannot reach Spotify: {exc.reason}") from exc
        except (TimeoutError, ConnectionError, OSError) as exc:
            last_error = exc
            if attempt < 3:
                time.sleep(0.6 * attempt)
                continue
            raise SpotifyError(f"cannot reach Spotify: {exc}") from exc
    raise SpotifyError(f"cannot reach Spotify: {last_error}")


def _json(url: str, headers: dict | None = None, data: bytes | None = None) -> dict:
    raw = _request(url, headers, data)
    try:
        payload = json.loads(raw.decode("utf-8", "replace"))
    except ValueError as exc:
        raise SpotifyError(f"unexpected response from {url}") from exc
    if not isinstance(payload, dict):
        raise SpotifyError(f"unexpected response from {url}")
    return payload


# ------------------------------------------------------------------- API


def _api_token(client_id: str, client_secret: str) -> str:
    cached = _token_cache.get(client_id)
    if cached and cached[1] > time.time() + 30:
        return cached[0]

    basic = base64.b64encode(f"{client_id}:{client_secret}".encode()).decode("ascii")
    payload = _json(
        "https://accounts.spotify.com/api/token",
        headers={
            "Authorization": f"Basic {basic}",
            "Content-Type": "application/x-www-form-urlencoded",
        },
        data=urllib.parse.urlencode({"grant_type": "client_credentials"}).encode(),
    )
    token = payload.get("access_token")
    if not token:
        raise SpotifyError("Spotify did not return an access token")
    expires = time.time() + int(payload.get("expires_in", 3600))
    _token_cache[client_id] = (token, expires)
    return token


def _api_get(path: str, token: str) -> dict:
    url = path if path.startswith("https://") else "https://api.spotify.com/v1/" + path
    return _json(url, headers={"Authorization": f"Bearer {token}"})


def _first_image(obj: dict | None) -> str | None:
    if not isinstance(obj, dict):
        return None
    for image in obj.get("images") or []:
        if isinstance(image, dict) and image.get("url"):
            return image["url"]
    for image in (obj.get("coverArt") or {}).get("sources") or []:
        if isinstance(image, dict) and image.get("url"):
            return image["url"]
    return None


def _track_from_api(item: dict, *, album: str = "", cover: str | None = None) -> Track:
    item_album = item.get("album") if isinstance(item.get("album"), dict) else {}
    artists = tuple(
        artist.get("name", "")
        for artist in item.get("artists") or []
        if isinstance(artist, dict) and artist.get("name")
    )
    return Track(
        title=item.get("name") or "Unknown track",
        artists=artists,
        album=item_album.get("name") or album,
        cover=_first_image(item_album) or cover,
        duration=round((item.get("duration_ms") or 0) / 1000),
    )


def _from_api(kind: str, sid: str, client_id: str, client_secret: str) -> Resolution:
    token = _api_token(client_id, client_secret)

    if kind == "track":
        item = _api_get(f"tracks/{sid}", token)
        track = _track_from_api(item)
        return Resolution(kind, track.title, [track], "Spotify API", track.cover)

    if kind == "album":
        album = _api_get(f"albums/{sid}", token)
        cover = _first_image(album)
        tracks: list[Track] = []
        page = album
        while page:
            for item in (page.get("tracks") or {}).get("items") or []:
                if item and item.get("name"):
                    tracks.append(_track_from_api(item, album=album.get("name", ""), cover=cover))
            next_url = (page.get("tracks") or {}).get("next")
            page = _api_get(next_url, token) if next_url else None
        return Resolution(kind, album.get("name") or "Album", tracks, "Spotify API", cover)

    if kind == "playlist":
        playlist = _api_get(f"playlists/{sid}", token)
        cover = _first_image(playlist)
        tracks: list[Track] = []
        # Spotify renamed the playlist tracks endpoint to "items"; support both.
        url: str | None = None
        for endpoint in (f"playlists/{sid}/tracks?limit=100", f"playlists/{sid}/items?limit=100"):
            try:
                page = _api_get(endpoint, token)
                url = endpoint
                break
            except SpotifyError as exc:
                if "answered 404" not in str(exc) and "answered 400" not in str(exc):
                    raise
        while url:
            for entry in page.get("items") or []:
                item = entry.get("track") or entry.get("item")
                if not isinstance(item, dict) or not item.get("name"):
                    continue
                if item.get("type") == "episode":
                    continue
                tracks.append(_track_from_api(item, cover=cover))
            next_url = page.get("next")
            page = _api_get(next_url, token) if next_url else None
            url = next_url
        return Resolution(
            kind, playlist.get("name") or "Playlist", tracks, "Spotify API", cover
        )

    artist = _api_get(f"artists/{sid}", token)
    cover = _first_image(artist)
    top = _api_get(f"artists/{sid}/top-tracks?market=US", token)
    tracks = [
        _track_from_api(item, cover=cover)
        for item in top.get("tracks") or []
        if isinstance(item, dict) and item.get("name")
    ]
    return Resolution(kind, artist.get("name") or "Artist", tracks, "Spotify API", cover)


# ---------------------------------------------------------------- embed page


def _embed_entity(kind: str, sid: str) -> dict:
    html = _request(f"https://open.spotify.com/embed/{kind}/{sid}").decode("utf-8", "replace")
    match = re.search(
        r'<script id="__NEXT_DATA__" type="application/json">(.*?)</script>', html, re.S
    )
    if not match:
        raise SpotifyError("could not read the Spotify page")
    try:
        payload = json.loads(match.group(1))
    except ValueError as exc:
        raise SpotifyError("could not parse the Spotify page") from exc

    page = (payload.get("props") or {}).get("pageProps") or {}
    status = page.get("status")
    if status and status != 200:
        title = page.get("title") or "not available in this region"
        raise SpotifyError(f"Spotify page returned {status} ({title})")

    entity = ((page.get("state") or {}).get("data") or {}).get("entity")
    if not isinstance(entity, dict) or not entity:
        raise SpotifyError("Spotify page had no track data")
    return entity


def _artists_from_subtitle(subtitle: str) -> tuple[str, ...]:
    if not subtitle:
        return ()
    return tuple(part.strip() for part in subtitle.split(",") if part.strip())


def _from_embed(kind: str, sid: str) -> Resolution:
    entity = _embed_entity(kind, sid)
    cover = _first_image(entity)
    name = entity.get("name") or entity.get("title") or "Spotify"

    if kind == "track":
        artists = tuple(
            artist.get("name", "")
            for artist in entity.get("artists") or []
            if isinstance(artist, dict) and artist.get("name")
        )
        album_obj = entity.get("album")
        album = album_obj.get("name", "") if isinstance(album_obj, dict) else ""
        track = Track(
            title=entity.get("name") or "Unknown track",
            artists=artists,
            album=album,
            cover=cover,
            duration=round((entity.get("duration") or 0) / 1000),
        )
        return Resolution(kind, track.title, [track], "Spotify page", cover)

    tracks: list[Track] = []
    for entry in entity.get("trackList") or []:
        if not isinstance(entry, dict):
            continue
        title = entry.get("title") or entry.get("name")
        if not title:
            continue
        subtitle = entry.get("subtitle") or ""
        artists = _artists_from_subtitle(subtitle)
        if not artists and kind == "artist":
            artists = (name,)
        tracks.append(
            Track(
                title=title,
                artists=artists,
                album=name if kind == "album" else "",
                cover=cover,
                duration=round((entry.get("duration") or 0) / 1000),
            )
        )
    if not tracks:
        raise SpotifyError("the Spotify page listed no tracks")
    return Resolution(kind, name, tracks, "Spotify page", cover)


# ------------------------------------------------------------------ oEmbed


def _norm(text: str) -> str:
    return re.sub(r"[^\w]+", " ", (text or "").casefold()).strip()


def _itunes_enrich(track: Track) -> Track:
    """Fill missing artist/album/duration using Apple's public search API."""
    term = f"{track.artists[0]} {track.title}" if track.artists else track.title
    query = urllib.parse.urlencode(
        {"term": term, "entity": "song", "attribute": "songTerm", "limit": 8}
    )
    payload = _json(f"https://itunes.apple.com/search?{query}")
    target_title = _norm(track.title)
    target_artist = _norm(track.artists[0]) if track.artists else ""

    best: dict | None = None
    best_score = 0
    for item in payload.get("results") or []:
        if not isinstance(item, dict):
            continue
        candidate_title = _norm(item.get("trackName") or "")
        if not candidate_title or not target_title:
            continue
        if candidate_title == target_title:
            title_score = 3
        elif candidate_title.startswith(target_title) or target_title.startswith(candidate_title):
            title_score = 2
        else:
            continue
        candidate_artist = _norm(item.get("artistName") or "")
        if target_artist:
            if candidate_artist == target_artist:
                artist_score = 2
            elif target_artist in candidate_artist or candidate_artist in target_artist:
                artist_score = 1
            else:
                continue
        else:
            artist_score = 0
        score = title_score * 10 + artist_score
        if score > best_score:
            best, best_score = item, score

    if not best:
        return track

    cover = track.cover
    artwork = best.get("artworkUrl100") or ""
    if artwork:
        cover = re.sub(r"/\d+x\d+bb\.", "/600x600bb.", artwork)
    duration = track.duration
    if not duration:
        duration = round((best.get("trackTimeMillis") or 0) / 1000)
    artists = track.artists
    if not artists and best.get("artistName"):
        artists = (best["artistName"],)
    return replace(
        track,
        artists=artists,
        album=track.album or best.get("collectionName") or "",
        cover=cover,
        duration=duration,
    )


def _from_oembed(kind: str, sid: str) -> Resolution:
    target = urllib.parse.quote(f"https://open.spotify.com/{kind}/{sid}", safe="")
    payload = _json(f"https://open.spotify.com/oembed?url={target}")
    title = payload.get("title")
    if not title:
        raise SpotifyError("Spotify did not describe this link")
    if kind != "track":
        raise SpotifyError(
            f"oEmbed only describes single tracks (this is a {kind})"
        )
    artist = payload.get("author_name") or ""
    track = Track(
        title=title,
        artists=(artist,) if artist else (),
        cover=payload.get("thumbnail_url"),
    )
    source = "Spotify oEmbed"
    try:
        enriched = _itunes_enrich(track)
    except SpotifyError:
        enriched = track
    if enriched != track:
        track = enriched
        source = "Spotify oEmbed + iTunes"
    return Resolution(kind, title, [track], source, track.cover)


# ------------------------------------------------------------------ public


def resolve(
    url: str,
    *,
    client_id: str = "",
    client_secret: str = "",
    on_log: LogFn | None = None,
) -> Resolution:
    """Resolve a Spotify track/album/playlist/artist link to metadata."""
    parsed = parse_link(url)
    if not parsed:
        raise SpotifyError("that does not look like a Spotify link")
    kind, sid = parsed
    log = on_log or (lambda _message, _level: None)
    errors: list[str] = []

    if client_id and client_secret:
        try:
            result = _from_api(kind, sid, client_id, client_secret)
            count = len(result.tracks)
            log(f"Spotify API: {count} {'track' if count == 1 else 'tracks'}", "info")
            if result.tracks:
                return result
            raise SpotifyError("the link contains no playable tracks")
        except SpotifyError as exc:
            errors.append(f"API: {exc}")
            log(f"Spotify API failed ({exc}); trying the public page", "warning")

    try:
        result = _from_embed(kind, sid)
        count = len(result.tracks)
        log(f"Spotify page: {count} {'track' if count == 1 else 'tracks'}", "info")
        return result
    except SpotifyError as exc:
        errors.append(f"page: {exc}")
        log(f"Spotify page failed ({exc})", "warning")

    try:
        result = _from_oembed(kind, sid)
        log("Resolved through Spotify oEmbed (single track)", "warning")
        return result
    except SpotifyError as exc:
        errors.append(f"oEmbed: {exc}")

    detail = " | ".join(dict.fromkeys(errors))
    if kind == "track":
        message = (
            "Could not read this Spotify track. Check the link, or add free "
            "Spotify API credentials in Settings for a more reliable lookup."
        )
    else:
        message = (
            f"Could not read this Spotify {kind}. Spotify hides list details in "
            "some regions — add free Spotify API credentials in Settings, or "
            "paste individual track links instead."
        )
    raise SpotifyError(f"{message}\n\nDetails: {detail}")
