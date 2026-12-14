"""模板编辑器：标尺、吸附、字段右键菜单与字段复制/剪切/粘贴。"""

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
from PySide6.QtCore import QPoint, QPointF, Qt  # noqa: E402
from PySide6.QtGui import QColor, QContextMenuEvent  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from app import models, store  # noqa: E402
from app.ui.canvas import WatermarkCanvas  # noqa: E402
from app.ui.dialogs import NewTemplateDialog  # noqa: E402
from app.ui.rulers import RULER_HEIGHT, RULER_WIDTH  # noqa: E402
from app.ui.style import apply_theme  # noqa: E402
from app.ui.template_page import TemplatePage  # noqa: E402


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="editor_", dir=str(OUT)))
    card = work / "card.png"
    img = Image.new("RGBA", (1200, 500), (20, 50, 90, 220))
    ImageDraw.Draw(img).rounded_rectangle(
        [2, 2, 1197, 497], radius=30, fill=(20, 50, 90, 220)
    )
    img.save(card)

    s = store.Store(work / "templates")
    template, folder = s.create("标尺模板", card)
    template.fields = [
        models.Field(
            role="text",
            text="可拖动文字",
            x=120,
            y=120,
            width=260,
            font_size=48,
            color="#FFFFFF",
        )
    ]
    s.save(template, folder)

    app = QApplication([])
    apply_theme(app)
    page = TemplatePage(s)
    page.resize(1250, 760)
    page.show()
    QTest.qWait(120)
    app.processEvents()

    assert page.canvas_area is not None
    assert page.canvas_area.h_ruler.height() == RULER_HEIGHT
    assert page.canvas_area.v_ruler.width() == RULER_WIDTH

    field = page.template.fields[0]
    item = page.canvas._items[field.id]
    scene_rect = page.canvas.scene().sceneRect()

    # 直接调用吸附：字段中心靠近画布中心时应吸到中心线
    width = item.boundingRect().width()
    height = item.boundingRect().height()
    near_center = QPointF(
        scene_rect.center().x() - width / 2 + 5,
        scene_rect.center().y() - height / 2 + 5,
    )
    snapped = page.canvas.snap_position(item, near_center)
    assert abs(snapped.x() - (scene_rect.center().x() - width / 2)) < 0.6
    assert abs(snapped.y() - (scene_rect.center().y() - height / 2)) < 0.6
    assert {axis for axis, _ in page.canvas._guides} == {"x", "y"}
    page.canvas.set_guides([])

    # 真实鼠标拖动：拖到画布中心，位置应吸附并显示辅助线
    page.canvas.select_field(field.id)
    app.processEvents()
    start_view = page.canvas.mapFromScene(
        item.mapToScene(item.boundingRect().center())
    )
    center_view = page.canvas.mapFromScene(scene_rect.center())
    QTest.mousePress(page.canvas.viewport(), Qt.LeftButton, Qt.NoModifier, start_view)
    QTest.mouseMove(page.canvas.viewport(), center_view, 30)
    app.processEvents()
    assert page.canvas._guides, "拖动到中心时没有显示吸附辅助线"
    assert abs(field.x + item.boundingRect().width() / 2 - scene_rect.center().x()) < 1
    QTest.mouseRelease(page.canvas.viewport(), Qt.LeftButton, Qt.NoModifier, center_view)
    app.processEvents()
    assert page.canvas._guides == [], "松开鼠标后辅助线应消失"

    # 从顶部标尺真实拖出一条水平参考线
    target_global = page.canvas.viewport().mapToGlobal(
        page.canvas.mapFromScene(QPointF(400, 300))
    )
    target_local = page.canvas_area.h_ruler.mapFromGlobal(target_global)
    QTest.mousePress(
        page.canvas_area.h_ruler,
        Qt.LeftButton,
        Qt.NoModifier,
        QPoint(120, 10),
    )
    QTest.mouseMove(page.canvas_area.h_ruler, target_local, 30)
    QTest.mouseRelease(
        page.canvas_area.h_ruler,
        Qt.LeftButton,
        Qt.NoModifier,
        target_local,
    )
    app.processEvents()
    assert any(abs(v - 300) < 1 for v in page.canvas._ruler_guides_y), (
        page.canvas._ruler_guides_y
    )
    page.canvas.remove_ruler_guide("y", 300)

    # 从标尺拖出的参考线：添加、吸附、命中与删除
    def scene_global(point: QPointF) -> QPoint:
        return page.canvas.viewport().mapToGlobal(
            page.canvas.mapFromScene(point)
        )

    page.canvas.begin_ruler_guide(True)  # 水平参考线
    page.canvas.update_ruler_guide_drag(
        scene_global(QPointF(scene_rect.center().x(), 320))
    )
    page.canvas.commit_ruler_guide()
    assert any(abs(v - 320) < 1 for v in page.canvas._ruler_guides_y)

    page.canvas.begin_ruler_guide(False)  # 垂直参考线
    page.canvas.update_ruler_guide_drag(
        scene_global(QPointF(700, scene_rect.center().y()))
    )
    page.canvas.commit_ruler_guide()
    assert any(abs(v - 700) < 1 for v in page.canvas._ruler_guides_x)
    assert any(abs(v - 700) < 1 for v in page.template.guide_x)

    # 控件可吸附到参考线
    snap_to_guide = page.canvas.snap_position(
        item,
        QPointF(695, 315),
    )
    assert abs(snap_to_guide.x() - 700) < 1, snap_to_guide
    assert abs(snap_to_guide.y() - 320) < 1, snap_to_guide
    page.canvas.set_guides([])

    # 参考线可命中并删除
    hit = page.canvas.ruler_guide_at(
        page.canvas.mapFromScene(QPointF(700, scene_rect.center().y()))
    )
    assert hit is not None and hit[0] == "x", hit
    page.canvas.remove_ruler_guide("x", 700)
    assert not any(abs(v - 700) < 1 for v in page.canvas._ruler_guides_x)

    # 参考线随模板保存
    assert page.save_current()
    reloaded, _ = s.load("标尺模板")
    assert any(abs(v - 320) < 1 for v in reloaded.guide_y), reloaded.guide_y
    assert not reloaded.guide_x

    # 右键信号：字段上发出字段菜单，空白处发出画布菜单
    canvas = WatermarkCanvas()
    canvas.resize(900, 620)
    canvas.load(template, folder)
    canvas.show()
    QTest.qWait(80)
    app.processEvents()
    field_events: list[str] = []
    canvas_events: list[QPoint] = []
    canvas.field_context_menu.connect(
        lambda field_id, _pos: field_events.append(field_id)
    )
    canvas.canvas_context_menu.connect(canvas_events.append)
    field_item = canvas._items[field.id]
    field_point = canvas.mapFromScene(
        field_item.mapToScene(field_item.boundingRect().center())
    )
    event = QContextMenuEvent(
        QContextMenuEvent.Mouse,
        field_point,
        canvas.mapToGlobal(field_point),
    )
    canvas.contextMenuEvent(event)
    assert field_events == [field.id], field_events
    empty_event = QContextMenuEvent(
        QContextMenuEvent.Mouse,
        QPoint(5, 5),
        canvas.mapToGlobal(QPoint(5, 5)),
    )
    canvas.contextMenuEvent(empty_event)
    assert len(canvas_events) == 1, canvas_events
    canvas.close()

    # 字段复制 / 粘贴 / 剪切 / 再次粘贴
    count = len(page.template.fields)
    page._copy_field(field.id)
    assert page._field_clipboard is not None
    page._paste_field()
    app.processEvents()
    assert len(page.template.fields) == count + 1
    pasted = page.template.fields[-1]
    assert pasted.id != field.id
    assert pasted.text == field.text
    page._cut_field(pasted.id)
    app.processEvents()
    assert len(page.template.fields) == count
    page._paste_field()
    app.processEvents()
    assert len(page.template.fields) == count + 1

    # 两个字段时，移动后一个字段应显示与上一个字段的距离
    page._add_field("name")
    app.processEvents()
    second = page.current_field
    assert second is not None and len(page.template.fields) >= 2
    second_item = page.canvas._items[second.id]
    page.canvas.update_measure(second_item)
    assert page.canvas._measure is not None
    page.canvas.clear_measure()
    assert page.canvas._measure is None

    # 画布字段方向键微调：1px / Shift 10px
    page.center_tabs.setCurrentIndex(0)
    page.canvas.select_field(field.id)
    page.canvas.setFocus()
    x_before = field.x
    QTest.keyClick(page.canvas, Qt.Key_Right)
    app.processEvents()
    assert field.x == x_before + 1, (field.x, x_before)
    QTest.keyClick(page.canvas, Qt.Key_Right, Qt.ShiftModifier)
    app.processEvents()
    assert field.x == x_before + 11, (field.x, x_before)

    # 照片预览：四角缩放 + 方向键微调
    page.center_tabs.setCurrentIndex(1)
    preview = page.photo_preview
    preview.render_now()
    app.processEvents()
    assert preview._card_box is not None
    corners = preview._corner_points()
    assert set(corners) == {
        "top-left",
        "top-right",
        "bottom-left",
        "bottom-right",
    }
    old_scale = page.template.scale_ratio
    corner = corners["bottom-right"].toPoint()
    QTest.mousePress(preview.label, Qt.LeftButton, Qt.NoModifier, corner)
    assert preview._resizing, "没有进入四角缩放"
    QTest.mouseMove(
        preview.label, QPoint(corner.x() + 25, corner.y() + 15), 30
    )
    app.processEvents()
    assert page.template.scale_ratio > old_scale, (
        page.template.scale_ratio,
        old_scale,
    )
    assert abs(page.scale_spin.value() - page.template.scale_ratio) < 0.02
    QTest.mouseRelease(
        preview.label,
        Qt.LeftButton,
        Qt.NoModifier,
        QPoint(corner.x() + 25, corner.y() + 15),
    )
    app.processEvents()
    assert not preview._resizing

    preview.setFocus()
    old_box_x = preview._card_box.x()
    QTest.keyClick(preview, Qt.Key_Left)
    app.processEvents()
    assert preview._card_box.x() < old_box_x
    assert page.template.position_mode == "anchor"

    # 自动缩放开关：关闭后使用固定像素宽度；重新开启时以当前预览大小为基准
    assert preview.auto_size_check.isChecked()
    assert page.scale_spin.isEnabled()
    auto_width = preview._card_box.width()
    preview.auto_size_check.setChecked(False)
    app.processEvents()
    assert not page.template.auto_size
    assert page.template.fixed_width > 0
    assert not page.scale_spin.isEnabled()
    preview.auto_size_check.setChecked(True)
    app.processEvents()
    assert page.template.auto_size
    assert page.scale_spin.isEnabled()
    assert abs(
        page.template.scale_ratio
        - auto_width / preview._photo_size[0]
    ) < 0.02
    assert abs(preview._card_box.width() - auto_width) < 3

    # 新建模板：自定义颜色/尺寸/透明度生成底版
    new_dialog = NewTemplateDialog("纯色底版")
    new_dialog.custom_check.setChecked(True)
    assert new_dialog.custom_mode
    assert not new_dialog._custom_container.isHidden()
    assert new_dialog._file_container.isHidden()
    new_dialog.color = QColor(18, 52, 86, 255)
    new_dialog.opacity_slider.setValue(50)
    assert new_dialog.color.alpha() in (127, 128)
    assert "50% 透明" in new_dialog.opacity_value.text()
    new_dialog.width_spin.setValue(800)
    new_dialog.height_spin.setValue(320)
    custom_image = new_dialog.make_card_image()
    assert custom_image.size == (800, 320)
    assert custom_image.getpixel((400, 160))[3] == new_dialog.color.alpha()
    assert custom_image.getpixel((0, 0))[3] == 0
    custom_store = store.Store(work / "custom_templates")
    custom_template, custom_folder = custom_store.create_image(
        "纯色底版", custom_image
    )
    assert custom_template.name == "纯色底版"
    with Image.open(custom_folder / "card.png") as saved_card:
        assert saved_card.size == (800, 320)
    new_dialog.close()

    page.grab().save(str(OUT / "editor_features.png"))
    print(
        "编辑功能 OK：标尺、参考线、吸附、距离、右键菜单、"
        "四角缩放、方向键微调、自定义底版"
    )
    page.close()
    app.quit()


if __name__ == "__main__":
    main()
