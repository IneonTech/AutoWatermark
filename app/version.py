"""程序名称、版本号与资源路径。"""

from pathlib import Path

from .paths import APP_DIR, RESOURCE_DIR

APP_NAME = "AutoWatermark"
VERSION = "1.0.1"
WINDOW_TITLE = f"{APP_NAME} v{VERSION}"

ROOT_DIR = APP_DIR
LOGO_PATH = RESOURCE_DIR / "logo.png"
