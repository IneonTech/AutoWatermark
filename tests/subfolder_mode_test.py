"""子文件夹模式测试：文件夹名作为时间，输出保留子文件夹结构。"""

from __future__ import annotations

import os
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ROOT = Path(__file__).resolve().parent.parent
OUT = Path(__file__).resolve().parent / "output"
sys.path.insert(0, str(ROOT))
os.environ["AUTOWATERMARK_SETTINGS"] = str(OUT / "settings.json")

from PIL import Image, ImageDraw  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from app import store  # noqa: E402
from app.settings import AppSettings  # noqa: E402
from app.ui.batch_page import BatchPage  # noqa: E402
from app.ui.style import apply_theme  # noqa: E402


def make_card(path: Path) -> None:
    img = Image.new("RGBA", (900, 360), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.rounded_rectangle([2, 2, 897, 357], radius=30, fill=(0, 0, 0, 160))
    img.save(path)


def make_photo(path: Path) -> None:
    img = Image.new("RGB", (1000, 750), (60, 110, 150))
    draw = ImageDraw.Draw(img)
    draw.ellipse([300, 200, 700, 600], fill=(240, 240, 240))
    img.save(path, quality=90)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="submode_", dir=str(OUT)))
    src = work / "source"
    for folder_name in ("2026-01-01", "2026-01-02"):
        folder = src / folder_name
        folder.mkdir(parents=True)
        make_photo(folder / "photo.jpg")

    card = work / "card.png"
    make_card(card)
    templates = work / "templates"
    s = store.Store(templates)
    template, folder = s.create("子目录模板", card)
    template.scale_ratio = 0.5
    template.time_format = "%Y年%m月%d日"
    s.save(template, folder)

    app = QApplication([])
    apply_theme(app)
    page = BatchPage(s)
    page.apply_settings(AppSettings(multithread=True, thread_count=2))

    page.source_dir = src
    page.mode_sub.setChecked(True)  # 触发模式切换和扫描
    app.processEvents()

    assert page.mode == "subfolders"
    assert page._subfolder_count == 2, page._subfolder_count
    assert len(page.images) == 2, page.images
    assert page._auto_times == ["2026-01-01", "2026-01-02"], page._auto_times
    assert "子文件夹 2" in page.count_info.text(), page.count_info.text()
    assert not page.time_edit.isEnabled(), "子文件夹模式下时间编辑应禁用"
    assert not page.btn_import.isEnabled(), "子文件夹模式下导入应禁用"

    result: dict = {}

    def fake_done(summary: str, errors: str) -> None:
        result["summary"] = summary
        result["errors"] = errors
        page._set_running(False)

    page._on_done = fake_done
    page._start()

    deadline = time.time() + 60
    while time.time() < deadline:
        app.processEvents()
        if page.worker is None:
            break
        time.sleep(0.05)
    assert page.worker is None, "子文件夹批量任务未结束"
    assert result.get("errors") == "", result
    assert "成功 2 张" in result.get("summary", ""), result

    out_dirs = [
        p for p in src.iterdir() if p.is_dir() and p.name.startswith("水印输出_")
    ]
    assert len(out_dirs) == 1, out_dirs
    out = out_dirs[0]
    f1 = out / "2026-01-01" / "photo.jpg"
    f2 = out / "2026-01-02" / "photo.jpg"
    assert f1.is_file() and f2.is_file(), list(out.rglob("*"))
    assert not (out / "photo.jpg").exists(), "不应输出成扁平结构"
    assert f1.read_bytes() != f2.read_bytes(), "不同日期的水印结果应不同"

    print(f"子文件夹模式 OK: {out} -> 2026-01-01/photo.jpg, 2026-01-02/photo.jpg")
    page.close()
    app.quit()


if __name__ == "__main__":
    main()
