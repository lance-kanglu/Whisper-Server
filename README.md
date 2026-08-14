# Whisper Server

本地共享的语音转文字 (Speech-to-Text) HTTP 服务，基于 [faster-whisper](https://github.com/SYSTRAN/faster-whisper) (CTranslate2 加速，无需 PyTorch)：**只加载一个 Whisper 模型并常驻内存，机器上的多个应用通过 HTTP 共用**，各自不必打包 Whisper。提供命令行 (CLI) 与 HTTP API 两种使用方式，支持 Windows / Linux / macOS。

> 当前版本：**v1** (版本号以 `pyproject.toml` 为准)

## 部署流程

### 依赖说明

| 程序 | 版本 | 说明 |
| --- | :-: | --- |
| Python | ≥3.12 | 源代码解释器 |
| uv | — | Python 依赖管理工具 |
| Nuitka | ≥4.1.3 | 编译为独立可执行文件 (仅打包用) |
| 7za.exe | — | 压缩 Setup.7z (仅打包用) |
| gen-installscript2.exe | — | 生成安装脚本 Setup.cmd (仅打包用) |

具体 Python 依赖请查阅 `./pyproject.toml`；GPU 加速另需 `gpu` 依赖组 (见 [GPU 加速](#gpu-加速-可选))。

### 具体步骤

**方式一：源码运行 (跨平台)**

```bash
# 1. 克隆项目到本地
git clone <仓库地址>
cd Whisper-Server

# 2. 安装依赖
uv sync

# 3. 启动服务 (默认模型 small；CPU 推理，int8 量化)
uv run whisper-server --model small --device cpu --compute-type int8
```

部署验证：新开命令提示符输入 `uv run whisper-server --version`，返回如下即部署成功：

```
whisper-server 1.0.0
```

启动日志出现 `Model 'small' ready.` 即模型加载完成，可以开始转写。

**方式二：Windows 打包安装**

```bash
# 1. 安装依赖
uv sync

# 2. 一键编译 + 打包 + 启动安装
uv run python utils/install.py
```

流程说明：`utils/build.py` 用 Nuitka 编译为独立可执行文件；`utils/drop.py` 压缩为 `Setup.7z` 并调用 gen-installscript2 生成 `Setup.cmd`，两者放到桌面 `Whisper-Server/` 文件夹；执行 `Setup.cmd` 安装到 `%LocalAppData%\Programs\Whisper-Server\` 并把该目录加入用户 PATH。

部署验证：新开命令提示符输入 `Whisper-Server.exe --version`，返回如下即部署成功：

```
whisper-server 1.0.0
```

> **提示：** 编译产物默认仅 CPU；需要 CUDA 支持时先 `uv sync --group gpu` 再运行 `utils/install.py`，build.py 会自动把 CUDA 运行库 DLL 复制进产物。打包依赖 `7za.exe` 与 `gen-installscript2.exe` 需在 PATH 中。
> **提示：** 若只想编译不安装，可分别执行 `uv run python utils/build.py` (产物位于 `dist/main.dist/`) 与 `uv run python utils/drop.py` (生成安装包)。

### 部署为系统服务 (Linux systemd)

```ini
# /etc/systemd/system/whisper-server.service
[Unit]
Description=Whisper Server (faster-whisper)
After=network.target

[Service]
Type=simple
WorkingDirectory=/opt/whisper-server
ExecStart=/opt/whisper-server/.venv/bin/whisper-server --host 0.0.0.0 --port 8000 --model small --device cuda
Restart=on-failure

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now whisper-server
```

## 使用说明

启动服务后即可通过 HTTP 调用转写接口 (默认监听 `127.0.0.1:8000`)。

### 启动服务

```bash
# 源码方式 (自动选择设备，有 GPU 用 CUDA，否则 CPU)
uv run whisper-server --model small --device auto --port 8000

# 打包安装后 (PATH 已自动加入)
Whisper-Server.exe --model small --device auto --port 8000
```

### HTTP 接口

| 地址 | 说明 |
| --- | --- |
| `http://127.0.0.1:8000/` | 服务信息 (模型、设备、版本) |
| `http://127.0.0.1:8000/health` | 健康检查 |
| `http://127.0.0.1:8000/models` | 已配置模型与本地缓存模型列表 |
| `http://127.0.0.1:8000/docs` | 交互式 API 文档 (Swagger UI) |
| `POST http://127.0.0.1:8000/transcribe` | 转写接口 |

### 转写请求参数 (multipart/form-data)

```bash
# 最简单：上传音频，自动检测语言
curl -F "file=@audio.mp3" http://127.0.0.1:8000/transcribe

# 常用参数
curl -F "file=@meeting.m4a" \
     -F "language=zh" \
     -F "task=transcribe" \
     -F "beam_size=5" \
     -F "word_timestamps=true" \
     http://127.0.0.1:8000/transcribe
```

| 字段 | 类型 | 默认值 | 说明 |
| --- | :-: | :-: | --- |
| `file` | 文件 | 必填 | wav / mp3 / m4a / flac / ogg / webm / mp4 等 |
| `language` | str | 自动检测 | 指定源语言，如 `zh`、`en`、`ja` |
| `task` | str | `transcribe` | `transcribe` 保留原语言；`translate` 翻译成英文 |
| `beam_size` | int | 服务端设置 | 解码束宽，越大越准越慢 |
| `vad_filter` | bool | 服务端设置 | 语音活动检测过滤静音 |
| `initial_prompt` | str | 空 | 上下文提示词 (可放专业词汇、人名等) |
| `word_timestamps` | bool | `false` | 是否返回逐词时间戳 |

响应 JSON：

```json
{
  "text": "大家好，今天会议的主题是……",
  "language": "zh",
  "language_probability": 0.993,
  "duration": 12.34,
  "segments": [
    { "id": 1, "start": 0.0, "end": 4.2, "text": "大家好，今天会议的主题是……" }
  ]
}
```

### Python 客户端示例

```python
import requests

resp = requests.post(
    "http://127.0.0.1:8000/transcribe",
    files={"file": open("audio.mp3", "rb")},
    data={"language": "zh", "word_timestamps": "true"},
    timeout=300,
)
result = resp.json()
print(result["text"])
```

### 快速自测

仓库自带两个测试音频 (Windows SAPI 合成，英文/中文各一段)：

```bash
curl -F "file=@test_audio.wav"    http://127.0.0.1:8000/transcribe   # 英文
curl -F "file=@test_audio_zh.wav" -F "language=zh" http://127.0.0.1:8000/transcribe   # 中文
```

### 命令行参数

```bash
uv run whisper-server --help
```

| 参数 | 默认值 | 说明 |
| --- | :-: | --- |
| `--host` | `127.0.0.1` | 绑定地址；`0.0.0.0` 允许局域网其他设备访问 |
| `--port` | `8000` | 监听端口 |
| `--log-level` | `info` | 日志级别：`debug` / `info` / `warning` / `error` |
| `--model` | `small` | `tiny` / `base` / `small` / `medium` / `large-v3` / `distil-large-v3`、任意 HF repo id 或本地模型目录 |
| `--device` | `auto` | `auto` / `cpu` / `cuda` |
| `--device-index` | `0` | `--device cuda` 时指定 GPU 序号 |
| `--compute-type` | `auto` | `auto` / `int8` / `float16` / `float32` / `int8_float16` 等 |
| `--cpu-threads` | `0` (自动) | CPU 推理线程数 |
| `--num-workers` | `1` | 并行解码 worker 数 |
| `--model-dir DIR` | HF 缓存 | 模型存放目录 (多台机器可共享) |
| `--offline` | `false` | 只用本地缓存模型，禁止联网下载 |
| `--language` | 自动检测 | 固定源语言，如 `zh`、`en` |
| `--beam-size` | `5` | 解码束宽 |
| `--no-vad` | `false` | 关闭 VAD 过滤 |
| `--version` | — | 显示版本号 |

### 模型说明

- 模型在**首次使用**时自动从 Hugging Face 下载并缓存 (默认 `~/.cache/huggingface`)，之后可加 `--offline` 离线启动。
- 国内网络建议设置镜像后启动：`export HF_ENDPOINT=https://hf-mirror.com` (或 Windows：`set HF_ENDPOINT=https://hf-mirror.com`)。
- 查看本机已缓存模型：`curl http://127.0.0.1:8000/models`。
- 模型选择参考 (体积/速度/准确率权衡)：
  - `tiny` / `base`：最快最省资源，中文效果一般
  - `small`：均衡选择 (默认)
  - `medium`：更准，显存/内存占用高
  - `large-v3`：最准，最慢最重
  - `distil-large-v3`：接近 large 精度、速度约 6 倍

### GPU 加速 (可选)

`--device auto` 会自动使用 CUDA。若机器装有 NVIDIA 驱动但未安装 CUDA 运行时 (启动/转写时报 `Library cublas64_12.dll is not found`)，用 pip 包补齐运行库即可：

```bash
# 安装 CUDA 运行库 (放入 gpu 依赖组)
uv add --group gpu nvidia-cublas-cu12 nvidia-cudnn-cu12

# 启动时服务会自动把这些 DLL 目录加入 PATH，无需手动设置
uv run whisper-server --device cuda --compute-type int8_float16
```

> 说明：`nvidia-cublas-cu12` / `nvidia-cudnn-cu12` 体积较大，放在 `gpu` 依赖组里，基础 `uv sync` 不会安装；需要 GPU 时执行 `uv sync --group gpu` 或上面的 `uv add` 即可。若后续不再需要，用 `uv remove --group gpu nvidia-cublas-cu12 nvidia-cudnn-cu12` 移除。

> 注意：GPU 加速要求 ctranslate2 预编译二进制支持你的显卡架构 (新显卡如 Blackwell/RTX 50 系需较新版本)，不支持时会报错，退回 `--device cpu` 即可，不影响使用。

## 常见问题

- **GPU 报 `cublas64_12.dll is not found`**：机器有 NVIDIA 驱动但缺 CUDA 运行时 DLL，安装 `gpu` 依赖组即可 (见 [GPU 加速](#gpu-加速-可选))；服务启动时会自动把这些 DLL 目录加入 PATH。
- **并发**：模型不是线程安全的，服务用锁串行化转写请求；并发请求会排队，适合个人/小团队场景。如需更高并发，可横向再起一个实例 (不同端口、同一模型缓存)。
- **长时间音频**：上传会写临时文件再解码，无大小限制；超大音频转写耗时较长，客户端请设置足够长的超时。
- **格式支持**：音频解码由 PyAV (ffmpeg) 完成，常见格式都支持，无需单独安装 ffmpeg。
- **服务运行中 `uv add` / `uv sync` 报文件占用**：正在运行的服务锁住了 console script 的 exe (Windows)，先停掉服务再改依赖。

## 更新说明

### v1

第一个正式版本。支持中英文转写、逐词时间戳、GPU 加速与 Windows 打包安装。
