"""调用本机 Calibre 的 KFX Output 插件。"""

import shutil
import subprocess
from pathlib import Path


def run_kfx_output(source: Path, target: Path) -> None:
    """保留插件的实时输出，便于定位 Kindle Previewer 的转换错误。"""
    executable = shutil.which("calibre-debug")
    if not executable:
        raise RuntimeError("未找到 calibre-debug，请安装 Calibre 并检查 PATH。")

    command = [executable, "-r", "KFX Output", "--", str(source), str(target)]
    result = subprocess.run(command)
    if result.returncode:
        raise RuntimeError(f"KFX Output 退出码为 {result.returncode}，请查看上方插件日志。")
    if not target.is_file() or target.stat().st_size == 0:
        raise RuntimeError("插件没有生成有效文件，请检查 KFX Output 和 Kindle Previewer。")
