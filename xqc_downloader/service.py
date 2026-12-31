from __future__ import annotations

import logging

from .client import YtDlpClient
from .config import Config
from .state import State

logger = logging.getLogger(__name__)


class Pipeline:
    def __init__(self, config: Config, client: YtDlpClient | None = None):
        self.config = config
        self.client = client or YtDlpClient(config)
        self.state = State(config.db_path)

    def run_once(self, catch_up: bool = False) -> dict[str, object]:
        self.state.reset_interrupted()
        first_run = not self.state.is_initialized()
        videos = self.client.discover()
        new_count = 0

        for video in videos:
            initial_status = "PENDING" if catch_up or not first_run else "BASELINE"
            if self.state.discover(video, initial_status, requeue_baseline=catch_up):
                new_count += 1

        if first_run:
            self.state.mark_initialized()
            if not catch_up:
                logger.info("首次运行已记录 %s 个现有视频，不下载历史 backlog", len(videos))

        summary: dict[str, object] = {
            "discovered": len(videos),
            "new": new_count,
            "downloaded": 0,
            "failed": 0,
            "authorization_blocked": False,
        }

        if not self.config.authorized:
            summary["authorization_blocked"] = True
            summary["waiting"] = self.state.pending_count()
            logger.warning("授权开关未开启，本次只更新视频清单，不执行下载")
            return summary

        pending = self.state.retryable(self.config.max_attempts)
        selected = pending[: self.config.max_downloads_per_run]
        summary["selected"] = len(selected)

        for video in selected:
            logger.info("开始下载：%s (%s)", video.title, video.video_id)
            self.state.mark_downloading(video.video_id)
            try:
                file_path = self.client.download(video)
            except Exception as error:
                self.state.mark_failed(video.video_id, str(error))
                summary["failed"] = int(summary["failed"]) + 1
                logger.error("下载失败：%s；%s", video.video_id, error)
                continue

            self.state.mark_downloaded(video.video_id, file_path)
            summary["downloaded"] = int(summary["downloaded"]) + 1
            logger.info("下载完成：%s", file_path)

        return summary
