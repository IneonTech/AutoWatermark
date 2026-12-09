"""模板编辑画布：卡片底图 + 可拖拽文本字段。"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QLineF, QPoint, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontDatabase,
    QFontMetrics,
    QPainter,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import (
    QApplication,
    QGraphicsItem,
    QGraphicsPixmapItem,
    QGraphicsScene,
    QGraphicsTextItem,
    QGraphicsView,
    QMenu,
)

from .. import fonts, models

_QT_FONT_CACHE: dict[str, str | None] = {}
_CJK_QT_FAMILY: str | None = None
_CJK_QT_READY = False


def qt_family_for_file(path: Path) -> str | None:
    """把字体文件注册进 Qt，返回 Qt 能用的字体族名。"""
    key = str(path)
    if key in _QT_FONT_CACHE:
        return _QT_FONT_CACHE[key]
    family = None
    font_id = QFontDatabase.addApplicationFont(key)
    if font_id >= 0:
        families = QFontDatabase.applicationFontFamilies(font_id)
        if families:
            family = families[0]
    _QT_FONT_CACHE[key] = family
    return family


def cjk_qt_family() -> str | None:
    """找一个 Qt 可用的中文字体族名。"""
    global _CJK_QT_FAMILY, _CJK_QT_READY
    if not _CJK_QT_READY:
        families = set(QFontDatabase.families())
        for name in ("Microsoft YaHei", "微软雅黑", "SimHei", "SimSun"):
            if name in families:
                _CJK_QT_FAMILY = name
                break
        _CJK_QT_READY = True
    return _CJK_QT_FAMILY


def qcolor(value: str) -> QColor:
    """把 #RRGGBB / #RRGGBBAA 或颜色名转成 QColor。"""
    v = (value or "").strip()
    try:
        if v.startswith("#"):
            h = v[1:]
            if len(h) == 8:
                return QColor(int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), int(h[6:8], 16))
            return QColor(v)
        return QColor(v)
    except ValueError:
        return QColor("#FFFFFF")


def sample_text(template: models.Template | None, field: models.Field) -> str:
    if template is None:
        return field.text
    if field.role == "time":
        fmt = template.time_format or models.DEFAULT_TIME_FORMAT
        try:
            return datetime.now().strftime(fmt)
        except ValueError:
            return "时间"
    if field.role == "name":
        return template.default_name or "名称"
    if field.role == "remark":
        return template.default_remark or "备注"
    return field.text or "固定文字"


