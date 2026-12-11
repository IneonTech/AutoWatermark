"""界面冒烟测试（offscreen）：批量首页、模板编辑窗口、照片预览拖动、字体样式。"""

from __future__ import annotations

import os
import shutil
import sys
import time
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ROOT = Path(__file__).resolve().parent.parent
OUT = Path(__file__).resolve().parent / "output"
OUT.mkdir(parents=True, exist_ok=True)
sys.path.insert(0, str(ROOT))
os.environ["AUTOWATERMARK_TEMPLATES"] = str(OUT / "ui_templates")
os.environ["AUTOWATERMARK_SETTINGS"] = str(OUT / "settings.json")

from PIL import Image, ImageDraw  # noqa: E402
from PySide6.QtCore import QBuffer, QIODevice, QPoint, Qt  # noqa: E402
from PySide6.QtGui import QFont  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import (  # noqa: E402
    QApplication,
    QDialogButtonBox,
    QInputDialog,
)

from app import store  # noqa: E402
from app.settings import AppSettings  # noqa: E402
from app.ui.about_dialog import AboutDialog  # noqa: E402
from app.ui.main_window import MainWindow  # noqa: E402
from app.ui.settings_dialog import SettingsDialog  # noqa: E402
from app.ui.style import apply_theme  # noqa: E402
from app.ui.template_dialog import TemplateEditorDialog  # noqa: E402
from app.ui.template_info_dialog import TemplateInfoDialog  # noqa: E402
from app.version import WINDOW_TITLE  # noqa: E402


