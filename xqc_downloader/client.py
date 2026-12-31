from __future__ import annotations

import json
import os
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

from .config import Config
from .models import Video


class YtDlpClient:
    def __init__(self, config: Config):
        self.config = config
        self.python = sys.executable
        self.ffmpeg_location = self._find_ffmpeg()

    @staticmethod
    def _find_ffmpeg() -> str | None:
        configured = os.environ.get("FFMPEG_LOCATION")
        if configured:
            return configured
        executable = shutil.which("ffmpeg")
        if executable:
            return executable
        try:
            import imageio_ffmpeg

            return imageio_ffmpeg.get_ffmpeg_exe()
        except (ImportError, RuntimeError):
            return None

    def _base_command(self) -> list[str]:
        return [self.python, "-m", "yt_dlp", "--ignore-config"]

    def discover(self) -> list[Video]:
        command = self._base_command() + [
            "--flat-playlist",
            "--dump-single-json",
            "--no-warnings",
            "--no-progress",
            "--playlist-end",
            str(self.config.playlist_limit),
            "--extractor-retries",
            "3",
            "--socket-timeout",
            "30",
            self.config.channel_url,
        ]
        result = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace")
        if result.returncode != 0:
            details = (result.stderr or result.stdout)[-2000:]
            raise RuntimeError(f"读取频道列表失败：{details}")
        try:
            payload = json.loads(result.stdout)
        except json.JSONDecodeError as error:
            raise RuntimeError("频道列表返回了无法解析的数据") from error

        entries = payload.get("entries")
        if entries is None:
            entries = [payload]
        videos = [Video.from_yt_dlp(entry) for entry in entries if entry]
        return [video for video in videos if video is not None]

    def download(self, video: Video) -> Path:
        video_dir = self.config.output_dir / video.video_id
        video_dir.mkdir(parents=True, exist_ok=True)
        output_template = str(video_dir / "source.%(ext)s")
        log_path = video_dir / "download.log"

        command = self._base_command() + [
            "--no-playlist",
            "--newline",
            "--retries",
            "3",
            "--fragment-retries",
            "3",
            "--concurrent-fragments",
            "4",
            "--socket-timeout",
            "30",
            "--write-info-json",
            "--write-thumbnail",
            "--merge-output-format",
            "mp4",
            "--format",
            self.config.format_selector,
            "--output",
            output_template,
        ]
        if self.ffmpeg_location:
            command.extend(["--ffmpeg-location", self.ffmpeg_location])
        command.append(video.webpage_url)

        with log_path.open("w", encoding="utf-8") as log:
            log.write("执行命令：" + shlex.join(command) + "\n\n")
            log.flush()
            result = subprocess.run(command, stdout=log, stderr=subprocess.STDOUT)
        if result.returncode != 0:
            raise RuntimeError(f"下载失败，退出码 {result.returncode}；详情见 {log_path}")

        media = self._find_media_file(video_dir)
        if media is None:
            raise RuntimeError(f"下载命令结束但未找到视频文件；详情见 {log_path}")
        return media

    @staticmethod
    def _find_media_file(video_dir: Path) -> Path | None:
        excluded = {".json", ".jpg", ".jpeg", ".png", ".webp", ".part", ".ytdl", ".log", ".srt", ".vtt", ".ass"}
        candidates = [
            path
            for path in video_dir.glob("source*")
            if path.is_file() and path.suffix.lower() not in excluded and not path.name.endswith(".part")
        ]
        if not candidates:
            return None
        exact_mp4 = video_dir / "source.mp4"
        if exact_mp4 in candidates:
            return exact_mp4
        return max(candidates, key=lambda path: path.stat().st_size)
