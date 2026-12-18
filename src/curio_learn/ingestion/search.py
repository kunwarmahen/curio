"""Searching YouTube for courses and lectures, with yt-dlp. One request per search: a
results page, as a browser loads it. Never downloads media or captions."""

from __future__ import annotations

from typing import Literal, Protocol
from urllib.parse import quote_plus

from pydantic import BaseModel

from curio_learn.errors import RateLimited, VideoUnavailable

# YouTube's own search filters: playlists only, videos over 20 minutes, and videos of any
# length ("any_video", for explainers of one idea; results come back as kind "video").
_FILTER = {"playlist": "EgIQAw%3D%3D", "video": "EgIYAg%3D%3D", "any_video": "EgIQAQ%3D%3D"}
Kind = Literal["playlist", "video", "any_video"]
_BLOCKED = ("429", "Too Many Requests", "confirm you", "not a bot")


class SearchResult(BaseModel):
    kind: Literal["playlist", "video"]
    id: str  # a playlist id or a video id
    title: str
    channel: str = ""
    description: str = ""  # a video's opening lines; playlists come without
    views: int = 0
    verified: bool = False
    duration_s: float = 0.0  # a playlist's, once listed
    lectures: list[str] = []  # a playlist's lecture titles, once listed


class SearchProvider(Protocol):
    def search(self, query: str, kind: Kind, limit: int) -> list[SearchResult]: ...


def blocked(message: str) -> bool:
    """YouTube refusing this computer: too many requests, or its "not a bot" check."""
    return any(x in message for x in _BLOCKED)


class YtDlpSearchProvider:
    def search(self, query: str, kind: Kind, limit: int) -> list[SearchResult]:
        import yt_dlp

        url = f"https://www.youtube.com/results?search_query={quote_plus(query)}&sp={_FILTER[kind]}"
        opts = {"quiet": True, "no_warnings": True, "skip_download": True, "extract_flat": True, "playlistend": limit}
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(url, download=False)
        except yt_dlp.utils.DownloadError as exc:
            msg = str(exc)
            if blocked(msg):
                raise RateLimited("YouTube is limiting this computer; try searching again tomorrow.") from exc
            raise VideoUnavailable(f"Couldn't search YouTube: {msg.replace('ERROR: ', '')}") from exc
        out = []
        for e in info.get("entries") or []:
            e = e or {}
            if not e.get("id") or not e.get("title"):
                continue
            out.append(
                SearchResult(
                    kind="playlist" if kind == "playlist" else "video",
                    id=e["id"],
                    title=e["title"],
                    channel=e.get("channel") or e.get("uploader") or "",
                    description=(e.get("description") or "")[:300],
                    views=int(e.get("view_count") or 0),
                    verified=bool(e.get("channel_is_verified")),
                    duration_s=float(e.get("duration") or 0),
                )
            )
        return out[:limit]
