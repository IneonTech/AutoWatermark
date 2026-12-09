"""日期区间分配测试：每天分配固定张数，日期依次递增。"""

from __future__ import annotations

import os
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ROOT = Path(__file__).resolve().parent.parent
OUT = Path(__file__).resolve().parent / "output"
sys.path.insert(0, str(ROOT))
os.environ["AUTOWATERMARK_SETTINGS"] = str(OUT / "settings.json")

from PIL import Image, ImageDraw  # noqa: E402
from PySide6.QtCore import QDate  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from app import store  # noqa: E402
from app.settings import AppSettings  # noqa: E402
from app.ui.batch_page import BatchPage  # noqa: E402
from app.ui.style import apply_theme  # noqa: E402


def make_card(path: Path) -> None:
    img = Image.new("RGBA", (900, 360), (0, 0, 0, 0))
    ImageDraw.Draw(img).rounded_rectangle(
        [2, 2, 897, 357], radius=30, fill=(0, 0, 0, 160)
    )
    img.save(path)


def make_photo(path: Path) -> None:
    img = Image.new("RGB", (1000, 750), (60, 110, 150))
    draw = ImageDraw.Draw(img)
    draw.ellipse([300, 200, 700, 600], fill=(240, 240, 240))
    img.save(path, quality=90)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="interval_", dir=str(OUT)))
    src = work / "source"
    src.mkdir()
    for i in range(1, 7):
        path = src / f"{i:02d}.jpg"
        make_photo(path)
        ts = datetime(2026, 1, 1, 9, 0).timestamp()
        os.utime(path, (ts, ts))

    card = work / "card.png"
    make_card(card)
    s = store.Store(work / "templates")
    template, folder = s.create("区间模板", card)
    template.scale_ratio = 0.5
    template.time_format = "%Y年%m月%d日"
    s.save(template, folder)

    app = QApplication([])
    apply_theme(app)
    page = BatchPage(s)
    page.apply_settings(AppSettings(multithread=False, thread_count=1))

    page.source_dir = src
    page.dir_edit.setText(str(src))
    page._refresh_source()
    assert "6" in page.count_info.text(), page.count_info.text()

    page.interval_check.setChecked(True)
    app.processEvents()
    assert page.time_tabs.currentIndex() == 1

    page.interval_start_date.setDate(QDate(2026, 8, 1))
    page.interval_end_date.setDate(QDate(2026, 8, 3))
    page.interval_per_day.setValue(2)
    app.processEvents()
    assert "图片：6 张" in page.interval_total_label.text()
    assert "合计：6 张" in page.interval_edit_total_label.text(), (
        page.interval_edit_total_label.text()
    )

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
    assert page.worker is None, "日期区间任务未结束"
    assert result.get("errors") == "", result
    assert "成功 6 张" in result.get("summary", ""), result

    out_dirs = [
        p for p in src.iterdir() if p.is_dir() and p.name.startswith("水印输出_")
    ]
    assert len(out_dirs) == 1, out_dirs
    outputs = sorted(out_dirs[0].iterdir())
    assert len(outputs) == 6, outputs
    data = [p.read_bytes() for p in outputs]
    # 每 2 张使用同一个日期，不同日期结果不同
    assert data[0] == data[1]
    assert data[2] == data[3]
    assert data[4] == data[5]
    assert data[0] != data[2] != data[4] != data[0]

    print("日期区间模式 OK: 2026-08-01/02/03 各输出 2 张")
    page.close()
    app.quit()


if __name__ == "__main__":
    main()
