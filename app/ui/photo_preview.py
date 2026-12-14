"""照片预览：把当前模板实时合成到一张照片上，所见即所得。"""

from __future__ import annotations

import copy
import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageOps
from PySide6.QtCore import QEvent, QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from .. import models, rendering
from .dialogs import pil_to_pixmap

_SAMPLE_PHOTO: Image.Image | None = None


def make_sample_photo() -> Image.Image:
    """生成一张带渐变和简单景物示例照片（只在首次需要时生成）。"""
    global _SAMPLE_PHOTO
    if _SAMPLE_PHOTO is not None:
        return _SAMPLE_PHOTO

    w, h = 1200, 900
    img = Image.new("RGB", (w, h))
    draw = ImageDraw.Draw(img)
    for y in range(h):
        t = y / h
        draw.line(
            [(0, y), (w, y)],
            fill=(int(74 + 30 * t), int(120 + 20 * (1 - t)), int(170 - 20 * t)),
        )
    draw.ellipse([int(w * 0.61), int(h * 0.07), int(w * 0.85), int(h * 0.38)], fill=(255, 236, 180))
    draw.polygon(
        [(0, int(h * 0.75)), (int(w * 0.33), int(h * 0.39)), (int(w * 0.61), int(h * 0.75))],
        fill=(64, 96, 74),
    )
    draw.polygon(
        [(int(w * 0.35), int(h * 0.75)), (int(w * 0.65), int(h * 0.43)), (w, int(h * 0.75))],
        fill=(52, 84, 64),
    )
    draw.rectangle([0, int(h * 0.75), w, h], fill=(46, 74, 52))
    _SAMPLE_PHOTO = img.convert("RGBA")
    return _SAMPLE_PHOTO


class ScaledImageLabel(QLabel):
    """按控件大小等比缩放显示图片，并把鼠标事件转给预览页。"""

    def __init__(self, text: str = ""):
        super().__init__(text)
        self._source: QPixmap | None = None
        self.setAlignment(Qt.AlignCenter)
        self.setMinimumSize(1, 1)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setMouseTracking(True)
        self.on_press = None
        self.on_move = None
        self.on_release = None

    def set_source(self, pixmap: QPixmap) -> None:
        self._source = pixmap
        self._apply()

    def clear_source(self) -> None:
        self._source = None

    def image_rect(self) -> QRectF:
        """当前显示图片在控件里的矩形（图片保持居中）。"""
        pix = self.pixmap()
        if pix is None or pix.isNull():
            return QRectF()
        rect = QRectF(0, 0, pix.width(), pix.height())
        rect.moveCenter(QRectF(self.rect()).center())
        return rect

    def _apply(self) -> None:
        if self._source is None:
            return
        available: QSize = self.contentsRect().size()
        if available.width() <= 2 or available.height() <= 2:
            return
        scaled = self._source.scaled(
            available, Qt.KeepAspectRatio, Qt.SmoothTransformation
        )
        # 不能因为尺寸相同就跳过：水印移动后尺寸不变，但内容必须刷新
        self.setPixmap(scaled)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._apply()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton and self.on_press is not None:
            self.on_press(event.position())

    def mouseMoveEvent(self, event) -> None:
        if self.on_move is not None:
            self.on_move(event.position())

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.LeftButton and self.on_release is not None:
            self.on_release(event.position())


