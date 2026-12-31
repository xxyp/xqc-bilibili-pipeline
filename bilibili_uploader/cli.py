from __future__ import annotations

import argparse
import json
from pathlib import Path

from .api import BiliCredentials, BiliMetadata, BiliOpenAPI, DEFAULT_PART_SIZE

ROOT = Path(__file__).resolve().parent.parent


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="通过哔哩哔哩开放平台投稿本地视频")
    subparsers = parser.add_subparsers(dest="command", required=True)
    upload = subparsers.add_parser("upload", help="上传本地视频并投递稿件")

    upload.add_argument("--video", help="本地视频文件路径，推荐 mp4")
    upload.add_argument("--video-id", help="下载状态中的 YouTube 视频 ID，自动定位 downloads/<ID>/source.mp4")
    upload.add_argument("--title", required=True, help="稿件标题，少于 80 字")
    upload.add_argument("--tid", type=int, required=True, help="哔哩哔哩分区 ID")
    upload.add_argument("--tag", required=True, help="标签，英文逗号分隔，总长度小于 200 字")
    upload.add_argument("--desc", default="", help="稿件简介，少于 250 字")
    upload.add_argument("--copyright", type=int, default=2, choices=(1, 2), help="1 原创，2 转载，默认 2")
    upload.add_argument("--source", default="", help="转载时的原视频链接")
    upload.add_argument("--cover-url", default="", help="已上传封面的 URL，可留空")
    upload.add_argument("--authorization-note", default="", help="授权依据说明，必填")
    upload.add_argument("--part-size-mb", type=int, default=DEFAULT_PART_SIZE // (1024 * 1024), help="分片大小 MB，默认 10")
    upload.add_argument("--dry-run", action="store_true", help="只校验参数和路径，不调用上传接口")
    upload.add_argument("--confirm", action="store_true", help="真正调用上传和投稿接口，必须显式传入")
    return parser


def resolve_video_and_source(args: argparse.Namespace) -> tuple[Path, str]:
    if args.video:
        video_path = Path(args.video).resolve()
        source = args.source
        info_path = video_path.parent / "source.info.json"
        if not source and info_path.is_file():
            try:
                source = str(json.loads(info_path.read_text(encoding="utf-8")).get("webpage_url") or "")
            except (OSError, ValueError):
                source = ""
        return video_path, source

    if args.video_id:
        video_path = ROOT / "downloads" / args.video_id / "source.mp4"
        source = args.source or f"https://www.youtube.com/watch?v={args.video_id}"
        return video_path, source

    raise ValueError("--video 和 --video-id 至少需要提供一个")


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    if args.command != "upload":
        return 2

    video_path, source = resolve_video_and_source(args)
    metadata = BiliMetadata(
        title=args.title,
        tid=args.tid,
        tag=args.tag,
        desc=args.desc,
        copyright=args.copyright,
        source=source,
        cover_url=args.cover_url,
        authorization_note=args.authorization_note,
    )
    metadata.validate()
    if not video_path.is_file():
        raise FileNotFoundError(f"视频文件不存在：{video_path}")

    plan = {
        "video": str(video_path),
        "size_bytes": video_path.stat().st_size,
        "title": metadata.title,
        "tid": metadata.tid,
        "tag": metadata.tag,
        "copyright": metadata.copyright,
        "source": metadata.source,
        "authorization_note": metadata.authorization_note,
    }

    if args.dry_run or not args.confirm:
        plan["status"] = "dry_run" if args.dry_run else "blocked_missing_confirm"
        print(json.dumps(plan, ensure_ascii=False, indent=2))
        if not args.dry_run:
            print("确认无误后追加 --confirm 才会真正上传。")
        return 0

    credentials = BiliCredentials.from_env()
    api = BiliOpenAPI(credentials)
    resource_id = api.upload_video(
        video_path, metadata, part_size=args.part_size_mb * 1024 * 1024
    )
    plan["status"] = "submitted"
    plan["resource_id"] = resource_id
    print(json.dumps(plan, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
