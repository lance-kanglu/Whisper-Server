"""命令行界面 (argparse): 启动共享的 faster-whisper HTTP 服务。

用法示例:

    whisper-server --model small --device cpu --compute-type int8
    whisper-server --host 0.0.0.0 --port 8000 --language zh

帮助、报错与退出码: 中文帮助按显示宽度折行 (CJK 记 2 列), 错误以红色写到
stderr; 退出码 启动失败 1、用法错误 (未知选项或取值非法) 2, --help /
--version / 无参数运行均为 0。
"""

from __future__ import annotations

import argparse
import logging
import re
from pathlib import Path
import sys
from typing import Any, NoReturn, Sequence

from . import DISPLAY_NAME, DISPLAY_VERSION
from . import console
from .helptext import HELP_HELP, HELP_VERSION, Option, format_help

PROGRAM_NAME = "whisper-server"

DESCRIPTION = (
    "本地共享的语音转文字 (STT) HTTP 服务，基于 faster-whisper (CTranslate2 加速)："
    "只加载一个 Whisper 模型并常驻内存，供本机或局域网内的多个应用通过 HTTP 共用。"
)

#: 选项规格表: 同时驱动 argparse 解析与帮助渲染, 是选项文案的唯一来源
_OPTIONS: tuple[Option, ...] = (
    Option("--version", HELP_VERSION, short="-v", action="version"),
    Option("--help", HELP_HELP, short="-h", action="help"),
    Option(
        "--host",
        "绑定地址；填 0.0.0.0 允许局域网内的其他设备访问",
        group="服务",
        default="127.0.0.1",
    ),
    Option("--port", "监听端口", group="服务", default=8000),
    Option(
        "--log-level",
        "日志级别：debug / info / warning / error",
        group="服务",
        default="info",
    ),
    Option(
        "--model",
        "Whisper 模型：tiny / base / small / medium / large-v3 / distil-large-v3、"
        "任意 Hugging Face 仓库名或本地模型目录",
        group="模型",
        default="small",
    ),
    Option(
        "--device",
        "推理设备：auto 自动选择 (有 NVIDIA GPU 时用 cuda) / cpu / cuda",
        group="模型",
        default="auto",
    ),
    Option(
        "--device-index",
        "multi-GPU 环境下选择第几块 GPU；仅 --device cuda 时有意义",
        group="模型",
        default=0,
    ),
    Option(
        "--compute-type",
        "计算精度：auto / int8 / int8_float16 / float16 / float32 等",
        group="模型",
        default="auto",
    ),
    Option(
        "--cpu-threads",
        "CPU 推理线程数；0 表示由 faster-whisper 自行决定",
        group="模型",
        default=0,
    ),
    Option(
        "--num-workers",
        "并行解码 worker 数；每个 worker 各占一份内存",
        group="模型",
        default=1,
    ),
    Option(
        "--model-dir",
        "模型缓存目录；省略则用 Hugging Face 默认缓存 (~/.cache/huggingface)，"
        "多台机器可指向同一目录共享模型",
        group="模型",
    ),
    Option("--offline", "只用本地已缓存的模型，不联网下载", group="模型", action="store_true"),
    Option(
        "--language",
        "固定源语言，如 zh / en / ja；省略则每次都自动检测",
        group="转写默认值",
    ),
    Option("--beam-size", "解码束宽，越大越准也越慢", group="转写默认值", default=5),
    Option(
        "--no-vad",
        "关闭语音活动检测 (VAD) 过滤，静音段也交给模型",
        group="转写默认值",
        action="store_true",
    ),
)

_LOG_LEVELS = ("debug", "info", "warning", "error")
_DEVICES = ("auto", "cpu", "cuda")

#: argparse 的英文报错 -> 项目风格的中文报错
_UNRECOGNIZED = re.compile(r"unrecognized arguments: (.+)")
_MISSING_VALUE = re.compile(r"argument (.+?): expected one argument")


class UsageError(Exception):
    """选项取值不合法；由 main() 统一转成中文报错与退出码 2。"""


def _option_text(value: Any, option: str) -> str:
    """校验取值选项非空。"""
    text = str(value).strip()
    if text:
        return text
    raise UsageError(f"选项 {option} 不能为空")


def _option_int(value: Any, option: str, *, minimum: int, maximum: int | None = None) -> int:
    """把选项值转成整数；非数字或越界时抛 UsageError。"""
    text = str(value).strip()
    try:
        number = int(text, 10)
    except ValueError:
        raise UsageError(f"选项 {option} 取值有误，应为整数 (收到 {text})") from None
    if number < minimum or (maximum is not None and number > maximum):
        if maximum is not None:
            expect = f"{minimum} 到 {maximum} 之间的整数"
        else:
            expect = f"不小于 {minimum} 的整数"
        raise UsageError(f"选项 {option} 取值有误，应为 {expect} (收到 {text})")
    return number


