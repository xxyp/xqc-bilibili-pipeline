from __future__ import annotations

import hashlib
import hmac
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

MEMBER_BASE = "https://member.bilibili.com"
UPOS_BASE = "https://openupos.bilivideo.com"
SMALL_FILE_LIMIT = 100 * 1024 * 1024
MAX_FILE_SIZE = 4 * 1024 * 1024 * 1024
DEFAULT_PART_SIZE = 10 * 1024 * 1024

Transport = Callable[[str, str, dict[str, str], bytes | None], tuple[int, bytes]]


class BiliAPIError(RuntimeError):
    def __init__(self, code: int, message: str, request_id: str = ""):
        super().__init__(f"哔哩哔哩接口错误 code={code} message={message} request_id={request_id}")
        self.code = code
        self.request_id = request_id


@dataclass(frozen=True)
class BiliCredentials:
    client_id: str
    app_secret: str
    access_token: str

    @classmethod
    def from_env(cls) -> "BiliCredentials":
        missing = [
            name
            for name in ("BILI_CLIENT_ID", "BILI_APP_SECRET", "BILI_ACCESS_TOKEN")
            if not os.environ.get(name)
        ]
        if missing:
            raise RuntimeError("缺少环境变量：" + ", ".join(missing))
        return cls(
            client_id=os.environ["BILI_CLIENT_ID"],
            app_secret=os.environ["BILI_APP_SECRET"],
            access_token=os.environ["BILI_ACCESS_TOKEN"],
        )


@dataclass(frozen=True)
class BiliMetadata:
    title: str
    tid: int
    tag: str
    desc: str = ""
    copyright: int = 2
    source: str = ""
    cover_url: str = ""
    no_reprint: int = 0
    authorization_note: str = ""

    def validate(self) -> None:
        if not self.authorization_note.strip():
            raise ValueError("必须填写 authorization_note，说明转载或代投授权依据")
        if not self.title.strip() or len(self.title) >= 80:
            raise ValueError("标题不能为空且长度需小于 80 字")
        if not self.tag.strip() or len(self.tag) >= 200:
            raise ValueError("标签不能为空且总长度需小于 200 字")
        if len(self.desc) >= 250:
            raise ValueError("简介长度需小于 250 字")
        if self.copyright not in (1, 2):
            raise ValueError("copyright 只能为 1（原创）或 2（转载）")
        if self.copyright == 2 and not self.source.strip():
            raise ValueError("转载投稿必须填写 source 原视频链接")
        if self.no_reprint not in (0, 1):
            raise ValueError("no_reprint 只能为 0 或 1")


