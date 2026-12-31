from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Config:
    channel_url: str
    output_dir: Path
    db_path: Path
    playlist_limit: int = 10
    max_downloads_per_run: int = 2
    max_attempts: int = 3
    format_selector: str = "bv*[height<=1080]+ba/b[height<=1080]/b"
    authorization_confirmed: bool = False
    authorization_note: str = ""

    @property
    def authorized(self) -> bool:
        return self.authorization_confirmed and bool(self.authorization_note.strip())

    @classmethod
    def load(cls, path: str | Path) -> "Config":
        config_path = Path(path).resolve()
        with config_path.open("r", encoding="utf-8") as handle:
            data = json.load(handle)

        base_dir = config_path.parent

        def resolve_path(value: str) -> Path:
            target = Path(value)
            return target if target.is_absolute() else base_dir / target

        config = cls(
            channel_url=data["channel_url"],
            output_dir=resolve_path(data.get("output_dir", "downloads")),
            db_path=resolve_path(data.get("db_path", "state/jobs.sqlite")),
            playlist_limit=int(data.get("playlist_limit", 10)),
            max_downloads_per_run=int(data.get("max_downloads_per_run", 2)),
            max_attempts=int(data.get("max_attempts", 3)),
            format_selector=data.get(
                "format_selector", "bv*[height<=1080]+ba/b[height<=1080]/b"
            ),
            authorization_confirmed=bool(data.get("authorization_confirmed", False)),
            authorization_note=str(data.get("authorization_note", "")),
        )
        config.validate()
        return config

    def validate(self) -> None:
        if not self.channel_url.startswith(("https://www.youtube.com/", "https://youtube.com/")):
            raise ValueError("channel_url 必须是 YouTube 频道地址")
        for name in ("playlist_limit", "max_downloads_per_run", "max_attempts"):
            if getattr(self, name) <= 0:
                raise ValueError(f"{name} 必须大于 0")
        if self.authorization_confirmed and not self.authorization_note.strip():
            raise ValueError("开启授权开关前，请填写 authorization_note 说明授权依据")
