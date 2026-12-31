from pathlib import Path

from .api import (
    BiliAPIError,
    BiliCredentials,
    BiliMetadata,
    BiliOpenAPI,
    DEFAULT_PART_SIZE,
)


def upload_video_from_file(
    video_path: str,
    metadata: BiliMetadata,
    *,
    credentials: BiliCredentials | None = None,
    part_size: int = DEFAULT_PART_SIZE,
) -> str:
    """调用哔哩哔哩开放平台上传本地视频并返回稿件 BV 号。"""
    auth = credentials or BiliCredentials.from_env()
    return BiliOpenAPI(auth).upload_video(Path(video_path), metadata, part_size=part_size)


__all__ = [
    "BiliAPIError",
    "BiliCredentials",
    "BiliMetadata",
    "BiliOpenAPI",
    "DEFAULT_PART_SIZE",
    "upload_video_from_file",
]
