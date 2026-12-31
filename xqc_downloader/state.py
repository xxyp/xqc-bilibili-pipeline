from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from .models import Video


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class State:
    def __init__(self, db_path: Path):
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.db_path)
        connection.row_factory = sqlite3.Row
        return connection

    @contextmanager
    def _connection(self):
        connection = self._connect()
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    def _initialize(self) -> None:
        with self._connection() as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS videos (
                    video_id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    webpage_url TEXT NOT NULL,
                    published_at TEXT,
                    discovered_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    status TEXT NOT NULL,
                    attempts INTEGER NOT NULL DEFAULT 0,
                    file_path TEXT,
                    error TEXT
                );
                CREATE INDEX IF NOT EXISTS idx_videos_status ON videos(status);
                CREATE TABLE IF NOT EXISTS metadata (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );
                """
            )

    def is_initialized(self) -> bool:
        with self._connection() as connection:
            row = connection.execute(
                "SELECT value FROM metadata WHERE key = 'initialized'"
            ).fetchone()
        return bool(row and row["value"] == "1")

    def mark_initialized(self) -> None:
        with self._connection() as connection:
            connection.execute(
                "INSERT OR REPLACE INTO metadata(key, value) VALUES('initialized', '1')"
            )

    def discover(self, video: Video, initial_status: str, requeue_baseline: bool = False) -> bool:
        now = utc_now()
        with self._connection() as connection:
            cursor = connection.execute(
                """
                INSERT OR IGNORE INTO videos(
                    video_id, title, webpage_url, published_at,
                    discovered_at, updated_at, status
                ) VALUES(?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    video.video_id,
                    video.title,
                    video.webpage_url,
                    video.published_at,
                    now,
                    now,
                    initial_status,
                ),
            )
            inserted = cursor.rowcount == 1
            if not inserted:
                connection.execute(
                    """
                    UPDATE videos SET title = ?, webpage_url = ?, published_at = ?, updated_at = ?
                    WHERE video_id = ?
                    """,
                    (video.title, video.webpage_url, video.published_at, now, video.video_id),
                )
                if requeue_baseline:
                    connection.execute(
                        """
                        UPDATE videos SET status = 'PENDING', error = NULL, updated_at = ?
                        WHERE video_id = ? AND status = 'BASELINE'
                        """,
                        (now, video.video_id),
                    )
        return inserted

    def reset_interrupted(self) -> None:
        with self._connection() as connection:
            connection.execute(
                """
                UPDATE videos SET status = 'FAILED', error = '上次运行中断，等待重试', updated_at = ?
                WHERE status = 'DOWNLOADING'
                """,
                (utc_now(),),
            )

    def retryable(self, max_attempts: int) -> list[Video]:
        with self._connection() as connection:
            rows = connection.execute(
                """
                SELECT video_id, title, webpage_url, published_at FROM videos
                WHERE (status = 'PENDING' OR (status = 'FAILED' AND attempts < ?))
                ORDER BY discovered_at, video_id
                """,
                (max_attempts,),
            ).fetchall()
        return [
            Video(row["video_id"], row["title"], row["webpage_url"], row["published_at"])
            for row in rows
        ]

    def pending_count(self) -> int:
        with self._connection() as connection:
            row = connection.execute(
                "SELECT COUNT(*) AS count FROM videos WHERE status IN ('PENDING', 'FAILED')"
            ).fetchone()
        return int(row["count"])

    def mark_downloading(self, video_id: str) -> None:
        with self._connection() as connection:
            connection.execute(
                """
                UPDATE videos SET status = 'DOWNLOADING', attempts = attempts + 1,
                    error = NULL, updated_at = ? WHERE video_id = ?
                """,
                (utc_now(), video_id),
            )

    def mark_downloaded(self, video_id: str, file_path: Path) -> None:
        with self._connection() as connection:
            connection.execute(
                """
                UPDATE videos SET status = 'DOWNLOADED', file_path = ?,
                    error = NULL, updated_at = ? WHERE video_id = ?
                """,
                (str(file_path.resolve()), utc_now(), video_id),
            )

    def mark_failed(self, video_id: str, error: str) -> None:
        with self._connection() as connection:
            connection.execute(
                """
                UPDATE videos SET status = 'FAILED', error = ?, updated_at = ?
                WHERE video_id = ?
                """,
                (error[-2000:], utc_now(), video_id),
            )

    def summary(self) -> dict[str, object]:
        with self._connection() as connection:
            counts = {
                row["status"]: row["count"]
                for row in connection.execute(
                    "SELECT status, COUNT(*) AS count FROM videos GROUP BY status"
                ).fetchall()
            }
            recent = [
                dict(row)
                for row in connection.execute(
                    """
                    SELECT video_id, title, status, attempts, file_path, error, updated_at
                    FROM videos ORDER BY updated_at DESC LIMIT 10
                    """
                ).fetchall()
            ]
        return {"initialized": self.is_initialized(), "counts": counts, "recent": recent}

    def __str__(self) -> str:
        return json.dumps(self.summary(), ensure_ascii=False, indent=2)
