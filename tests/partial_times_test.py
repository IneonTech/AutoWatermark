"""时间行数不足时，只处理输入的行数。"""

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


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="partial_", dir=str(OUT)))
    src = work / "source"
    src.mkdir()
    for i in range(1, 6):
        Image.new("RGB", (1000, 750), (60, 110, 150)).save(
            src / f"{i:02d}.jpg", quality=90
        )

    card = work / "card.png"
    img = Image.new("RGBA", (900, 360), (0, 0, 0, 0))
    ImageDraw.Draw(img).rounded_rectangle(
        [2, 2, 897, 357], radius=30, fill=(0, 0, 0, 160)
    )
    img.save(card)

    s = store.Store(work / "templates")
    template, folder = s.create("行数模板", card)
    template.time_format = "%Y年%m月%d日"
    s.save(template, folder)

    app = QApplication([])
    apply_theme(app)
    page = BatchPage(s)
    page.apply_settings(AppSettings(multithread=False, thread_count=1))
    page.source_dir = src
    page.dir_edit.setText(str(src))
    page._refresh_source()
    page.time_edit.setPlainText("2026-01-01\n2026-01-02")
    assert page.time_line_count_label.text() == "当前输入：2 行"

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
    assert page.worker is None
    assert result.get("errors") == "", result
    assert "成功 2 张" in result.get("summary", ""), result

    out_dirs = [
        p for p in src.iterdir() if p.is_dir() and p.name.startswith("水印输出_")
    ]
    assert len(out_dirs) == 1, out_dirs
    outputs = sorted(p.name for p in out_dirs[0].iterdir())
    assert outputs == ["01.jpg", "02.jpg"], outputs

    print("行数限制 OK: 5 张图片、2 行时间 -> 只输出 2 张")
    page.close()
    app.quit()


if __name__ == "__main__":
    main()