class FieldItem(QGraphicsTextItem):
    def __init__(self, field: models.Field, text: str, base_dir: Path | None = None):
        super().__init__(text)
        self.field = field
        self.base_dir = Path(base_dir) if base_dir is not None else None
        self.on_moved = None
        self.on_resized = None
        self.on_double_click = None
        self._dragging = False
        self._resizing = False
        self._resize_start_width = 0.0
        self._resize_start_scene_x = 0.0
        self.setFlag(QGraphicsItem.ItemIsMovable, True)
        self.setFlag(QGraphicsItem.ItemIsSelectable, True)
        self.setFlag(QGraphicsItem.ItemSendsGeometryChanges, True)
        self.setTextInteractionFlags(Qt.NoTextInteraction)
        self.setAcceptHoverEvents(True)
        self.setZValue(10)
        self.setPos(field.x, field.y)
        self.refresh(text)

    def refresh(self, text: str) -> None:
        field = self.field
        self.setPlainText(text)

        family = field.font_family
        resolved = fonts.resolve_font(
            field.font_family, False, field.font_file, self.base_dir
        )
        if field.font_file and resolved:
            family = qt_family_for_file(Path(resolved)) or family
        if fonts.text_has_cjk(text) and (
            not resolved or not fonts.has_cjk_glyphs(resolved)
        ):
            family = cjk_qt_family() or family

        font = QFont(family)
        font.setPixelSize(max(1, field.font_size))
        font.setBold(field.bold)
        self.setFont(font)
        self.setDefaultTextColor(qcolor(field.color))
        self.setTextWidth(field.width if field.width > 0 else -1)

        self.document().setDocumentMargin(0)
        option = self.document().defaultTextOption()
        align = {
            "left": Qt.AlignLeft,
            "center": Qt.AlignCenter,
            "right": Qt.AlignRight,
        }.get(field.align, Qt.AlignLeft)
        option.setAlignment(align)
        self.document().setDefaultTextOption(option)

    def itemChange(self, change, value):
        if (
            change == QGraphicsItem.ItemPositionChange
            and self._dragging
            and self.field is not None
            and self.scene() is not None
        ):
            views = self.scene().views()
            if views and hasattr(views[0], "snap_position"):
                view = views[0]
                if QApplication.keyboardModifiers() & Qt.AltModifier:
                    view.set_guides([])
                else:
                    value = view.snap_position(self, value)
        if change == QGraphicsItem.ItemPositionHasChanged and self.field is not None:
            self.field.x = round(self.pos().x())
            self.field.y = round(self.pos().y())
            if self.on_moved:
                self.on_moved(self.field.id)
            if self._dragging and self.scene() is not None:
                views = self.scene().views()
                if views and hasattr(views[0], "update_measure"):
                    views[0].update_measure(self)
        return super().itemChange(change, value)

    # ---------- 伸缩文字区域 ----------

    def _handle_rect(self) -> QRectF:
        rect = self.boundingRect()
        size = 16.0
        return QRectF(rect.right() - size - 1, rect.bottom() - size - 1, size, size)

    def _handle_hit_rect(self) -> QRectF:
        return self._handle_rect().adjusted(-4, -4, 4, 4)

    def paint(self, painter, option, widget=None):
        super().paint(painter, option, widget)
        if not self.isSelected():
            return
        painter.save()
        painter.setPen(QPen(QColor("#2f7de1"), 1, Qt.DashLine))
        painter.setBrush(Qt.NoBrush)
        painter.drawRect(self.boundingRect().adjusted(0.5, 0.5, -0.5, -0.5))
        handle = self._handle_rect()
        painter.setPen(QPen(QColor("#ffffff"), 1))
        painter.setBrush(QColor("#2f7de1"))
        painter.drawRect(handle)
        painter.restore()

    def mousePressEvent(self, event) -> None:
        if self.isSelected() and self._handle_hit_rect().contains(event.pos()):
            self._resizing = True
            self._resize_start_width = (
                float(self.field.width)
                if self.field.width > 0
                else self.boundingRect().width()
            )
            self._resize_start_scene_x = event.scenePos().x()
            event.accept()
            return
        if event.button() == Qt.LeftButton:
            self._dragging = True
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._resizing:
            delta = event.scenePos().x() - self._resize_start_scene_x
            width = int(round(max(40.0, self._resize_start_width + delta)))
            self.field.width = width
            self.setTextWidth(width)
            self.document().setDocumentMargin(0)
            self.update()
            if self.on_resized:
                self.on_resized(self.field.id)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if self._resizing:
            self._resizing = False
            event.accept()
            return
        was_dragging = self._dragging
        self._dragging = False
        super().mouseReleaseEvent(event)
        if was_dragging and self.scene() is not None:
            views = self.scene().views()
            if views and hasattr(views[0], "set_guides"):
                views[0].set_guides([])
                views[0].clear_measure()

    def mouseDoubleClickEvent(self, event) -> None:
        if self.on_double_click is not None:
            self.on_double_click(self.field.id)
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def hoverMoveEvent(self, event) -> None:
        if self.isSelected() and self._handle_hit_rect().contains(event.pos()):
            self.setCursor(Qt.SizeHorCursor)
        else:
            self.unsetCursor()
        super().hoverMoveEvent(event)


