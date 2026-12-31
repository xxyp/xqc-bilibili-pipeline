# xQc YouTube → 本地归档 → 哔哩哔哩投稿流程

> 本项目仅供**已获得权利人授权**的场景使用。默认授权开关关闭，投稿必须显式确认，不包含任何绕过 DRM、会员限制或 Cookie 模拟登录的行为。

## 一、整体流程思路

```text
YouTube 频道发现新视频
        ↓
SQLite 去重 + 授权校验
        ↓
本地下载归档（原视频 / 封面 / info.json）
        ↓  [待扩展]
音频提取 → faster-whisper 英文转写 → 分块翻译生成中文字幕
        ↓  [待扩展]
按话题密度 + 场景检测生成候选切片 → 人工确认起止点
        ↓
压制字幕 / 统一响度 / 生成封面 → 人工发布审核
        ↓
哔哩哔哩开放平台投稿（v2.0 签名）→ 记录 BV 号
```

**核心原则：自动处理、人工确认发布。** 发现、去重、下载、转写、翻译可以全自动；公开上传前保留人工确认，避免版权、错译和不适宜内容直接发布。

### 版权与合规边界

- 需取得 xQc 或相关权利人的授权，授权范围最好明确包含剪辑、翻译、加字幕、跨平台发布及是否允许商业化。
- 游戏画面、背景音乐等可能涉及第三方权利。
- 简介需注明原作者、原视频链接、翻译剪辑说明及授权情况，按实际情况选择「转载」或「自制」，不把搬运切片标为原创。

## 二、已落地代码

### 1. `xqc_downloader/` — 一次性视频发现与下载

- 使用 `yt-dlp` 读取频道公开列表，**无需 YouTube API Key**。
- 首次运行建立历史基线，避免一次拉下整个频道；之后只处理新增条目。
- SQLite 状态机：`BASELINE → PENDING → DOWNLOADING → DOWNLOADED / FAILED`。
- 失败最多重试 3 次，程序中断后可恢复，重复运行不会重复下载。
- 保存原视频、封面、`info.json` 与 `download.log`。
- 授权开关 `authorization_confirmed` 默认 `false`，未开启时只更新清单。

### 2. `bilibili_uploader/` — 哔哩哔哩官方 OpenAPI 投稿

- 走开放平台正式接口，使用 `client_id` + `app_secret` + `access_token` 与 **v2.0 HMAC-SHA256 签名**，不使用 Cookie 模拟登录。
- 100 MB 以下单文件上传；100 MB 以上按 10 MB 分片上传并合片。
- 支持转载/原创、原视频来源、标签、分区、简介、封面 URL。
- 必须填写 `--authorization-note`，并显式追加 `--confirm` 才会真正投稿；默认仅本地校验（`--dry-run`）。
- 需要已申请 `ARC_BASE` 权限的开放平台应用及用户 OAuth 授权。

## 三、目录结构

```text
xqc-bilibili-pipeline/
├── README.md                    # 本文档：流程思路、用法与容量估算
├── config.json                  # 频道、扫描窗口、单次下载数、格式与授权开关
├── requirements.txt             # Python 依赖
├── download_once.cmd            # Windows 一次性下载入口
├── upload_video.cmd             # Windows 投稿入口
├── xqc_downloader/
│   ├── __init__.py
│   ├── __main__.py
│   ├── cli.py                   # run / status 命令行
│   ├── config.py                # 配置加载与校验
│   ├── models.py                # Video 数据结构
│   ├── client.py                # yt-dlp 频道发现与下载封装
│   ├── service.py               # 发现 → 授权 → 下载 → 状态流转
│   └── state.py                 # SQLite 状态存储
├── bilibili_uploader/
│   ├── __init__.py
│   ├── __main__.py
│   ├── api.py                   # v2.0 签名、初始化、上传、合片、稿件提交
│   └── cli.py                   # 投稿命令行与预检门禁
├── tests/
│   ├── test_pipeline.py         # 下载流程 6 项测试
│   └── test_bilibili_uploader.py# 投稿流程 6 项测试
├── state/
│   └── jobs.sqlite              # 本地任务状态库（未包含在交付包中）
└── downloads/
    └── <video_id>/
        ├── source.mp4
        ├── info.json
        └── *.jpg                # 封面（运行后生成）
```

