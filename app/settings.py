"""应用设置：多线程开关等，保存在项目根目录 settings.json。"""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path

from .paths import APP_DIR

ROOT = APP_DIR
DEFAULT_PATH = APP_DIR / "settings.json"


def _path() -> Path:
    env = os.environ.get("AUTOWATERMARK_SETTINGS")
    return Path(env) if env else DEFAULT_PATH


def default_thread_count() -> int:
    cpu = os.cpu_count() or 4
    return max(1, min(4, cpu))


@dataclass
class AppSettings:
    multithread: bool = True
    thread_count: int = field(default_factory=default_thread_count)
    overwrite: bool = False
    output_folder: str = "水印输出"
    image_quality: str = "high"

    @classmethod
    def load(cls) -> "AppSettings":
        path = _path()
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return cls()
        if not isinstance(data, dict):
            return cls()
        multithread = bool(data.get("multithread", True))
        try:
            count = int(data.get("thread_count", default_thread_count()))
        except (TypeError, ValueError):
            count = default_thread_count()
        count = max(1, min(16, count))
        overwrite = bool(data.get("overwrite", False))
        output_folder = str(data.get("output_folder", "水印输出")).strip() or "水印输出"
        quality = str(data.get("image_quality", "high")).strip().lower()
        if quality not in {"low", "medium", "high"}:
            quality = "high"
        return cls(
            multithread=multithread,
            thread_count=count,
            overwrite=overwrite,
            output_folder=output_folder,
            image_quality=quality,
        )

    def save(self) -> None:
        try:
            _path().write_text(
                json.dumps(asdict(self), ensure_ascii=False, indent=2), encoding="utf-8"
            )
        except OSError:
            pass