class WatermarkCanvas(QGraphicsView):
    field_moved = Signal(str)
    field_resized = Signal(str)
    field_double_clicked = Signal(str)
    field_context_menu = Signal(str, QPoint)
    canvas_context_menu = Signal(QPoint)
    view_changed = Signal()
    selection_changed = Signal(object)  # models.Field | None

    def __init__(self, parent=None):
        super().__init__(parent)
        self._scene = QGraphicsScene(self)
        self.setScene(self._scene)
        self.setRenderHints(
            QPainter.Antialiasing | QPainter.TextAntialiasing | QPainter.SmoothPixmapTransform
        )
        self.setBackgroundBrush(QColor("#d6d6d6"))
        self.setAlignment(Qt.AlignCenter)
        self.setFrameShape(QGraphicsView.NoFrame)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setToolTip("选中文字后可用方向键微调（Shift 加速）")

        self._card: QGraphicsPixmapItem | None = None
        self._items: dict[str, FieldItem] = {}
        self._guides: list[tuple[str, float]] = []
        self._ruler_guides_x: list[float] = []
        self._ruler_guides_y: list[float] = []
        self._guide_drag: str | None = None
        self._guide_preview: tuple[str, float] | None = None
        self._measure: tuple[FieldItem, FieldItem] | None = None
        self.template: models.Template | None = None
        self.tpl_dir: Path | None = None

        self._scene.selectionChanged.connect(self._emit_selection)

    # ---------- 加载 ----------

    def load(self, template: models.Template, tpl_dir: Path) -> None:
        self.template = template
        self.tpl_dir = Path(tpl_dir)
        self._scene.clear()
        self._items.clear()
        self._guides = []
        self._ruler_guides_x = [float(v) for v in template.guide_x]
        self._ruler_guides_y = [float(v) for v in template.guide_y]
        self._guide_drag = None
        self._guide_preview = None
        self._measure = None

        pix = QPixmap(str(self.tpl_dir / template.card_file))
        self._card = self._scene.addPixmap(pix)
        self._card.setZValue(-1)
        self._scene.setSceneRect(QRectF(pix.rect()))

        for field in template.fields:
            self.add_field_item(field)

        self._scene.clearSelection()
        QTimer.singleShot(0, self.fit)

    def clear(self) -> None:
        self.template = None
        self.tpl_dir = None
        self._scene.clear()
        self._items.clear()
        self._guides = []
        self._ruler_guides_x = []
        self._ruler_guides_y = []
        self._guide_drag = None
        self._guide_preview = None
        self._measure = None
        self._card = None
        self.view_changed.emit()

    # ---------- 字段 ----------

    def add_field_item(self, field: models.Field) -> FieldItem:
        item = FieldItem(field, sample_text(self.template, field), self.tpl_dir)
        item.on_moved = self.field_moved.emit
        item.on_resized = self.field_resized.emit
        item.on_double_click = self.field_double_clicked.emit
        self._scene.addItem(item)
        self._items[field.id] = item
        return item

    def remove_field_item(self, field_id: str) -> None:
        item = self._items.pop(field_id, None)
        if item is not None:
            self._scene.removeItem(item)

    def refresh_item(self, field: models.Field) -> None:
        item = self._items.get(field.id)
        if item is not None:
            item.refresh(sample_text(self.template, field))
            if (item.pos().x(), item.pos().y()) != (field.x, field.y):
                item.setPos(field.x, field.y)

    def refresh_all(self) -> None:
        if self.template is None:
            return
        for field in self.template.fields:
            self.refresh_item(field)

    def select_field(self, field_id: str) -> None:
        item = self._items.get(field_id)
        if item is not None:
            self._scene.clearSelection()
            item.setSelected(True)
            self.setFocus(Qt.OtherFocusReason)

    # ---------- 视图 ----------

    def fit(self) -> None:
        rect = self._scene.sceneRect()
        if rect.isEmpty() or self.viewport().width() <= 2:
            self.view_changed.emit()
            return
        self.fitInView(rect, Qt.KeepAspectRatio)
        self.view_changed.emit()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self.fit()

    def mousePressEvent(self, event) -> None:
        self.setFocus(Qt.MouseFocusReason)
        super().mousePressEvent(event)

    def keyPressEvent(self, event) -> None:
        if event.key() in (
            Qt.Key_Left,
            Qt.Key_Up,
            Qt.Key_Down,
            Qt.Key_Right,
        ):
            item = next(
                (
                    selected
                    for selected in self._scene.selectedItems()
                    if isinstance(selected, FieldItem)
                ),
                None,
            )
            if item is not None:
                step = 10 if event.modifiers() & Qt.ShiftModifier else 1
                dx = (
                    -step
                    if event.key() == Qt.Key_Left
                    else step
                    if event.key() == Qt.Key_Right
                    else 0
                )
                dy = (
                    -step
                    if event.key() == Qt.Key_Up
                    else step
                    if event.key() == Qt.Key_Down
                    else 0
                )
                item.setPos(item.pos() + QPointF(dx, dy))
                event.accept()
                return
        super().keyPressEvent(event)

    def scrollContentsBy(self, dx: int, dy: int) -> None:
        super().scrollContentsBy(dx, dy)
        self.view_changed.emit()

    def contextMenuEvent(self, event) -> None:
        guide = self.ruler_guide_at(event.pos())
        if guide is not None:
            axis, value = guide
            menu = QMenu(self)
            delete_action = menu.addAction("删除参考线")
            if menu.exec(event.globalPos()) is delete_action:
                self.remove_ruler_guide(axis, value)
            event.accept()
            return

        item = self.itemAt(event.pos())
        field_item = item if isinstance(item, FieldItem) else None
        if field_item is None and item is not None:
            parent = item.parentItem()
            if isinstance(parent, FieldItem):
                field_item = parent
        if field_item is not None:
            self.select_field(field_item.field.id)
            self.field_context_menu.emit(field_item.field.id, event.globalPos())
        else:
            self.canvas_context_menu.emit(event.globalPos())
        event.accept()

    # ---------- 标尺参考线 ----------

    def begin_ruler_guide(self, horizontal: bool) -> None:
        if self.template is None:
            return
        self._guide_drag = "h" if horizontal else "v"
        self._guide_preview = None

    def update_ruler_guide_drag(self, global_pos: QPoint) -> None:
        if self._guide_drag is None or self.template is None:
            return
        view_pos = self.viewport().mapFromGlobal(global_pos)
        scene_pos = self.mapToScene(view_pos)
        scene_rect = self._scene.sceneRect()
        if not scene_rect.contains(scene_pos):
            self._guide_preview = None
            self.viewport().update()
            return
        if self._guide_drag == "h":
            self._guide_preview = ("y", float(scene_pos.y()))
        else:
            self._guide_preview = ("x", float(scene_pos.x()))
        self.viewport().update()

    def commit_ruler_guide(self) -> None:
        preview = self._guide_preview
        self._guide_drag = None
        self._guide_preview = None
        if preview is None:
            self.viewport().update()
            return
        axis, value = preview
        self.add_ruler_guide(axis, value)

    def cancel_ruler_guide(self) -> None:
        self._guide_drag = None
        self._guide_preview = None
        self.viewport().update()

    def add_ruler_guide(self, axis: str, value: float) -> None:
        if self.template is None:
            return
        target = (
            self._ruler_guides_x if axis == "x" else self._ruler_guides_y
        )
        rounded = round(float(value), 2)
        if not any(abs(existing - rounded) < 0.5 for existing in target):
            target.append(rounded)
        self._sync_ruler_guides()

    def remove_ruler_guide(self, axis: str, value: float) -> None:
        target = (
            self._ruler_guides_x if axis == "x" else self._ruler_guides_y
        )
        if not target:
            return
        nearest = min(target, key=lambda item: abs(item - value))
        target.remove(nearest)
        self._sync_ruler_guides()

    def _sync_ruler_guides(self) -> None:
        if self.template is not None:
            self.template.guide_x = [round(v, 2) for v in self._ruler_guides_x]
            self.template.guide_y = [round(v, 2) for v in self._ruler_guides_y]
        self.viewport().update()

    def ruler_guide_at(self, view_pos: QPoint):
        scene_rect = self._scene.sceneRect()
        if scene_rect.isEmpty():
            return None
        threshold = 6
        best = None
        for value in self._ruler_guides_x:
            top = self.mapFromScene(QPointF(value, scene_rect.top()))
            bottom = self.mapFromScene(QPointF(value, scene_rect.bottom()))
            if (
                min(top.y(), bottom.y()) - 2
                <= view_pos.y()
                <= max(top.y(), bottom.y()) + 2
                and abs(view_pos.x() - top.x()) <= threshold
            ):
                distance = abs(view_pos.x() - top.x())
                if best is None or distance < best[0]:
                    best = (distance, "x", value)
        for value in self._ruler_guides_y:
            left = self.mapFromScene(QPointF(scene_rect.left(), value))
            right = self.mapFromScene(QPointF(scene_rect.right(), value))
            if (
                min(left.x(), right.x()) - 2
                <= view_pos.x()
                <= max(left.x(), right.x()) + 2
                and abs(view_pos.y() - left.y()) <= threshold
            ):
                distance = abs(view_pos.y() - left.y())
                if best is None or distance < best[0]:
                    best = (distance, "y", value)
        if best is None:
            return None
        return best[1], best[2]

    # ---------- 吸附 ----------

    def set_guides(self, guides) -> None:
        normalized = [(axis, float(pos)) for axis, pos in guides]
        if normalized != self._guides:
            self._guides = normalized
            self.viewport().update()

    def snap_position(self, item: FieldItem, pos: QPointF) -> QPointF:
        """拖动时吸附到画布边缘/中心线，以及其他字段的边缘/中心。"""
        if self.template is None:
            return pos
        scene_rect = self._scene.sceneRect()
        if scene_rect.isEmpty():
            return pos

        scale = abs(self.transform().m11()) or 1.0
        threshold = 7.0 / scale
        bounds = item.boundingRect()
        width = bounds.width()
        height = bounds.height()
        snapped = QPointF(pos)

        x_candidates = [
            *self._ruler_guides_x,
            scene_rect.left(),
            scene_rect.center().x(),
            scene_rect.right(),
        ]
        y_candidates = [
            *self._ruler_guides_y,
            scene_rect.top(),
            scene_rect.center().y(),
            scene_rect.bottom(),
        ]
        for other in self._items.values():
            if other is item:
                continue
            other_rect = other.sceneBoundingRect()
            if other_rect.isEmpty():
                continue
            x_candidates.extend(
                [other_rect.left(), other_rect.center().x(), other_rect.right()]
            )
            y_candidates.extend(
                [other_rect.top(), other_rect.center().y(), other_rect.bottom()]
            )

        best_x = None
        for candidate in x_candidates:
            for edge in (
                snapped.x(),
                snapped.x() + width / 2,
                snapped.x() + width,
            ):
                delta = candidate - edge
                if abs(delta) <= threshold and (
                    best_x is None or abs(delta) < abs(best_x[0])
                ):
                    best_x = (delta, candidate)

        best_y = None
        for candidate in y_candidates:
            for edge in (
                snapped.y(),
                snapped.y() + height / 2,
                snapped.y() + height,
            ):
                delta = candidate - edge
                if abs(delta) <= threshold and (
                    best_y is None or abs(delta) < abs(best_y[0])
                ):
                    best_y = (delta, candidate)

        guides: list[tuple[str, float]] = []
        if best_x is not None:
            snapped.setX(snapped.x() + best_x[0])
            guides.append(("x", best_x[1]))
        if best_y is not None:
            snapped.setY(snapped.y() + best_y[0])
            guides.append(("y", best_y[1]))
        self.set_guides(guides)
        return snapped

    def update_measure(self, item: FieldItem) -> None:
        if self.template is None:
            self.clear_measure()
            return
        fields = self.template.fields
        index = next(
            (i for i, field in enumerate(fields) if field.id == item.field.id),
            -1,
        )
        if index < 0:
            self.clear_measure()
            return
        if index > 0:
            target_field = fields[index - 1]
        elif len(fields) > 1:
            target_field = fields[1]
        else:
            self.clear_measure()
            return
        target_item = self._items.get(target_field.id)
        if target_item is None or target_item is item:
            self.clear_measure()
            return
        self._measure = (item, target_item)
        self.viewport().update()

    def clear_measure(self) -> None:
        if self._measure is not None:
            self._measure = None
            self.viewport().update()

    def _draw_measure(self, painter: QPainter) -> None:
        if self._measure is None:
            return
        first, second = self._measure
        first_rect = first.sceneBoundingRect()
        second_rect = second.sceneBoundingRect()
        p1 = first_rect.center()
        p2 = second_rect.center()
        line = QLineF(p1, p2)
        distance = line.length()
        if distance <= 0:
            return

        pen = QPen(QColor("#ff8a00"), 0)
        pen.setCosmetic(True)
        painter.setPen(pen)
        painter.drawLine(line)

        nx = -(p2.y() - p1.y()) / distance * 4
        ny = (p2.x() - p1.x()) / distance * 4
        painter.drawLine(
            QPointF(p1.x() - nx, p1.y() - ny),
            QPointF(p1.x() + nx, p1.y() + ny),
        )
        painter.drawLine(
            QPointF(p2.x() - nx, p2.y() - ny),
            QPointF(p2.x() + nx, p2.y() + ny),
        )

        text = f"{round(distance)} px"
        font = QFont("Segoe UI")
        font.setPixelSize(11)
        font.setBold(True)
        painter.setFont(font)
        metrics = QFontMetrics(font)
        width = metrics.horizontalAdvance(text) + 10
        height = metrics.height() + 4
        mid = QPointF((p1.x() + p2.x()) / 2, (p1.y() + p2.y()) / 2)
        label = QRectF(mid.x() - width / 2, mid.y() - height / 2, width, height)
        painter.setPen(QPen(QColor("#ff8a00"), 1))
        painter.setBrush(QColor(255, 255, 255, 238))
        painter.drawRoundedRect(label, 4, 4)
        painter.setPen(QColor("#8a4b00"))
        painter.drawText(label, Qt.AlignCenter, text)

    def drawForeground(self, painter: QPainter, rect) -> None:
        super().drawForeground(painter, rect)
        scene_rect = self._scene.sceneRect()
        painter.save()

        if self._ruler_guides_x or self._ruler_guides_y or self._guide_preview:
            pen = QPen(QColor("#0097a7"), 0, Qt.DashLine)
            pen.setCosmetic(True)
            painter.setPen(pen)
            for pos in self._ruler_guides_x:
                painter.drawLine(
                    QLineF(pos, scene_rect.top(), pos, scene_rect.bottom())
                )
            for pos in self._ruler_guides_y:
                painter.drawLine(
                    QLineF(scene_rect.left(), pos, scene_rect.right(), pos)
                )
            if self._guide_preview is not None:
                axis, pos = self._guide_preview
                if axis == "x":
                    painter.drawLine(
                        QLineF(pos, scene_rect.top(), pos, scene_rect.bottom())
                    )
                else:
                    painter.drawLine(
                        QLineF(scene_rect.left(), pos, scene_rect.right(), pos)
                    )

        if self._guides:
            pen = QPen(QColor("#0a84ff"), 0, Qt.DashLine)
            pen.setCosmetic(True)
            painter.setPen(pen)
            for axis, pos in self._guides:
                if axis == "x":
                    painter.drawLine(
                        QLineF(pos, scene_rect.top(), pos, scene_rect.bottom())
                    )
                else:
                    painter.drawLine(
                        QLineF(scene_rect.left(), pos, scene_rect.right(), pos)
                    )

        self._draw_measure(painter)
        painter.restore()

    # ---------- 内部 ----------

    def _emit_selection(self) -> None:
        for item in self._scene.selectedItems():
            if isinstance(item, FieldItem):
                self.selection_changed.emit(item.field)
                return
        self.selection_changed.emit(None)
