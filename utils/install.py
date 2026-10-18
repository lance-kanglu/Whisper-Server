"""
一键打包安装脚本：依次执行 build.py、drop.py，
最后在新窗口中运行桌面上的 Setup.cmd (不阻塞)。

本脚本位于 utils/ 子目录下，通过绝对路径引用同目录下的 build.py 与 drop.py。
"""

import importlib.util
import os
import sys
import tomllib
from pathlib import Path

# 项目根目录：utils/ 的上一级
PROJECT_ROOT = Path(__file__).resolve().parent.parent
# 脚本所在目录 (utils/)，用于定位 build.py 与 drop.py
SCRIPTS_DIR = Path(__file__).resolve().parent


def get_project_name() -> str:
    """从项目根目录的 pyproject.toml 读取项目名称。"""
    pyproject_path = PROJECT_ROOT / "pyproject.toml"
    if not pyproject_path.is_file():
        print(f"错误：未找到 {pyproject_path}", file=sys.stderr)
        sys.exit(1)

    with open(pyproject_path, "rb") as f:
        data = tomllib.load(f)

    try:
        return data["project"]["name"]
    except KeyError:
        print("错误：pyproject.toml 中缺少 [project].name 字段", file=sys.stderr)
        sys.exit(1)


def run_module(name: str):
    """直接导入 utils/ 下的目标脚本模块并调用 main()，共享同一 Python 进程和环境。"""
    print(f"\n{'='*60}")
    print(f"正在执行 {name} ……")
    print(f"{'='*60}")

    script_path = SCRIPTS_DIR / name
    if not script_path.is_file():
        print(f"错误：未找到 {script_path}", file=sys.stderr)
        sys.exit(1)

    module_name = name.replace(".py", "")
    spec = importlib.util.spec_from_file_location(module_name, script_path)
    mod = importlib.util.module_from_spec(spec)

    orig_cwd = Path.cwd()
    try:
        spec.loader.exec_module(mod)
        mod.main()
    except SystemExit as e:
        if e.code != 0:
            print(f"错误：{name} 执行失败，中止。", file=sys.stderr)
            sys.exit(1)
    finally:
        os.chdir(orig_cwd)

    print(f"{name} 执行完成。")


def main():
    # 1. 执行 build.py
    run_module("build.py")

    # 2. 执行 drop.py
    run_module("drop.py")

    # 3. 读取项目名称，定位桌面上的 Setup.cmd
    project_name = get_project_name()
    setup_cmd = Path.home() / "Desktop" / project_name / "Setup.cmd"

    if not setup_cmd.is_file():
        print(f"错误：未找到 {setup_cmd}", file=sys.stderr)
        sys.exit(1)

    # 4. 在新窗口中启动 Setup.cmd (不阻塞)
    print(f"\n正在新窗口中启动 {setup_cmd} ……")
    os.startfile(str(setup_cmd))
    print("安装程序已在新窗口中启动。\n")


if __name__ == "__main__":
    main()
