"""运行时路径：区分程序资源目录和可写的用户数据目录。"""

from __future__ import annotations

import sys
from pathlib import Path


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def app_dir() -> Path:
    """可写数据目录：开发时是项目根目录，打包后是 exe 所在目录。"""
    if is_frozen():
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def resource_dir() -> Path:
    """只读程序资源目录：打包后指向 PyInstaller 的 _internal。"""
    if is_frozen():
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
    return app_dir()


APP_DIR = app_dir()
RESOURCE_DIR = resource_dir()