def default_transport(
    method: str, url: str, headers: dict[str, str], body: bytes | None
) -> tuple[int, bytes]:
    request = urllib.request.Request(url, data=body, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as error:
        return error.code, error.read()


def build_signed_headers(
    credentials: BiliCredentials, body: bytes, timestamp: str | None = None, nonce: str | None = None
) -> dict[str, str]:
    sign_fields = {
        "x-bili-accesskeyid": credentials.client_id,
        "x-bili-content-md5": hashlib.md5(body).hexdigest(),
        "x-bili-signature-method": "HMAC-SHA256",
        "x-bili-signature-nonce": nonce or uuid.uuid4().hex,
        "x-bili-signature-version": "2.0",
        "x-bili-timestamp": timestamp or str(int(time.time())),
    }
    canonical = "\n".join(f"{key}:{sign_fields[key]}" for key in sorted(sign_fields))
    signature = hmac.new(
        credentials.app_secret.encode("utf-8"), canonical.encode("utf-8"), hashlib.sha256
    ).hexdigest()

    headers = {
        "Accept": "application/json",
        "Content-Type": "application/json",
        "access-token": credentials.access_token,
        "Authorization": signature,
    }
    headers.update(sign_fields)
    return headers


class BiliOpenAPI:
    def __init__(self, credentials: BiliCredentials, transport: Transport | None = None):
        self.credentials = credentials
        self.transport = transport or default_transport

    @staticmethod
    def _parse_json(status: int, raw: bytes) -> dict:
        try:
            payload = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise RuntimeError(f"接口返回非 JSON 数据，HTTP {status}：{raw[:500]!r}") from error
        if status != 200 or payload.get("code") != 0:
            raise BiliAPIError(
                int(payload.get("code", status)),
                str(payload.get("message", "未知错误")),
                str(payload.get("request_id", "")),
            )
        return payload

    def _signed_json(
        self, path: str, body: dict | None = None, params: dict | None = None
    ) -> dict:
        raw_body = b"" if body is None else json.dumps(
            body, separators=(",", ":"), ensure_ascii=False
        ).encode("utf-8")
        headers = build_signed_headers(self.credentials, raw_body)
        url = MEMBER_BASE + path
        if params:
            url += "?" + urllib.parse.urlencode(params)
        status, raw = self.transport("POST", url, headers, raw_body)
        return self._parse_json(status, raw)

    def _raw_upload(self, url: str, body: bytes) -> dict:
        headers = {"Accept": "application/json", "Content-Type": "application/octet-stream"}
        status, raw = self.transport("POST", url, headers, body)
        return self._parse_json(status, raw)

    @staticmethod
    def _validate_video(path: Path) -> int:
        if not path.is_file():
            raise FileNotFoundError(f"视频文件不存在：{path}")
        if path.suffix.lower() not in {".mp4", ".flv"}:
            raise ValueError("开放平台推荐使用 mp4 或 flv 封装格式")
        size = path.stat().st_size
        if size <= 0 or size > MAX_FILE_SIZE:
            raise ValueError(f"文件大小需在 1 字节到 4GB 之间，当前为 {size} 字节")
        return size

    def init_upload(self, path: Path) -> str:
        size = self._validate_video(path)
        utype = "1" if size <= SMALL_FILE_LIMIT else "0"
        payload = self._signed_json(
            "/arcopen/fn/archive/video/init", {"name": path.name, "utype": utype}
        )
        token = (payload.get("data") or {}).get("upload_token")
        if not token:
            raise RuntimeError("初始化上传未返回 upload_token")
        return str(token)

    def upload_small_file(self, token: str, path: Path) -> None:
        url = UPOS_BASE + "/video/v2/upload?" + urllib.parse.urlencode({"upload_token": token})
        self._raw_upload(url, path.read_bytes())

    def upload_chunks(
        self, token: str, path: Path, *, part_size: int = DEFAULT_PART_SIZE, retries: int = 3
    ) -> None:
        if part_size <= 0:
            raise ValueError("part_size 必须大于 0")
        part_number = 0
        with path.open("rb") as handle:
            while True:
                chunk = handle.read(part_size)
                if not chunk:
                    break
                part_number += 1
                url = UPOS_BASE + "/video/v2/part/upload?" + urllib.parse.urlencode(
                    {"upload_token": token, "part_number": part_number}
                )
                last_error: Exception | None = None
                for attempt in range(retries):
                    try:
                        self._raw_upload(url, chunk)
                        last_error = None
                        break
                    except BiliAPIError:
                        raise
                    except Exception as error:
                        last_error = error
                        if attempt + 1 < retries:
                            time.sleep(2**attempt)
                if last_error is not None:
                    raise RuntimeError(f"第 {part_number} 个分片上传失败：{last_error}") from last_error
        if part_number == 0:
            raise ValueError("视频文件为空")

    def complete_upload(self, token: str) -> None:
        self._signed_json(
            "/arcopen/fn/archive/video/complete", body=None, params={"upload_token": token}
        )

    def upload_cover(self, cover_path: Path) -> str:
        raise NotImplementedError("封面上传需 multipart 签名确认，当前请直接使用 cover_url 参数")

    def submit_archive(self, token: str, metadata: BiliMetadata) -> str:
        body: dict[str, object] = {
            "title": metadata.title,
            "tid": metadata.tid,
            "tag": metadata.tag,
            "copyright": metadata.copyright,
            "no_reprint": metadata.no_reprint,
        }
        if metadata.desc:
            body["desc"] = metadata.desc
        if metadata.cover_url:
            body["cover"] = metadata.cover_url
        if metadata.copyright == 2:
            body["source"] = metadata.source
        payload = self._signed_json(
            "/arcopen/fn/archive/add-by-utoken",
            body=body,
            params={"upload_token": token},
        )
        resource_id = (payload.get("data") or {}).get("resource_id")
        if not resource_id:
            raise RuntimeError("稿件提交未返回 resource_id")
        return str(resource_id)

    def upload_video(
        self, path: Path, metadata: BiliMetadata, *, part_size: int = DEFAULT_PART_SIZE,
        force_chunk: bool = False
    ) -> str:
        metadata.validate()
        token = self.init_upload(path)
        size = path.stat().st_size
        if size <= SMALL_FILE_LIMIT and not force_chunk:
            self.upload_small_file(token, path)
        else:
            self.upload_chunks(token, path, part_size=part_size)
        self.complete_upload(token)
        return self.submit_archive(token, metadata)
