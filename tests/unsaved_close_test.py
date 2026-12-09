"""模板编辑器：未保存修改关闭时不应自动保存。"""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ROOT = Path(__file__).resolve().parent.parent
OUT = Path(__file__).resolve().parent / "output"
sys.path.insert(0, str(ROOT))

from PIL import Image, ImageDraw  # noqa: E402
from PySide6.QtCore import QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402

from app import store  # noqa: E402
from app.ui.style import apply_theme  # noqa: E402
from app.ui.template_dialog import TemplateEditorDialog  # noqa: E402


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="unsaved_", dir=str(OUT)))
    card = work / "card.png"
    img = Image.new("RGBA", (900, 360), (0, 0, 0, 0))
    ImageDraw.Draw(img).rounded_rectangle(
        [2, 2, 897, 357], radius=30, fill=(0, 0, 0, 160)
    )
    img.save(card)

    s = store.Store(work / "templates")
    template, folder = s.create("未保存模板", card)
    template.default_name = "原始名称"
    s.save(template, folder)

    app = QApplication([])
    apply_theme(app)

    # 修改后直接关闭：模拟用户选择「不保存」
    dialog = TemplateEditorDialog(s)
    dialog.show()
    app.processEvents()
    page = dialog.page
    assert not page.is_dirty()
    page.default_name_edit.setText("未保存名称")
    app.processEvents()
    assert page.is_dirty()

    state = {"tries": 0}

    def click_discard() -> None:
        state["tries"] += 1
        box = QApplication.activeModalWidget()
        if isinstance(box, QMessageBox):
            for button in box.buttons():
                if button.text() == "不保存":
                    button.click()
                    return
        if state["tries"] < 40:
            QTimer.singleShot(50, click_discard)
        elif isinstance(box, QMessageBox):
            box.reject()

    QTimer.singleShot(100, click_discard)
    dialog.close()
    app.processEvents()
    assert not dialog.isVisible(), "未保存提示框没有正确关闭"

    reloaded, _ = s.load("未保存模板")
    assert reloaded.default_name == "原始名称", reloaded.default_name

    # 显式保存后才写入磁盘
    dialog2 = TemplateEditorDialog(s)
    dialog2.show()
    app.processEvents()
    page2 = dialog2.page
    page2.default_name_edit.setText("已保存名称")
    assert page2.is_dirty()
    assert page2.save_current()
    assert not page2.is_dirty()
    dialog2.close()
    app.processEvents()

    reloaded2, _ = s.load("未保存模板")
    assert reloaded2.default_name == "已保存名称", reloaded2.default_name

    print("未保存关闭 OK：不保存退出不会写入模板")
    app.quit()


if __name__ == "__main__":
    main()