class PhotoPreview(QWidget):
    """照片预览页：实时显示水印效果，并支持鼠标拖动/缩放水印。"""

    position_changed = Signal()
    scale_changed = Signal(float)
    size_mode_changed = Signal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFocusPolicy(Qt.StrongFocus)
        self.template: models.Template | None = None
        self.tpl_dir: Path | None = None
        self._source: Image.Image | None = None
        self._source_name = "示例照片（自动生成）"
        self._original_size: tuple[int, int] | None = None
        self._photo_size: tuple[int, int] | None = None
        self._card_box: QRectF | None = None
        self._dragging = False
        self._drag_offset = QPointF()
        self._resizing = False
        self._resize_corner: str | None = None
        self._card_cache: Image.Image | None = None
        self._card_cache_key: tuple | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        bar = QHBoxLayout()
        self.btn_choose = QPushButton("选择照片…")
        self.btn_sample = QPushButton("使用示例照片")
        self.drag_hint = QLabel("拖动移动 · 四角缩放 · 方向键微调")
        self.drag_hint.setToolTip("方向键每次 1px，Shift + 方向键每次 10px")
        self.drag_hint.setStyleSheet("color: #005fb8;")
        self.info = QLabel("")
        self.info.setStyleSheet("color: #666;")
        bar.addWidget(self.btn_choose)
        bar.addWidget(self.btn_sample)
        bar.addWidget(self.drag_hint)
        bar.addStretch(1)
        bar.addWidget(self.info)
        layout.addLayout(bar)

        nudge_bar = QHBoxLayout()
        nudge_bar.addWidget(QLabel("位置微调："))
        for text, dx, dy, tip in (
            ("←", -0.01, 0.0, "向左微调 1%"),
            ("↑", 0.0, -0.01, "向上微调 1%"),
            ("↓", 0.0, 0.01, "向下微调 1%"),
            ("→", 0.01, 0.0, "向右微调 1%"),
        ):
            btn = QPushButton(text)
            btn.setObjectName("nudge")
            btn.setFixedWidth(32)
            btn.setToolTip(tip)
            btn.clicked.connect(lambda _=False, x=dx, y=dy: self.nudge(x, y))
            nudge_bar.addWidget(btn)
        nudge_bar.addStretch(1)
        self.auto_size_check = QCheckBox("按图片大小自动缩放水印")
        self.auto_size_check.setToolTip(
            "勾选：以当前示例图片为基准，水印面积按图片面积等比缩放；"
            "取消：使用照片预览中当前水印的固定像素大小"
        )
        self.auto_size_check.toggled.connect(self._on_auto_size_toggled)
        nudge_bar.addWidget(self.auto_size_check)
        layout.addLayout(nudge_bar)

        self.label = ScaledImageLabel("请先新建模板")
        self.label.on_press = self._on_press
        self.label.on_move = self._on_move
        self.label.on_release = self._on_release
        self.label.setCursor(Qt.ArrowCursor)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setWidget(self.label)
        self.scroll.setAlignment(Qt.AlignCenter)
        self.scroll.viewport().setMouseTracking(True)
        self.scroll.viewport().installEventFilter(self)
        layout.addWidget(self.scroll, 1)

        self.btn_choose.clicked.connect(self.choose_photo)
        self.btn_sample.clicked.connect(self.use_sample)

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(120)
        self._timer.timeout.connect(self._render)

        self._drag_timer = QTimer(self)
        self._drag_timer.setSingleShot(True)
        self._drag_timer.setInterval(16)
        self._drag_timer.timeout.connect(self._render)

    # ---------- 外部调用 ----------

    def set_template(self, template: models.Template | None, tpl_dir: Path | None) -> None:
        self.template = template
        self.tpl_dir = Path(tpl_dir) if tpl_dir is not None else None
        if template is None:
            self._timer.stop()
            self._drag_timer.stop()
            self._photo_size = None
            self._card_box = None
            self._dragging = False
            self._resizing = False
            self._resize_corner = None
            self.auto_size_check.blockSignals(True)
            self.auto_size_check.setChecked(True)
            self.auto_size_check.blockSignals(False)
            self.label.clear_source()
            self.label.setText("请先新建模板")
            return
        if not template.auto_size and template.fixed_width <= 0:
            template.fixed_width = max(40, round(1200 * template.scale_ratio))
        self.auto_size_check.blockSignals(True)
        self.auto_size_check.setChecked(template.auto_size)
        self.auto_size_check.blockSignals(False)
        self.schedule()

    def clear(self) -> None:
        self.set_template(None, None)

    def schedule(self) -> None:
        if self.template is not None:
            self._timer.start()

    def render_now(self) -> None:
        if self.template is not None:
            self._timer.stop()
            self._render()

    def _current_aspect(self) -> float:
        if self._original_size and self._original_size[1] > 0:
            return self._original_size[0] / self._original_size[1]
        if self._photo_size and self._photo_size[1] > 0:
            return self._photo_size[0] / self._photo_size[1]
        return 4.0 / 3.0

    def _effective_template(self, preview_width: int):
        """固定尺寸模式下，把输出分辨率宽度换算成预览缩略图宽度。"""
        if (
            self.template is None
            or self.template.auto_size
            or not self._original_size
            or preview_width <= 0
        ):
            return self.template
        factor = preview_width / max(1, self._original_size[0])
        if abs(factor - 1.0) < 1e-6:
            return self.template
        effective = copy.copy(self.template)
        effective.fixed_width = max(
            1, round(self.template.fixed_width * factor)
        )
        return effective

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self.render_now()

    # ---------- 照片 ----------

    def choose_photo(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "选择预览照片",
            "",
            "图片 (*.jpg *.jpeg *.png *.bmp *.webp *.tif *.tiff);;所有文件 (*)",
        )
        if not path:
            return
        try:
            with Image.open(path) as im:
                im.load()
                photo = ImageOps.exif_transpose(im).convert("RGBA")
        except Exception as exc:  # noqa: BLE001
            self.label.clear_source()
            self.label.setText(f"无法打开照片：{exc}")
            return
        self._original_size = photo.size
        if (
            self.template is not None
            and self.template.auto_size
            and photo.height > 0
        ):
            # 当前选择的照片作为新的示例基准
            self.template.reference_aspect = photo.width / photo.height
        photo.thumbnail((1200, 1200), Image.Resampling.LANCZOS)
        self._source = photo
        self._card_cache = None
        self._card_cache_key = None
        self._source_name = Path(path).name
        self._render()

    def use_sample(self) -> None:
        self._source = None
        self._original_size = None
        if self.template is not None and self.template.auto_size:
            self.template.reference_aspect = 4.0 / 3.0
        self._card_cache = None
        self._card_cache_key = None
        self._source_name = "示例照片（自动生成）"
        self._render()

    def nudge(self, dx: float, dy: float) -> None:
        """按比例微调水印位置（拖动不可用时的备用手段）。"""
        if self.template is None or self._photo_size is None or self._card_box is None:
            return
        if self.template.position_mode != "free":
            pw, ph = self._photo_size
            self.template.pos_x = min(max(self._card_box.x() / pw, 0.0), 1.0)
            self.template.pos_y = min(max(self._card_box.y() / ph, 0.0), 1.0)
        self.template.position_mode = "free"
        self.template.pos_x = min(max(self.template.pos_x + dx, 0.0), 1.0)
        self.template.pos_y = min(max(self.template.pos_y + dy, 0.0), 1.0)

        card_w, card_h = rendering.card_target_size(
            self.template, self.tpl_dir, self._photo_size
        )
        pos = rendering.card_position(
            self.template, self._photo_size, (card_w, card_h)
        )
        self._card_box = QRectF(pos[0], pos[1], card_w, card_h)
        self.lock_to_anchor()

    def lock_to_anchor(self) -> bool:
        """把当前位置锁定到最近的角落，按相对比例适配不同分辨率。"""
        if (
            self.template is None
            or self._card_box is None
            or self._photo_size is None
        ):
            return False
        pw, ph = self._photo_size
        box = self._card_box
        horizontal = "right" if box.center().x() >= pw / 2 else "left"
        vertical = "bottom" if box.center().y() >= ph / 2 else "top"
        anchor = f"{vertical}-{horizontal}"

        if horizontal == "right":
            margin_x = (pw - box.right()) / pw
        else:
            margin_x = box.left() / pw
        if vertical == "bottom":
            margin_y = (ph - box.bottom()) / ph
        else:
            margin_y = box.top() / ph

        self.template.anchor = anchor
        self.template.margin_x = min(max(margin_x, 0.0), 1.0)
        self.template.margin_y = min(max(margin_y, 0.0), 1.0)
        self.template.position_mode = "anchor"
        self.position_changed.emit()
        self.render_now()
        return True

    # ---------- 渲染 ----------

    def _render(self) -> None:
        if self.template is None or self.tpl_dir is None:
            return
        photo = self._source if self._source is not None else make_sample_photo()
        if photo.mode != "RGBA":
            photo = photo.convert("RGBA")
        values = rendering.preview_values(self.template)
        effective_template = self._effective_template(photo.width) or self.template
        try:
            target_w, _ = rendering.card_target_size(
                effective_template, self.tpl_dir, photo.size
            )
            # 位置/锚点变化不影响卡片内容，缓存键里排除它们，拖动时复用渲染结果
            signature = self.template.to_dict()
            for key in (
                "name",
                "anchor",
                "margin_x",
                "margin_y",
                "position_mode",
                "pos_x",
                "pos_y",
            ):
                signature.pop(key, None)
            cache_key = (
                target_w,
                json.dumps(signature, sort_keys=True, ensure_ascii=False),
                values.get("time", ""),
                values.get("name", ""),
                values.get("remark", ""),
            )
            if self._card_cache is None or self._card_cache_key != cache_key:
                self._card_cache = rendering.render_card(
                    effective_template, self.tpl_dir, values, target_w
                )
                self._card_cache_key = cache_key
            card = self._card_cache
            pos = rendering.card_position(
                effective_template, photo.size, card.size
            )
            card_w, card_h = card.size
            out = photo.copy()
            out.alpha_composite(card, pos)
        except Exception as exc:  # noqa: BLE001
            self._card_box = None
            self.label.clear_source()
            self.label.setText(f"预览失败：{exc}")
            return

        self._photo_size = photo.size
        self._card_box = QRectF(pos[0], pos[1], card_w, card_h)
        pix = pil_to_pixmap(out)

        # 在预览图上画一个可拖动提示框（不会写入最终输出）
        painter = QPainter(pix)
        painter.setRenderHint(QPainter.Antialiasing)
        pen = QPen(QColor(0, 120, 212, 235), 4, Qt.DashLine)
        pen.setDashPattern([6, 4])
        painter.setPen(pen)
        painter.setBrush(Qt.NoBrush)
        painter.drawRect(self._card_box.adjusted(1, 1, -1, -1))
        handle = 18.0
        painter.setPen(QPen(QColor(255, 255, 255, 235), 1))
        painter.setBrush(QColor(0, 120, 212, 240))
        for x, y in (
            (self._card_box.left(), self._card_box.top()),
            (self._card_box.right(), self._card_box.top()),
            (self._card_box.left(), self._card_box.bottom()),
            (self._card_box.right(), self._card_box.bottom()),
        ):
            painter.drawRect(
                QRectF(x - handle / 2, y - handle / 2, handle, handle)
            )
        painter.end()

        self.label.set_source(pix)
        self.info.setText(
            f"{photo.width}×{photo.height} · 水印 {card_w}×{card_h}"
        )
        self.info.setToolTip(self._source_name)

    # ---------- 拖动水印 ----------

    def _label_to_photo_any(self, pos: QPointF) -> QPointF | None:
        if self._photo_size is None:
            return None
        pix = self.label.pixmap()
        if pix is None or pix.isNull() or self._photo_size[0] <= 0:
            return None
        rect = self.label.image_rect()
        if rect.width() <= 0:
            return None
        scale = pix.width() / self._photo_size[0]
        if scale <= 0:
            return None
        return QPointF((pos.x() - rect.x()) / scale, (pos.y() - rect.y()) / scale)

    def _label_to_photo(self, pos: QPointF) -> QPointF | None:
        rect = self.label.image_rect()
        if rect.width() <= 0 or not rect.contains(pos):
            return None
        return self._label_to_photo_any(pos)

    def _corner_points(self) -> dict[str, QPointF]:
        if (
            self._card_box is None
            or self._photo_size is None
            or self._photo_size[0] <= 0
        ):
            return {}
        pix = self.label.pixmap()
        if pix is None or pix.isNull():
            return {}
        rect = self.label.image_rect()
        sx = pix.width() / self._photo_size[0]
        sy = pix.height() / max(1, self._photo_size[1])
        box = self._card_box
        return {
            "top-left": QPointF(rect.x() + box.left() * sx, rect.y() + box.top() * sy),
            "top-right": QPointF(
                rect.x() + box.right() * sx, rect.y() + box.top() * sy
            ),
            "bottom-left": QPointF(
                rect.x() + box.left() * sx, rect.y() + box.bottom() * sy
            ),
            "bottom-right": QPointF(
                rect.x() + box.right() * sx, rect.y() + box.bottom() * sy
            ),
        }

    def _corner_at(self, pos: QPointF) -> str | None:
        points = self._corner_points()
        if not points:
            return None
        pix = self.label.pixmap()
        scale = (
            pix.width() / self._photo_size[0]
            if pix is not None and self._photo_size
            else 1.0
        )
        threshold = max(11.0, 9.0 * scale + 5.0)
        best: tuple[float, str] | None = None
        for name, point in points.items():
            distance = (
                (pos.x() - point.x()) ** 2 + (pos.y() - point.y()) ** 2
            ) ** 0.5
            if distance <= threshold and (
                best is None or distance < best[0]
            ):
                best = (distance, name)
        return best[1] if best is not None else None

    def _resize_by_corner(self, point: QPointF) -> None:
        if (
            not self._resizing
            or self._resize_corner is None
            or self._photo_size is None
            or self._card_box is None
            or self.template is None
        ):
            return
        box = self._card_box
        aspect = box.height() / max(1.0, box.width())
        if aspect <= 0:
            return
        pw, ph = self._photo_size
        corner = self._resize_corner

        if corner == "bottom-right":
            ax, ay = box.left(), box.top()
            max_w = min(pw - ax, (ph - ay) / aspect)
            width_x = point.x() - ax
            height_y = point.y() - ay
        elif corner == "top-left":
            ax, ay = box.right(), box.bottom()
            max_w = min(ax, ay / aspect)
            width_x = ax - point.x()
            height_y = ay - point.y()
        elif corner == "top-right":
            ax, ay = box.left(), box.bottom()
            max_w = min(pw - ax, ay / aspect)
            width_x = point.x() - ax
            height_y = ay - point.y()
        else:  # bottom-left
            ax, ay = box.right(), box.top()
            max_w = min(ax, (ph - ay) / aspect)
            width_x = ax - point.x()
            height_y = point.y() - ay

        min_w = max(40.0, pw * 0.05)
        max_w = max(min_w, max_w)
        width = max(width_x, height_y / aspect)
        width = min(max(width, min_w), max_w)
        height = width * aspect
        if width <= 0 or height <= 0:
            return

        if corner == "bottom-right":
            new_box = QRectF(ax, ay, width, height)
        elif corner == "top-left":
            new_box = QRectF(ax - width, ay - height, width, height)
        elif corner == "top-right":
            new_box = QRectF(ax, ay - height, width, height)
        else:
            new_box = QRectF(ax - width, ay, width, height)

        self._card_box = new_box
        if self.template.auto_size:
            self.template.reference_aspect = self._current_aspect()
            self.template.scale_ratio = min(max(width / pw, 0.05), 1.0)
            self.scale_changed.emit(self.template.scale_ratio)
        else:
            factor = 1.0
            if self._original_size and self._photo_size:
                factor = self._original_size[0] / max(1, self._photo_size[0])
            self.template.fixed_width = max(1, int(round(width * factor)))
        self.template.position_mode = "free"
        self.template.pos_x = new_box.x() / pw
        self.template.pos_y = new_box.y() / ph
        self._drag_timer.start()

    def _on_auto_size_toggled(self, checked: bool) -> None:
        if self.template is None:
            return
        if self._card_box is not None and self._photo_size:
            if checked:
                # 以当前预览里调整好的大小/示例图片宽度作为自动缩放基准
                self.template.scale_ratio = min(
                    max(
                        self._card_box.width() / max(1, self._photo_size[0]),
                        0.05,
                    ),
                    1.0,
                )
                self.template.reference_aspect = self._current_aspect()
            else:
                factor = 1.0
                if self._original_size:
                    factor = self._original_size[0] / max(
                        1, self._photo_size[0]
                    )
                self.template.fixed_width = max(
                    40, int(round(self._card_box.width() * factor))
                )
        self.template.auto_size = checked
        self.size_mode_changed.emit(checked)
        self.render_now()

    def move_by_pixels(self, dx: float, dy: float) -> None:
        """方向键微调：按照片像素移动，并重新锁定到最近的锚点。"""
        if (
            self.template is None
            or self._photo_size is None
            or self._card_box is None
        ):
            return
        pw, ph = self._photo_size
        cw, ch = self._card_box.width(), self._card_box.height()
        x = min(max(0.0, self._card_box.x() + dx), max(0.0, pw - cw))
        y = min(max(0.0, self._card_box.y() + dy), max(0.0, ph - ch))
        self._card_box.moveTopLeft(QPointF(x, y))
        self.lock_to_anchor()

    def keyPressEvent(self, event) -> None:
        if self.template is not None and event.key() in (
            Qt.Key_Left,
            Qt.Key_Up,
            Qt.Key_Down,
            Qt.Key_Right,
        ):
            step = 10.0 if event.modifiers() & Qt.ShiftModifier else 1.0
            dx = (
                -step
                if event.key() == Qt.Key_Left
                else step
                if event.key() == Qt.Key_Right
                else 0.0
            )
            dy = (
                -step
                if event.key() == Qt.Key_Up
                else step
                if event.key() == Qt.Key_Down
                else 0.0
            )
            self.move_by_pixels(dx, dy)
            event.accept()
            return
        super().keyPressEvent(event)

    def _on_press(self, pos: QPointF) -> None:
        if self.template is None:
            return
        if self._card_box is None:
            self._render()
        if self._card_box is None:
            return
        self.setFocus(Qt.MouseFocusReason)
        corner = self._corner_at(pos)
        if corner is not None:
            self._resizing = True
            self._resize_corner = corner
            self.label.setCursor(
                Qt.SizeFDiagCursor
                if corner in ("top-left", "bottom-right")
                else Qt.SizeBDiagCursor
            )
            return
        point = self._label_to_photo(pos)
        if point is None:
            return
        # 整张照片都可以作为拖动区域，水印跟着鼠标位移走
        self._dragging = True
        self._drag_offset = point - self._card_box.topLeft()
        self.label.setCursor(Qt.ClosedHandCursor)

    def _on_move(self, pos: QPointF) -> None:
        if self._resizing:
            point = self._label_to_photo_any(pos)
            if point is not None:
                self._resize_by_corner(point)
            return
        if not self._dragging:
            corner = self._corner_at(pos)
            if corner is not None:
                self.label.setCursor(
                    Qt.SizeFDiagCursor
                    if corner in ("top-left", "bottom-right")
                    else Qt.SizeBDiagCursor
                )
                return
            point = self._label_to_photo(pos)
            self.label.setCursor(
                Qt.OpenHandCursor if point is not None else Qt.ArrowCursor
            )
            return
        if self.template is None or self._photo_size is None or self._card_box is None:
            return
        point = self._label_to_photo(pos)
        if point is None:
            return

        pw, ph = self._photo_size
        cw, ch = self._card_box.width(), self._card_box.height()
        x = min(max(0.0, point.x() - self._drag_offset.x()), max(0.0, pw - cw))
        y = min(max(0.0, point.y() - self._drag_offset.y()), max(0.0, ph - ch))
        self._card_box.moveTopLeft(QPointF(x, y))

        self.template.position_mode = "free"
        self.template.pos_x = x / pw
        self.template.pos_y = y / ph
        self.position_changed.emit()
        self._drag_timer.start()

    def _on_release(self, _pos: QPointF) -> None:
        if self._resizing:
            self._resizing = False
            self._resize_corner = None
            self.label.setCursor(Qt.OpenHandCursor)
            self.lock_to_anchor()
            return
        if not self._dragging:
            return
        self._dragging = False
        self.label.setCursor(Qt.OpenHandCursor)
        self.lock_to_anchor()

    def eventFilter(self, obj, event) -> bool:
        """兜底：即使鼠标事件落到滚动区视口而不是图片标签，也能拖动水印。"""
        if obj is self.scroll.viewport():
            etype = event.type()
            if etype in (
                QEvent.MouseButtonPress,
                QEvent.MouseMove,
                QEvent.MouseButtonRelease,
            ):
                point = self.label.mapFrom(
                    self.scroll.viewport(), event.position().toPoint()
                )
                if etype == QEvent.MouseButtonPress and event.button() == Qt.LeftButton:
                    self._on_press(QPointF(point))
                elif etype == QEvent.MouseMove:
                    self._on_move(QPointF(point))
                elif (
                    etype == QEvent.MouseButtonRelease
                    and event.button() == Qt.LeftButton
                ):
                    self._on_release(QPointF(point))
        return super().eventFilter(obj, event)
