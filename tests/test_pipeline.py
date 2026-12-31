from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from xqc_downloader.config import Config
from xqc_downloader.models import Video
from xqc_downloader.service import Pipeline


class FakeClient:
    def __init__(self, config: Config):
        self.config = config
        self.entries: list[Video] = []
        self.downloads: list[str] = []
        self.fail_once: set[str] = set()

    def discover(self) -> list[Video]:
        return list(self.entries)

    def download(self, video: Video) -> Path:
        if video.video_id in self.fail_once:
            self.fail_once.remove(video.video_id)
            raise RuntimeError("模拟网络失败")
        video_dir = self.config.output_dir / video.video_id
        video_dir.mkdir(parents=True, exist_ok=True)
        media_path = video_dir / "source.mp4"
        media_path.write_bytes(b"test-video")
        self.downloads.append(video.video_id)
        return media_path


class PipelineTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)
        self.config = Config(
            channel_url="https://www.youtube.com/@example/videos",
            output_dir=self.root / "downloads",
            db_path=self.root / "state" / "jobs.sqlite",
            max_downloads_per_run=2,
            max_attempts=3,
            authorization_confirmed=True,
            authorization_note="测试授权记录",
        )
        self.client = FakeClient(self.config)
        self.pipeline = Pipeline(self.config, client=self.client)

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    @staticmethod
    def video(video_id: str) -> Video:
        return Video(video_id, f"Video {video_id}", f"https://www.youtube.com/watch?v={video_id}")

    def test_first_run_creates_baseline_without_downloading(self) -> None:
        self.client.entries = [self.video("old-1"), self.video("old-2")]
        summary = self.pipeline.run_once()
        self.assertEqual(summary["discovered"], 2)
        self.assertEqual(self.client.downloads, [])
        self.assertEqual(self.pipeline.state.summary()["counts"]["BASELINE"], 2)

    def test_new_video_is_downloaded_only_once(self) -> None:
        self.client.entries = [self.video("old-1")]
        self.pipeline.run_once()
        self.client.entries.insert(0, self.video("new-1"))
        summary = self.pipeline.run_once()
        self.assertEqual(summary["downloaded"], 1)
        self.pipeline.run_once()
        self.assertEqual(self.client.downloads, ["new-1"])
        self.assertTrue((self.config.output_dir / "new-1" / "source.mp4").exists())

    def test_authorization_gate_blocks_download(self) -> None:
        config = Config(
            channel_url=self.config.channel_url,
            output_dir=self.config.output_dir,
            db_path=self.config.db_path,
            authorization_confirmed=False,
        )
        client = FakeClient(config)
        client.entries = [self.video("new-1")]
        pipeline = Pipeline(config, client=client)
        summary = pipeline.run_once(catch_up=True)
        self.assertTrue(summary["authorization_blocked"])
        self.assertEqual(client.downloads, [])
        self.assertEqual(summary["waiting"], 1)

    def test_failed_download_is_retried(self) -> None:
        self.client.entries = [self.video("old-1")]
        self.pipeline.run_once()
        self.client.entries.insert(0, self.video("new-1"))
        self.client.fail_once.add("new-1")
        first = self.pipeline.run_once()
        second = self.pipeline.run_once()
        self.assertEqual(first["failed"], 1)
        self.assertEqual(second["downloaded"], 1)
        self.assertEqual(self.client.downloads, ["new-1"])

    def test_catch_up_requeues_baseline(self) -> None:
        self.client.entries = [self.video("old-1")]
        self.pipeline.run_once()
        summary = self.pipeline.run_once(catch_up=True)
        self.assertEqual(summary["downloaded"], 1)
        self.assertEqual(self.client.downloads, ["old-1"])

    def test_interrupted_job_returns_to_retry_queue(self) -> None:
        self.client.entries = [self.video("old-1")]
        self.pipeline.run_once()
        self.client.entries.insert(0, self.video("new-1"))
        self.pipeline.state.discover(self.video("new-1"), "PENDING")
        self.pipeline.state.mark_downloading("new-1")
        summary = self.pipeline.run_once()
        self.assertEqual(summary["downloaded"], 1)


if __name__ == "__main__":
    unittest.main()
