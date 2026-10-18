"""
打包分发脚本：进入 dist/main.dist 目录，将产物压缩为 Setup.7z，
再调用 Gen-InstallScript3.exe 生成安装脚本 Setup.ps1 与启动层 Setup.cmd，
最后将 Setup.7z、Setup.ps1、Setup.cmd 三件一起移动到桌面上的项目文件夹。

本脚本位于 utils/ 子目录下，会自动切换到项目根目录执行。
"""

import os
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

# 项目根目录：utils/ 的上一级
PROJECT_ROOT = Path(__file__).resolve().parent.parent


def get_project_name() -> str:
    """从 pyproject.toml 读取项目名称。"""
    pyproject_path = Path("pyproject.toml")
    if not pyproject_path.is_file():
        print("错误：未找到 pyproject.toml", file=sys.stderr)
        sys.exit(1)

    with open(pyproject_path, "rb") as f:
        data = tomllib.load(f)

    try:
        return data["project"]["name"]
    except KeyError:
        print("错误：pyproject.toml 中缺少 [project].name 字段", file=sys.stderr)
        sys.exit(1)


def find_exe(name: str) -> Path:
    """在 PATH 中查找可执行文件，未找到则报错退出。"""
    found = shutil.which(name)
    if found is None:
        print(f"错误：未在 PATH 中找到 {name}", file=sys.stderr)
        sys.exit(1)
    return Path(found).resolve()


def main():
    # 切换到项目根目录，保证后续相对路径正确
    os.chdir(PROJECT_ROOT)

    # 1. 检查 dist/main.dist 目录 (需先运行 utils/build.py 编译)
    dist_dir = Path("dist") / "main.dist"
    if not dist_dir.is_dir():
        print(f"错误：目录不存在 {dist_dir} (请先运行 utils/build.py)", file=sys.stderr)
        sys.exit(1)

    # 2. 读取项目名称
    project_name = get_project_name()
    print(f"项目名称：{project_name}")

    # 3. 检查所需工具 (Gen-InstallScript3 源码见 gen_install_script_3 项目)。
    #    v3 只需 7za.exe 或完整版 7-Zip 之一，不再强制 7za.exe 在 PATH。
    seven_zip = find_exe("7za.exe")
    gen_installscript = find_exe("Gen-InstallScript3.exe")
    print(f"7za.exe：{seven_zip}")
    print(f"Gen-InstallScript3.exe：{gen_installscript}")

    # 4. 进入 dist/main.dist 工作目录
    os.chdir(dist_dir)
    print(f"工作目录：{Path.cwd()}")

    # 5. 执行 7za 压缩
    print("\n>>> 正在压缩 Setup.7z ……")
    result = subprocess.run(
        [
            str(seven_zip),
            "a",
            "-t7z",
            "-mx5",
            "Setup.7z",
            "*",
        ],
    )
    if result.returncode != 0:
        print("错误：7za 压缩失败", file=sys.stderr)
        sys.exit(1)
    print("压缩完成。")

    # 6. 执行 Gen-InstallScript3 生成安装脚本。
    #    programs-notop 预设：安装到 %LocalAppData%\Programs\<项目名>，
    #    并把该目录加入用户 PATH (-psd)，方便在任意终端直接运行
    #    Whisper-Server.exe；压缩包最外层是散文件而非单一文件夹，故用 notop。
    #    -uzp "*" 直接通配全部文件 (v3 起通配符就是 * 与 ?，v2 的 # 占位符已移除)。
    print("\n>>> 正在生成安装脚本 ……")
    result = subprocess.run(
        [
            str(gen_installscript),
            "programs-notop",
            "-zf",
            ".\\Setup.7z",
            "-uzp",
            "*",
            "-pf",
            project_name,
            "-psd",
            project_name,
        ],
    )
    if result.returncode != 0:
        print("错误：Gen-InstallScript3 执行失败", file=sys.stderr)
        sys.exit(1)
    print("安装脚本生成完成。")

    # 7. 验证产物文件存在 (v3 产物是两件：安装脚本本体与启动层，缺一不可)
    setup_files = [Path("Setup.7z"), Path("Setup.ps1"), Path("Setup.cmd")]
    for setup_file in setup_files:
        if not setup_file.is_file():
            print(f"错误：未找到 {setup_file}", file=sys.stderr)
            sys.exit(1)

    # 8. 准备桌面上的目标文件夹
    desktop_dir = Path.home() / "Desktop" / project_name
    if desktop_dir.exists():
        print(f"目标文件夹已存在，正在删除：{desktop_dir}")
        shutil.rmtree(desktop_dir)
    desktop_dir.mkdir(parents=True, exist_ok=True)
    print(f"目标文件夹：{desktop_dir}")

    # 9. 移动文件到桌面文件夹 (三件一起，Setup.cmd 靠 %~dpn0.ps1 定位同名的 .ps1)
    for setup_file in setup_files:
        shutil.move(str(setup_file), str(desktop_dir / setup_file.name))
        print(f"已移动 {setup_file.name} -> {desktop_dir / setup_file.name}")

    print("\n全部完成！")


if __name__ == "__main__":
    main()