## 四、安装与运行

```bash
python -m venv .venv
.venv/Scripts/python.exe -m pip install -r requirements.txt
```

### 下载（一次性脚本，可每天手动调用或由外部调度触发）

```bash
./download_once.cmd
# 或
.venv/Scripts/python.exe -m xqc_downloader --config config.json run
```

- 把历史基线也加入下载队列：追加 `--catch-up`。
- 查看状态：`.venv/Scripts/python.exe -m xqc_downloader --config config.json status`。
- 授权后编辑 `config.json`：`authorization_confirmed: true`，并填写 `authorization_note`。

### 投稿

```bash
export BILI_CLIENT_ID="你的 client_id"
export BILI_APP_SECRET="你的 app_secret"
export BILI_ACCESS_TOKEN="用户授权 access_token"

./upload_video.cmd upload \
  --video "downloads/VIDEO_ID/source.mp4" \
  --title "视频标题" \
  --tid 171 \
  --tag "xQc,翻译" \
  --copyright 2 \
  --source "https://www.youtube.com/watch?v=VIDEO_ID" \
  --authorization-note "授权方、授权范围与日期" \
  --dry-run
```

确认无误后把 `--dry-run` 换成 `--confirm`。也可用 `--video-id VIDEO_ID` 自动定位文件并读取原视频链接。

Python 直接调用：

```python
from bilibili_uploader import upload_video_from_file, BiliMetadata

meta = BiliMetadata(
    title="视频标题",
    tid=171,
    tag="xQc,翻译",
    copyright=2,
    source="https://www.youtube.com/watch?v=VIDEO_ID",
    authorization_note="授权方、授权范围与日期",
)
bv_id = upload_video_from_file("downloads/VIDEO_ID/source.mp4", meta)
```

## 五、频道实测数据与容量估算

对 `https://www.youtube.com/@xQcOW/videos` 的实测（2026-12-28）：

| 指标 | 实测值 |
|---|---|
| 最近 15 条视频时间跨度 | 3.25 天，约 4.6 条/天 |
| 发布间隔 | 中位 2.8 小时，最短 1 小时 |
| 单条时长 | 19～73 分钟，中位 54.5 分钟，平均 50.9 分钟 |
| 短视频（≤60 秒） | 最近 80 条中 0 条；59 条超过 30 分钟 |

**容量估算（1080p，按 8～12 Mbps 常见码率）**：单条 50 分钟约 3～4.5 GB；每天 4～5 条约 14～21 GB；一个月约 400～600 GB。

### 保持每日同步的建议参数

当前默认 `playlist_limit: 10`、`max_downloads_per_run: 2`，按 4.6 条/天的节奏会漏扫和积压，建议调整为：

- `playlist_limit`: 30～50（避免隔天调用漏视频）
- `max_downloads_per_run`: 8～10（日处理量覆盖新增）
- `format_selector`: 只做切片时可降至 720p；并增加「保留 N 天后清理原始视频、只留字幕和切片」的清理策略

## 六、验证结果

- **12 项自动化测试全部通过**：历史基线、去重、授权拦截、失败重试、中断恢复、补充下载；v2.0 签名、单文件与分片上传、合片、稿件提交、错误处理、命令行预检。
- 真实频道读取正常，识别 10 个现有视频并记录为基线；**未执行任何实际下载或投稿**。

## 七、尚未实现的部分

- 音频提取、`faster-whisper large-v3` 英文转写与术语表
- 按字幕块翻译并保留编号与时间码，输出 `en.srt` / `zh.srt` / `bilingual.ass`
- 候选切片生成、字幕压制、响度统一、封面生成
- 封面上传接口与原始视频保留期清理
