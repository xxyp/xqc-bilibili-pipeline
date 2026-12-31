from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class Video:
    video_id: str
    title: str
    webpage_url: str
    published_at: str | None = None

    @classmethod
    def from_yt_dlp(cls, entry: dict[str, Any]) -> "Video | None":
        video_id = str(entry.get("id") or "").strip()
        if not video_id:
            return None

        live_status = entry.get("live_status")
        if live_status in {"is_live", "is_upcoming", "post_live"}:
            return None
        if entry.get("availability") in {"private", "premium_only", "subscriber_only", "needs_auth"}:
            return None

        webpage_url = entry.get("webpage_url") or entry.get("url") or ""
        if not str(webpage_url).startswith("http"):
            webpage_url = f"https://www.youtube.com/watch?v={video_id}"

        published_at = entry.get("upload_date") or entry.get("timestamp")
        return cls(
            video_id=video_id,
            title=str(entry.get("title") or video_id),
            webpage_url=str(webpage_url),
            published_at=str(published_at) if published_at is not None else None,
        )
