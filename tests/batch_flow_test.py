"""端到端批量流程测试（offscreen）：3 张图 + 3 行时间 -> 输出文件夹。"""

from __future__ import annotations

import os
import shutil
import sys
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ROOT = Path(__file__).resolve().parent.parent
OUT = Path(__file__).resolve().parent / "output"
sys.path.insert(0, str(ROOT))
os.environ["AUTOWATERMARK_TEMPLATES"] = str(OUT / "flow_templates")
os.environ["AUTOWATERMARK_SETTINGS"] = str(OUT / "settings.json")

from PIL import Image, ImageDraw  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from app import store  # noqa: E402
from app.settings import AppSettings  # noqa: E402
from app.ui.batch_page import BatchPage, list_images  # noqa: E402
from app.ui.style import apply_theme  # noqa: E402


def make_card(path: Path) -> None:
    img = Image.new("RGBA", (900, 360), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.rounded_rectangle([2, 2, 897, 357], radius=30, fill=(0, 0, 0, 160))
    img.save(path)


def make_photo(path: Path, color) -> None:
    img = Image.new("RGB", (1000, 750), color)
    draw = ImageDraw.Draw(img)
    draw.ellipse([300, 200, 700, 600], fill=(240, 240, 240))
    img.save(path, quality=90)


def main() -> None:
    src = OUT / "batch_src"
    if src.exists():
        shutil.rmtree(src)
    src.mkdir(parents=True)
    for name, color in [
        ("1.jpg", (40, 90, 140)),
        ("2.jpg", (140, 90, 40)),
        ("10.jpg", (40, 140, 90)),
    ]:
        make_photo(src / name, color)

    card = OUT / "flow_card.png"
    make_card(card)
    templates_root = OUT / "flow_templates"
    if templates_root.exists():
        shutil.rmtree(templates_root)
    s = store.Store(templates_root)
    template, folder = s.create("流程模板", card)
    template.default_name = "李四"
    template.default_remark = "巡检"
    template.scale_ratio = 0.5
    s.save(template, folder)

    app = QApplication([])
    apply_theme(app)
    page = BatchPage(s)
    page.apply_settings(
        AppSettings(multithread=True, thread_count=3, image_quality="low")
    )
    page.source_dir = src
    page.images = list_images(src)
    assert [p.name for p in page.images] == ["1.jpg", "2.jpg", "10.jpg"], page.images

    page.dir_edit.setText(str(src))
    page.time_edit.setPlainText(
        "2026-12-08 10:00\n2026-12-08 10:01\n2026年12月8日 10:02"
    )
    assert page.time_line_count_label.text() == "当前输入：3 行", (
        page.time_line_count_label.text()
    )

    result: dict = {}

    def fake_done(summary: str, errors: str) -> None:
        result["summary"] = summary
        result["errors"] = errors
        page._set_running(False)

    page._on_done = fake_done  # 跳过模态对话框
    page._start()
    assert page._last_out_dir is not None

    deadline = time.time() + 60
    while time.time() < deadline:
        app.processEvents()
        if page.worker is None:
            break
        time.sleep(0.05)
    assert page.worker is None, "批量任务未在 60 秒内结束"

    assert result.get("errors") == "", result
    assert "成功 3 张" in result.get("summary", ""), result

    out_dirs = [p for p in src.iterdir() if p.is_dir() and p.name.startswith("水印输出_")]
    assert len(out_dirs) == 1, out_dirs
    outputs = sorted(p.name for p in out_dirs[0].iterdir())
    assert outputs == ["1.jpg", "10.jpg", "2.jpg"], outputs

    for name in outputs:
        with Image.open(out_dirs[0] / name) as im:
            assert im.size == (1000, 750), (name, im.size)

    page.resize(1200, 820)
    page.show()
    app.processEvents()
    page.grab().save(str(OUT / "batch_progress.png"))

    print(f"批量流程 OK: {out_dirs[0]} -> {outputs}")
    page.close()
    app.quit()


if __name__ == "__main__":
    main()
