# Whisper Server

本地共享的语音转文字（Speech-to-Text）HTTP 服务，基于 [faster-whisper](https://github.com/SYSTRAN/faster-whisper)（CTranslate2 加速，无需 PyTorch）。

设计目标：机器上多个应用都要做语音转文字时，**只加载一个 Whisper 模型、常驻内存**，所有应用通过 HTTP 调用这一个服务，不必各自打包 Whisper。

## 快速开始

在项目根目录执行（Linux / macOS / Windows 下命令一致）：

```bash
# 首次：安装依赖（Python 3.12+，推荐用 uv 管理虚拟环境）
uv sync

# 启动服务（默认模型 small，CPU 推理，int8 量化）
uv run whisper-server --model small --device cpu --compute-type int8

# 等日志出现 "Model 'small' ready." 后即可使用
```

启动后：

| 地址 | 说明 |
|---|---|
| `http://127.0.0.1:8000/` | 服务信息 |
| `http://127.0.0.1:8000/health` | 健康检查 |
| `http://127.0.0.1:8000/docs` | 交互式 API 文档（Swagger UI） |
| `POST http://127.0.0.1:8000/transcribe` | 转写接口 |

## 调用示例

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

### 转写请求参数（multipart/form-data）

| 字段 | 类型 | 默认值 | 说明 |
|---|---|---|---|
| `file` | 文件 | 必填 | wav / mp3 / m4a / flac / ogg / webm / mp4 等 |
| `language` | str | 自动检测 | 指定源语言，如 `zh`、`en`、`ja` |
| `task` | str | `transcribe` | `transcribe` 保留原语言；`translate` 翻译成英文 |
| `beam_size` | int | 服务端设置 | 解码束宽，越大越准越慢 |
| `vad_filter` | bool | 服务端设置 | 语音活动检测过滤静音 |
| `initial_prompt` | str | 空 | 上下文提示词（可放专业词汇、人名等） |
| `word_timestamps` | bool | `false` | 是否返回逐词时间戳 |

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

## 快速自测

仓库自带两个测试音频（Windows SAPI 合成，英文/中文各一段）：

```bash
curl -F "file=@test_audio.wav"    http://127.0.0.1:8000/transcribe   # 英文
curl -F "file=@test_audio_zh.wav" -F "language=zh" http://127.0.0.1:8000/transcribe   # 中文
```

## 命令行参数

```bash
uv run whisper-server --help
```

| 参数 | 默认值 | 说明 |
|---|---|---|
| `--host` | `127.0.0.1` | 绑定地址；`0.0.0.0` 允许局域网其他设备访问 |
| `--port` | `8000` | 监听端口 |
| `--model` | `small` | `tiny` / `base` / `small` / `medium` / `large-v3` / `distil-large-v3`、任意 HF repo id 或本地模型目录 |
| `--device` | `auto` | `auto` / `cpu` / `cuda` |
| `--device-index` | `0` | `--device cuda` 时指定 GPU 序号 |
| `--compute-type` | `auto` | `auto` / `int8` / `float16` / `float32` / `int8_float16` 等 |
| `--cpu-threads` | `0`（自动） | CPU 推理线程数 |
| `--language` | 自动检测 | 固定源语言，如 `zh`、`en` |
| `--beam-size` | `5` | 解码束宽 |
| `--no-vad` | `false` | 关闭 VAD 过滤 |
| `--model-dir DIR` | HF 缓存 | 模型存放目录（多台机器可共享） |
| `--offline` | `false` | 只用本地缓存模型，禁止联网下载 |

## 模型说明

- 模型在**首次使用**时自动从 Hugging Face 下载并缓存（默认 `~/.cache/huggingface`），之后离线可用（加 `--offline`）。
- 国内网络建议设置镜像后启动：`export HF_ENDPOINT=https://hf-mirror.com`（或 Windows：`set HF_ENDPOINT=https://hf-mirror.com`）。
- 查看本机已缓存模型：`curl http://127.0.0.1:8000/models`。
- 模型选择参考（体积/速度/准确率权衡）：
  - `tiny` / `base`：最快最省资源，中文效果一般
  - `small`：均衡选择（默认）
  - `medium`：更准，显存/内存占用高
  - `large-v3`：最准，最慢最重
  - `distil-large-v3`：接近 large 精度、速度约 6 倍

## GPU 加速（可选）

`--device auto` 会自动使用 CUDA。若机器装有 NVIDIA 驱动但未安装 CUDA 运行时
（启动/转写时报 `Library cublas64_12.dll is not found`），用 pip 包补齐运行库即可：

```bash
# 安装 CUDA 运行库（放入 gpu 依赖组）
uv add --group gpu nvidia-cublas-cu12 nvidia-cudnn-cu12

# 启动时服务会自动把这些 DLL 目录加入 PATH，无需手动设置
uv run whisper-server --device cuda --compute-type int8_float16
```

> 说明：`nvidia-cublas-cu12` / `nvidia-cudnn-cu12` 体积较大，放在 `gpu` 依赖组里，
> 基础 `uv sync` 不会安装；需要 GPU 时执行 `uv sync --group gpu` 或上面的 `uv add` 即可。
> 若后续不再需要，用 `uv remove --group gpu nvidia-cublas-cu12 nvidia-cudnn-cu12` 移除。

注意：GPU 加速要求 ctranslate2 预编译二进制支持你的显卡架构（新显卡如 Blackwell/RTX 50 系需较新版本），
不支持时会报错，退回 `--device cpu` 即可，不影响使用。

## 部署为系统服务（Linux systemd 示例）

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

## 常见问题

- **并发**：模型不是线程安全的，服务用锁串行化转写请求；并发请求会排队，适合个人/小团队场景。
  如需更高并发，可横向再起一个实例（不同端口、同一模型缓存）。
- **长时间音频**：上传会写临时文件再解码，无大小限制；超大音频转写耗时较长，客户端请设置足够长的超时。
- **格式支持**：音频解码由 PyAV（ffmpeg）完成，常见格式都支持，无需单独安装 ffmpeg。