def _option_choice(value: Any, option: str, choices: Sequence[str]) -> str:
    """校验枚举型选项 (不区分大小写)；非法时抛 UsageError。"""
    text = str(value).strip()
    if text.lower() in choices:
        return text.lower()
    raise UsageError(f"选项 {option} 取值有误，应为 {' / '.join(choices)} 之一 (收到 {text})")


class _VersionAction(argparse.Action):
    """`-v / --version`: argparse 自带的 version 动作会绕过 console, 这里自己写。"""

    def __call__(
        self,
        parser: argparse.ArgumentParser,
        namespace: argparse.Namespace,
        values: Any,
        option_string: str | None = None,
    ) -> NoReturn:
        console.println(f"{DISPLAY_NAME} {DISPLAY_VERSION}")
        raise SystemExit(0)


class _Parser(argparse.ArgumentParser):
    """帮助与报错都按项目风格渲染的解析器 (参数解析仍交给 argparse)。"""

    def __init__(self, *, about: str, options: Sequence[Option], **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self._about = about
        self._options = tuple(options)

    def format_help(self) -> str:
        return format_help(self.prog or PROGRAM_NAME, self._about, self._options)

    def print_help(self, file: Any = None) -> None:
        # 绕过 argparse 的 file 参数, 统一走 console (Windows 中文控制台)
        console.println(self.format_help())

    def error(self, message: str) -> NoReturn:
        console.error(_translate_error(self.prog or PROGRAM_NAME, message))
        raise SystemExit(2)


def _translate_error(program: str, message: str) -> str:
    """把 argparse 的英文报错换成项目风格的中文报错。"""
    hint = f"运行 {program} --help 查看帮助"
    if match := _UNRECOGNIZED.fullmatch(message):
        # argparse 会把剩下的参数一次列全, 这里只报第一个 (与手写解析器的观感一致)
        token = match.group(1).split()[0]
        if token.startswith("-"):
            return f"没有 {token} 这个选项！{hint}"
        return f"多了 {token} 这个参数！{hint}"
    if match := _MISSING_VALUE.fullmatch(message):
        return f"选项 {match.group(1)} 后面缺少参数值！{hint}"
    return f"{message}！{hint}"


def _build_parser(program: str) -> argparse.ArgumentParser:
    """由选项表构建解析器: 帮助渲染与参数解析共用同一份定义。"""
    parser = _Parser(
        prog=program,
        about=DESCRIPTION,
        options=_OPTIONS,
        add_help=False,
        allow_abbrev=False,
    )
    for option in _OPTIONS:
        if option.action == "help":
            parser.add_argument(*option.names(), action="help", help=HELP_HELP)
            continue
        kwargs: dict[str, Any] = {"dest": option.dest, "help": option.help}
        if option.action == "version":
            kwargs["action"] = _VersionAction
            kwargs["nargs"] = 0
            kwargs["default"] = argparse.SUPPRESS
        else:
            kwargs["action"] = option.action
            kwargs["default"] = option.default
        parser.add_argument(*option.names(), **kwargs)
    return parser


class _ConsoleHandler(logging.Handler):
    """把日志记录交给 console: ERROR 起走 stderr 并标红, WARNING 走 stdout 并标黄。"""

    _COLORS = {
        logging.WARNING: "\x1b[33m",
        logging.ERROR: "\x1b[31m",
        logging.CRITICAL: "\x1b[31m",
    }

    def emit(self, record: logging.LogRecord) -> None:
        try:
            message = self.format(record)
        except Exception:
            self.handleError(record)
            return
        if record.levelno >= logging.ERROR:
            console.error(message)
            return
        color = self._COLORS.get(record.levelno, "")
        console.println(f"{color}{message}\x1b[0m" if color else message)


def _setup_logging(level: str) -> None:
    """统一日志出口: 根日志器挂 console 处理器, uvicorn 与应用日志都冒泡到它。"""
    handler = _ConsoleHandler()
    handler.setFormatter(
        logging.Formatter("%(asctime)s %(levelname)s %(message)s", datefmt="%H:%M:%S")
    )
    root = logging.getLogger()
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(level.upper())
    # uvicorn 以 log_config=None 启动, 这里替它把处理器接上 (保留它自己的级别设置)
    for name in ("whisper_server", "uvicorn", "uvicorn.error", "uvicorn.access", "uvicorn.asgi"):
        logger = logging.getLogger(name)
        logger.handlers.clear()
        logger.propagate = True


def _print_banner(host: str, port: int, model: str, device: str, compute_type: str) -> None:
    """启动前打印摘要, 把监听地址、模型与接口文档一次交代清楚。"""
    shared = host in ("0.0.0.0", "::")
    shown = "127.0.0.1" if shared else host
    address = f"http://{shown}:{port}"
    scope = "局域网内可访问" if shared else "仅本机可访问"
    console.println(f"{DISPLAY_NAME} {DISPLAY_VERSION}")
    console.println(f"  监听地址：{address} ({scope})")
    console.println(f"  模型：{model} (device={device}, compute_type={compute_type})")
    console.println(f"  接口文档：{address}/docs")


def _run_serve(args: argparse.Namespace) -> int:
    """启动 HTTP 服务: 正常退出与 Ctrl+C 返回 0, 启动失败返回 1。"""
    # 取值校验放在处理器里, 不放 argparse 的 type= / choices: 好让 -h 在任意位置都能先出帮助
    host = _option_text(args.host, "--host")
    port = _option_int(args.port, "--port", minimum=1, maximum=65535)
    log_level = _option_choice(args.log_level, "--log-level", _LOG_LEVELS)
    model = _option_text(args.model, "--model")
    device = _option_choice(args.device, "--device", _DEVICES)
    device_index = _option_int(args.device_index, "--device-index", minimum=0)
    compute_type = args.compute_type or "auto"
    cpu_threads = _option_int(args.cpu_threads, "--cpu-threads", minimum=0)
    num_workers = _option_int(args.num_workers, "--num-workers", minimum=1)
    beam_size = _option_int(args.beam_size, "--beam-size", minimum=1)

    import uvicorn

    from .server import ServiceConfig, create_app, load_transcriber

    _setup_logging(log_level)
    config = ServiceConfig(
        model=model,
        device=device,
        device_index=device_index,
        compute_type=compute_type,
        cpu_threads=cpu_threads,
        num_workers=num_workers,
        download_root=args.model_dir or None,
        local_files_only=bool(args.offline),
        language=args.language or None,
        beam_size=beam_size,
        vad_filter=not args.no_vad,
    )
    # 先把模型装进内存: 失败时给一句中文报错, 而不是 uvicorn 启动阶段的堆栈
    try:
        transcriber = load_transcriber(config)
    except KeyboardInterrupt:
        console.println("已取消。")
        return 0
    except Exception as exc:
        console.error(
            f"模型加载失败：{exc}\n"
            "  请检查 --model / --device / --compute-type 的取值；"
            "离线环境请加 --offline 并确认模型已缓存。"
        )
        return 1

    _print_banner(host, port, model, device, compute_type)
    server = uvicorn.Server(
        uvicorn.Config(
            create_app(config, transcriber),
            host=host,
            port=port,
            log_level=log_level,
            log_config=None,
        )
    )
    try:
        server.run()
    except KeyboardInterrupt:
        # 优雅停机后 uvicorn 会把捕获到的信号重抛一次 (Ctrl+C)
        pass
    except SystemExit:
        # uvicorn 在端口被占用等启动失败时以 SystemExit(3) 收场
        pass
    if not server.started:
        console.error(
            f"服务未能启动，请检查上方日志 (常见原因：端口 {port} 已被占用、绑定地址无效)。"
        )
        return 1
    console.println("服务已停止。")
    return 0


def _program_name() -> str:
    """展示用程序名: 取可执行文件名并去掉 .exe 后缀。"""
    raw = Path(sys.argv[0]).name if sys.argv and sys.argv[0] else ""
    if raw.lower().endswith(".exe"):
        raw = raw[:-4]
    # `python -m whisper_server` 下 sys.argv[0] 是 __main__.py, 换回正式名字
    if not raw or Path(raw).stem == "__main__":
        return PROGRAM_NAME
    return raw


def main(argv: Sequence[str] | None = None) -> int:
    """CLI 入口: 无参数运行打印帮助并返回 0。"""
    console.init()
    program = _program_name()
    args = list(sys.argv[1:] if argv is None else argv)
    if not args:
        console.println(format_help(program, DESCRIPTION, _OPTIONS))
        return 0

    parser = _build_parser(program)
    try:
        namespace = parser.parse_args(args)
    except SystemExit as exc:
        # argparse 的 help / version / error 动作都以 SystemExit 收场: -h 与 -v 为 0, 用法错误为 2
        return exc.code if isinstance(exc.code, int) else 2

    try:
        return _run_serve(namespace)
    except UsageError as exc:
        console.error(f"{exc}！运行 {program} --help 查看帮助")
        return 2


if __name__ == "__main__":
    sys.exit(main())
