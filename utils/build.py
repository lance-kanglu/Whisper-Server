"""
编译脚本：使用 Nuitka 将 main.py 编译为 Windows 独立可执行文件，产物为
dist/main.dist/Whisper-Server.exe。服务器程序带控制台窗口，用于显示
uvicorn 访问日志与模型加载进度。

本脚本位于 utils/ 子目录下，会自动切换到项目根目录执行，因此
对 pyproject.toml、dist/ 等路径的引用均以项目根目录为基准。
"""

import importlib.util
import os
import shutil
import subprocess
import sys
from pathlib import Path

# 项目根目录：utils/ 的上一级
PROJECT_ROOT = Path(__file__).resolve().parent.parent

# 编译产物可执行文件名称（Nuitka 默认按入口脚本输出 main.exe，编译后重命名）
EXE_NAME = "Whisper-Server.exe"


def _copy_cuda_dlls(out_dir: Path) -> None:
    """复制 CUDA 运行库到输出目录。

    faster-whisper 依赖的 CTranslate2 运行时按名字查找 cublas/cudnn/nvrtc
    库（见 whisper_server/server.py 的 _ensure_nvidia_dlls_on_path）。Nuitka
    不打包 nvidia 命名空间包，且 .dll 属被忽略后缀，需手动复制。

    实测 Nuitka standalone 产物中 sysconfig.get_paths()["purelib"] 解析为
    <dist>/Lib/site-packages，因此目标结构与运行时查找路径完全一致。
    """
    spec = importlib.util.find_spec("nvidia")
    if not spec or not spec.submodule_search_locations:
        print(
            "警告：未找到 nvidia 包（CUDA 运行库），跳过复制。\n"
            "      如需 CUDA 支持，请先安装 gpu 依赖组：uv sync --group gpu",
            file=sys.stderr,
        )
        return
    nvidia_dir = Path(list(spec.submodule_search_locations)[0])

    for pkg in ("cublas", "cudnn", "cuda_nvrtc"):
        src = nvidia_dir / pkg / "bin"
        dst = out_dir / "Lib" / "site-packages" / "nvidia" / pkg / "bin"
        if not src.is_dir():
            print(f"警告：未找到 {src}，跳过。", file=sys.stderr)
            continue
        dst.mkdir(parents=True, exist_ok=True)
        for dll in src.glob("*.dll"):
            shutil.copy2(dll, dst / dll.name)
            print(f"已复制 {dll.name} -> {dst}")

    # ctranslate2 自带 cudnn64_9.dll：Nuitka 只把 ctranslate2.dll 放到 dist
    # 根目录，同目录的 cudnn64_9.dll 会漏掉，一并补到 dist 根目录
    # （Windows 按名加载 DLL 时，exe 所在目录在搜索路径内）。
    ct_spec = importlib.util.find_spec("ctranslate2")
    if ct_spec and ct_spec.origin:
        cudnn = Path(ct_spec.origin).parent / "cudnn64_9.dll"
        if cudnn.is_file():
            shutil.copy2(cudnn, out_dir / "cudnn64_9.dll")
            print(f"已复制 cudnn64_9.dll -> {out_dir}")


def main():
    # 切换到项目根目录，保证后续相对路径正确
    os.chdir(PROJECT_ROOT)

    # 确保 Nuitka 已安装（pyproject.toml 已声明依赖，uv sync 后可用）
    try:
        import nuitka  # noqa: F401
    except ImportError:
        print(
            "错误：请先安装 Nuitka：uv sync（pyproject.toml 已声明 nuitka>=4.1.3）",
            file=sys.stderr,
        )
        sys.exit(1)

    # 预检 CUDA 运行库（可选）：编译很耗时，提前确认产物是否将包含 CUDA 支持
    nvidia_spec = importlib.util.find_spec("nvidia")
    if nvidia_spec and nvidia_spec.submodule_search_locations:
        print("已找到 nvidia 包（CUDA 运行库），编译后将自动复制相关 DLL。")
    else:
        print("提示：未找到 nvidia 包，将编译为仅 CPU 版本。", file=sys.stderr)
        print("      如需 CUDA 支持：uv sync --group gpu 后重新编译。", file=sys.stderr)

    # 清理旧的构建输出
    dist_dir = Path("dist")
    if dist_dir.exists():
        shutil.rmtree(dist_dir)

    # Nuitka 编译
    cmd = [
        sys.executable, "-m", "nuitka",
        "--standalone",
        # 服务器程序需要控制台显示日志（旧参数 --windows-disable-console 已弃用；
        # force 保证无论从命令行还是双击启动都能看到日志）
        "--windows-console-mode=force",
        "--output-dir=dist",
        "--disable-ccache",
        "--follow-imports",
        "--remove-output",
        # faster-whisper 的 silero VAD 模型（faster_whisper/assets/silero_vad_v6.onnx）
        # 是运行时数据文件，Nuitka 默认不打包，漏了转写时会报
        # "ONNXRuntimeError NO_SUCHFILE ... silero_vad_v6.onnx"。
        "--include-package-data=faster_whisper",
        # PyAV 的 .pyd 通过 cython.cimports 动态导入 av.utils，
        # Nuitka 静态分析检测不到，需要显式包含（否则运行时报
        # "No module named 'av.utils'"）。
        "--include-module=av.utils",
        # 版本号由 importlib.metadata 从 pyproject.toml 读出 (见
        # whisper_server/__init__.py)，standalone 产物不带 .dist-info，于是
        # 运行时退回读产物根目录的 pyproject.toml —— 连同它一起打包，
        # 免得 exe 里 --version 输出 "0.0.0"。
        # 不用 --include-distribution-metadata: 本项目是 editable 安装，
        # dist-info 里没有 top_level.txt，Nuitka 会把它推导成 "Whisper-Server"，
        # 与实际模块名 whisper_server 对不上而直接 FATAL。
        "--include-data-files=pyproject.toml=pyproject.toml",
        "main.py",
    ]

    print("正在编译，请稍候……")
    result = subprocess.run(cmd)

    if result.returncode != 0:
        sys.exit(1)

    # 定位输出目录
    out_dir = dist_dir / "main.dist"
    if not out_dir.is_dir():
        print("错误：未找到输出目录", file=sys.stderr)
        sys.exit(1)

    # 重命名可执行文件为项目名，便于命令行直接调用
    exe_src = out_dir / "main.exe"
    exe_dst = out_dir / EXE_NAME
    if exe_src.is_file():
        os.replace(exe_src, exe_dst)
        print(f"已重命名 {exe_src.name} -> {exe_dst.name}")
    else:
        print(f"警告：未找到 {exe_src}，跳过重命名。", file=sys.stderr)

    # 复制 CUDA 运行库（Nuitka 不打包 nvidia 命名空间包的 .dll）
    _copy_cuda_dlls(out_dir)

    print(f"\n打包完成！可执行文件位于：{exe_dst}")
    print("运行 Whisper-Server.exe --help 可查看全部启动参数。")


if __name__ == "__main__":
    main()
