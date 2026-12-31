from __future__ import annotations

import hashlib
import hmac
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from bilibili_uploader.api import BiliAPIError, BiliCredentials, BiliMetadata, BiliOpenAPI, build_signed_headers
from bilibili_uploader.cli import main as cli_main


class FakeTransport:
    def __init__(self):
        self.calls: list[dict] = []

    def __call__(self, method: str, url: str, headers: dict[str, str], body: bytes | None):
        self.calls.append({"method": method, "url": url, "headers": headers, "body": body})
        if "/arcopen/fn/archive/video/init" in url:
            payload = {"code": 0, "data": {"upload_token": "test-token"}}
        elif "/arcopen/fn/archive/add-by-utoken" in url:
            payload = {"code": 0, "data": {"resource_id": "BV1TEST"}}
        elif "/video/v2/upload" in url or "/video/v2/part/upload" in url or "/video/complete" in url:
            payload = {"code": 0, "message": "0"}
        else:
            payload = {"code": -404, "message": "未模拟的接口"}
        return 200, json.dumps(payload).encode("utf-8")


class BiliUploaderTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)
        self.credentials = BiliCredentials("client-id", "app-secret", "access-token")
        self.transport = FakeTransport()
        self.api = BiliOpenAPI(self.credentials, transport=self.transport)
        self.metadata = BiliMetadata(
            title="测试转载视频",
            tid=171,
            tag="xQc,翻译",
            desc="授权转载测试",
            copyright=2,
            source="https://www.youtube.com/watch?v=abc123",
            authorization_note="已获得授权方书面许可",
        )

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_signature_follows_v2_rule(self) -> None:
        body = b'{"name":"test.mp4","utype":"1"}'
        headers = build_signed_headers(
            self.credentials, body, timestamp="1730188313", nonce="fixed-nonce"
        )
        canonical = "\n".join(
            [
                "x-bili-accesskeyid:client-id",
                f"x-bili-content-md5:{hashlib.md5(body).hexdigest()}",
                "x-bili-signature-method:HMAC-SHA256",
                "x-bili-signature-nonce:fixed-nonce",
                "x-bili-signature-version:2.0",
                "x-bili-timestamp:1730188313",
            ]
        )
        expected = hmac.new(b"app-secret", canonical.encode("utf-8"), hashlib.sha256).hexdigest()
        self.assertEqual(headers["Authorization"], expected)
        self.assertEqual(headers["access-token"], "access-token")

    def test_small_video_upload_and_submit(self) -> None:
        video = self.root / "small.mp4"
        content = b"fake-mp4-content"
        video.write_bytes(content)

        resource_id = self.api.upload_video(video, self.metadata)
        self.assertEqual(resource_id, "BV1TEST")
        urls = [call["url"] for call in self.transport.calls]
        self.assertEqual(len(urls), 4)
        self.assertIn("/arcopen/fn/archive/video/init", urls[0])
        self.assertIn("/video/v2/upload?", urls[1])
        self.assertIn("/arcopen/fn/archive/video/complete?", urls[2])
        self.assertIn("/arcopen/fn/archive/add-by-utoken?", urls[3])
        self.assertEqual(self.transport.calls[1]["body"], content)
        self.assertEqual(self.transport.calls[1]["headers"]["Content-Type"], "application/octet-stream")
        submitted = json.loads(self.transport.calls[3]["body"].decode("utf-8"))
        self.assertEqual(submitted["copyright"], 2)
        self.assertEqual(submitted["source"], self.metadata.source)

    def test_chunk_upload_orders_parts(self) -> None:
        video = self.root / "chunked.mp4"
        content = b"abcdefghijklmnopqrstuvwxy"
        video.write_bytes(content)

        self.api.upload_video(video, self.metadata, part_size=10, force_chunk=True)
        part_calls = [call for call in self.transport.calls if "/video/v2/part/upload" in call["url"]]
        self.assertEqual([call["body"] for call in part_calls], [b"abcdefghij", b"klmnopqrst", b"uvwxy"])
        self.assertIn("part_number=1", part_calls[0]["url"])
        self.assertIn("part_number=2", part_calls[1]["url"])
        self.assertIn("part_number=3", part_calls[2]["url"])
        self.assertEqual(b"".join(call["body"] for call in part_calls), content)

    def test_metadata_gate(self) -> None:
        with self.assertRaises(ValueError):
            BiliMetadata(
                title="无授权", tid=171, tag="xQc", copyright=2,
                source="https://www.youtube.com/watch?v=abc", authorization_note=""
            ).validate()
        with self.assertRaises(ValueError):
            BiliMetadata(
                title="无来源", tid=171, tag="xQc", copyright=2,
                source="", authorization_note="已获授权"
            ).validate()

    def test_api_error_is_reported(self) -> None:
        video = self.root / "error.mp4"
        video.write_bytes(b"content")

        def failing_transport(method, url, headers, body):
            payload = json.dumps({"code": -403, "message": "无权限", "request_id": "req-1"}).encode("utf-8")
            return 200, payload

        api = BiliOpenAPI(self.credentials, transport=failing_transport)
        with self.assertRaises(BiliAPIError) as context:
            api.init_upload(video)
        self.assertEqual(context.exception.code, -403)

    def test_cli_dry_run_does_not_send(self) -> None:
        video = self.root / "cli.mp4"
        video.write_bytes(b"content")
        output = io.StringIO()
        argv = [
            "bilibili_uploader", "upload",
            "--video", str(video),
            "--title", "CLI 测试",
            "--tid", "171",
            "--tag", "xQc,翻译",
            "--source", "https://www.youtube.com/watch?v=abc123",
            "--authorization-note", "已获授权",
            "--dry-run",
        ]
        with patch("sys.argv", argv), redirect_stdout(output):
            code = cli_main()
        self.assertEqual(code, 0)
        payload = json.loads(output.getvalue())
        self.assertEqual(payload["status"], "dry_run")


if __name__ == "__main__":
    unittest.main()
