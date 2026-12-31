from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path

from .config import Config
from .service import Pipeline
from .state import State


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="授权视频的频道更新发现与本地归档工具")
    parser.add_argument("--config", default="config.json", help="JSON 配置文件路径")
    subparsers = parser.add_subparsers(dest="command", required=True)

    run = subparsers.add_parser("run", help="执行一次检查和下载")
    run.add_argument("--catch-up", action="store_true", help="将当前列表中的历史基线视频也加入下载队列")

    subparsers.add_parser("status", help="查看下载状态和最近记录")
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    config_path = Path(args.config).resolve()

    if args.command == "status":
        config = Config.load(config_path)
        print(State(config.db_path))
        return 0

    if args.command == "run":
        config = Config.load(config_path)
        summary = Pipeline(config).run_once(catch_up=args.catch_up)
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return 0

    return 2


if __name__ == "__main__":
    raise SystemExit(main())