def make_card(path: Path) -> None:
    img = Image.new("RGBA", (1200, 500), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.rounded_rectangle(
        [2, 2, 1197, 497], radius=40, fill=(20, 30, 40, 170), outline=(255, 255, 255, 200), width=4
    )
    draw.rectangle([40, 40, 240, 54], fill=(255, 210, 60, 255))
    img.save(path)


def pixmap_signature(pix) -> bytes:
    if pix is None or pix.isNull():
        return b""
    buffer = QBuffer()
    buffer.open(QIODevice.WriteOnly)
    pix.save(buffer, "PNG")
    return bytes(buffer.data())


def wait_for(condition, timeout: float = 5.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        QApplication.processEvents()
        if condition():
            return True
        time.sleep(0.03)
    return False


def main() -> None:
    card = OUT / "ui_card.png"
    make_card(card)

    templates_root = OUT / "ui_templates"
    shutil.rmtree(templates_root, ignore_errors=True)

    app = QApplication([])
    apply_theme(app)

    # 空模板目录也要能启动，且第一个界面是批量处理
    empty_window = MainWindow()
    empty_window.move(-5000, -5000)
    empty_window.show()
    app.processEvents()
    assert empty_window.batch_page.template_combo.count() == 0
    assert WINDOW_TITLE in empty_window.windowTitle()
    empty_window.close()
    app.processEvents()

    # 准备模板
    s = store.Store(templates_root)
    template, folder = s.create("示例模板", card)
    template.default_name = "张三"
    template.default_remark = "现场巡检"
    s.save(template, folder)

    window = MainWindow()
    window.resize(780, 880)
    window.move(-5000, -5000)
    window.show()
    app.processEvents()
    assert window.batch_page.template_combo.count() == 1
    assert window.batch_page.mode_label.text().startswith("当前线程：")
    assert window.batch_page.mode_title.text() == "模式："
    assert window.batch_page.btn_template_info.text() == "模板信息"
    assert [a.text() for a in window.menuBar().actions()][:2] == [
        "菜单",
        "模板编辑器",
    ]
    info_template, info_folder = s.load("示例模板")
    info_dialog = TemplateInfoDialog(info_template, info_folder, window)
    assert info_dialog.time_format_value.text() == info_template.time_format
    assert info_dialog.anchor_value.text() == "右下角"
    assert "1200 × 500" in info_dialog.card_size_value.text()
    info_dialog.close()
    window.grab().save(str(OUT / "ui_batch.png"))  # 首页：批量处理

    # 模板编辑窗口
    dialog = TemplateEditorDialog(s, window)
    dialog.resize(1400, 900)
    dialog.move(-5000, -5000)
    dialog.show()
    app.processEvents()
    page = dialog.page
    assert page.template is not None
    assert page.btn_export.isEnabled()
    assert page.btn_import.isEnabled()
    assert page.list.item(0).icon() is not None
    assert not page.list.item(0).icon().isNull(), "模板列表缺少缩略图"
    assert page.list.contextMenuPolicy() == Qt.CustomContextMenu
    dialog.grab().save(str(OUT / "ui_template.png"))

    # 加字段并改字体、字号、颜色
    page._add_field("text")
    app.processEvents()
    field = page.current_field
    assert field is not None
    if page.font_combo.count():
        assert page.font_combo.count() > 20, "字体下拉框应包含全部系统字体"

    page.font_combo.setCurrentFont(QFont("Arial"))
    if page.font_combo.count():
        assert field.font_family == "Arial", field.font_family
    assert field.font_file == "", field.font_file

    # 双击文字直接编辑，并支持多行（回车换行）
    with patch.object(
        QInputDialog,
        "getMultiLineText",
        return_value=("第一行\n第二行", True),
    ):
        page._on_field_double_clicked(field.id)
    app.processEvents()
    assert field.text == "第一行\n第二行", field.text
    assert page.canvas._items[field.id].toPlainText() == "第一行\n第二行"
    page.text_edit.setPlainText("多行\n文字")
    page._apply_field()
    assert field.text == "多行\n文字", field.text

    page.size_spin.setValue(60)
    assert field.font_size == 60, field.font_size
    page.color_value = "#FF3300"
    page._update_color_button()
    page._apply_field()
    assert field.color == "#FF3300", field.color
    page.save_current()
    QTest.mouseClick(page.btn_save, Qt.LeftButton)
    app.processEvents()
    assert "已保存" in dialog.statusBar().currentMessage(), dialog.statusBar().currentMessage()
    dialog.grab().save(str(OUT / "ui_field.png"))

    # 拖动右下角小方块伸缩文字区域
    page.canvas.select_field(field.id)
    app.processEvents()
    item = page.canvas._items[field.id]
    start_width = field.width
    handle_scene = item.mapToScene(item._handle_rect().center())
    handle_view = page.canvas.mapFromScene(handle_scene)
    QTest.mousePress(page.canvas.viewport(), Qt.LeftButton, Qt.NoModifier, handle_view)
    QTest.mouseMove(
        page.canvas.viewport(), QPoint(handle_view.x() + 80, handle_view.y()), 20
    )
    app.processEvents()
    QTest.mouseRelease(
        page.canvas.viewport(),
        Qt.LeftButton,
        Qt.NoModifier,
        QPoint(handle_view.x() + 80, handle_view.y()),
    )
    app.processEvents()
    assert field.width != start_width, (field.width, start_width)
    assert page.width_spin.value() == field.width

    # 复制 / 粘贴按钮
    page.text_edit.setPlainText("测试文字")
    page._copy_text()
    page.text_edit.clear()
    page._paste_text()
    assert page.text_edit.toPlainText() == "测试文字"

    # 自由位置状态下，锚点/边距仍然可编辑，编辑后自动切回锚点定位
    page.template.position_mode = "free"
    page._update_position_widgets()
    assert page.anchor_combo.isEnabled(), "自由位置时锚点不应被禁用"
    assert page.margin_x_spin.isEnabled()
    assert page.margin_y_spin.isEnabled()
    page.margin_x_spin.setValue(min(0.4, page.margin_x_spin.value() + 0.01))
    assert page.template.position_mode == "anchor"

    # 照片预览 + 真实鼠标事件拖动水印（在照片任意位置按下都能拖）
    page.center_tabs.setCurrentIndex(1)
    preview = page.photo_preview
    assert wait_for(lambda: preview._card_box is not None), "照片预览未渲染"
    assert preview.label.pixmap() is not None and not preview.label.pixmap().isNull()

    rect = preview.label.image_rect()
    press = QPoint(int(rect.x() + 20), int(rect.y() + 20))
    before_pix = pixmap_signature(preview.label.pixmap())
    QTest.mousePress(preview.label, Qt.LeftButton, Qt.NoModifier, press)
    assert preview._dragging, "鼠标按下后没有进入拖动状态"
    target = QPoint(press.x() + 50, press.y() + 40)
    QTest.mouseMove(preview.label, target, 20)
    app.processEvents()
    assert page.template.position_mode == "free"
    assert page.btn_reset_anchor.isEnabled()
    QTest.mouseRelease(preview.label, Qt.LeftButton, Qt.NoModifier, target)
    app.processEvents()
    assert pixmap_signature(preview.label.pixmap()) != before_pix, (
        "拖动后预览图片没有刷新"
    )
    assert page.template.position_mode == "anchor", "拖动结束后应锁定到锚点"
    assert not page.btn_reset_anchor.isEnabled()
    assert page.anchor_combo.isEnabled()

    page._reset_anchor()
    assert page.template.position_mode == "anchor"
    assert page.anchor_combo.isEnabled()

    # 兜底：事件落在滚动区视口而不是图片标签上，也要能拖动
    assert wait_for(lambda: preview._card_box is not None)
    rect = preview.label.image_rect()
    label_pt = QPoint(int(rect.x() + 25), int(rect.y() + 25))
    viewport_pt = preview.label.mapTo(preview.scroll.viewport(), label_pt)
    QTest.mousePress(
        preview.scroll.viewport(), Qt.LeftButton, Qt.NoModifier, viewport_pt
    )
    assert preview._dragging, "事件落在视口时没有进入拖动状态"
    QTest.mouseMove(
        preview.scroll.viewport(),
        QPoint(viewport_pt.x() + 30, viewport_pt.y() + 20),
        20,
    )
    app.processEvents()
    assert page.template.position_mode == "free"
    QTest.mouseRelease(
        preview.scroll.viewport(),
        Qt.LeftButton,
        Qt.NoModifier,
        QPoint(viewport_pt.x() + 30, viewport_pt.y() + 20),
    )
    app.processEvents()

    # 恢复锚点后改边距，预览应立即更新
    page._reset_anchor()
    before_box = preview._card_box
    before_pix = pixmap_signature(preview.label.pixmap())
    page.margin_x_spin.setValue(min(0.4, page.margin_x_spin.value() + 0.01))
    app.processEvents()
    assert page.template.position_mode == "anchor"
    assert preview._card_box != before_box, "修改边距后预览没有立即更新"
    assert pixmap_signature(preview.label.pixmap()) != before_pix, (
        "修改边距后预览图片没有刷新"
    )

    # 方向微调按钮（拖动不可用时的备用手段），图片内容必须刷新，并锁定到锚点
    page._reset_anchor()
    before_pos = (page.template.pos_x, page.template.pos_y)
    before_pix = pixmap_signature(preview.label.pixmap())
    preview.nudge(-0.01, 0)
    assert page.template.position_mode == "anchor"
    assert (page.template.pos_x, page.template.pos_y) != before_pos
    assert pixmap_signature(preview.label.pixmap()) != before_pix, (
        "微调后预览图片没有刷新"
    )
    page._reset_anchor()

    dialog.grab().save(str(OUT / "ui_preview.png"))
    assert dialog.buttons.button(QDialogButtonBox.Close) is not None

    # 设置持久化与设置对话框
    saved = AppSettings(
        multithread=False,
        thread_count=2,
        overwrite=True,
        output_folder="我的输出",
        image_quality="low",
    )
    saved.save()
    loaded = AppSettings.load()
    assert loaded.multithread is False and loaded.thread_count == 2, loaded
    assert loaded.overwrite is True and loaded.output_folder == "我的输出", loaded
    assert loaded.image_quality == "low", loaded
    settings_dialog = SettingsDialog(
        AppSettings(
            multithread=True,
            thread_count=6,
            overwrite=True,
            output_folder="自定义输出",
            image_quality="medium",
        )
    )
    result = settings_dialog.result_settings()
    assert result.thread_count == 6
    assert result.overwrite is True and result.output_folder == "自定义输出"
    assert result.image_quality == "medium", result
    assert settings_dialog.thread_info.parentWidget().title() == "线程"
    settings_dialog.show()
    app.processEvents()
    settings_dialog.grab().save(str(OUT / "ui_settings.png"))
    settings_dialog.close()
    settings_dialog.deleteLater()

    about = AboutDialog(s.root, dialog)
    about.show()
    app.processEvents()
    about.grab().save(str(OUT / "ui_about.png"))
    assert about.width() > 300
    assert about.creator_label.text() == "项目创作者：Spoon"
    assert "项目地址" in about.project_link.text()
    assert "https://github.com/IneonTech/AutoWatermark" in about.project_link.text()
    assert about.project_link.openExternalLinks()
    assert about.update_button.text() == "检测更新"
    assert AboutDialog._version_tuple("v1.0.1") > AboutDialog._version_tuple("1.0.0")
    assert AboutDialog._version_tuple("1.0.0") == AboutDialog._version_tuple("v1.0.0")
    about.close()

    assert len(page.template.fields) == 4
    assert page.is_dirty()
    page.save_current()
    assert not page.is_dirty()

    # 模板列表「再制」与缩略图
    count_before = page.list.count()
    page._duplicate_template()
    app.processEvents()
    assert page.list.count() == count_before + 1
    assert page.template.name.endswith("_副本"), page.template.name
    assert not page.list.currentItem().icon().isNull()

    # 重命名后列表与当前模板同步
    with patch.object(
        QInputDialog, "getText", return_value=("重命名后的模板", True)
    ):
        page._rename_template(page.template.name)
    app.processEvents()
    assert page.template.name == "重命名后的模板"
    assert page.list.currentItem().text() == "重命名后的模板"

    dialog.buttons.button(QDialogButtonBox.Close).click()
    app.processEvents()
    assert not dialog.isVisible(), "模板编辑窗口关闭失败"
    window.close()
    app.quit()

    print(f"UI OK -> {OUT / 'ui_template.png'}, {OUT / 'ui_batch.png'}, {OUT / 'ui_preview.png'}")


if __name__ == "__main__":
    main()
