"""卡片编辑画布的标尺。"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QGridLayout, QLabel, QSizePolicy, QWidget

RULER_WIDTH = 28
RULER_HEIGHT = 24


class Ruler(QWidget):
    """顶部/左侧标尺，刻度使用卡片设计像素坐标。"""

    def __init__(self, canvas, horizontal: bool, parent=None):
        super().__init__(parent)
        self.canvas = canvas
        self.horizontal = horizontal
        if horizontal:
            self.setFixedHeight(RULER_HEIGHT)
            self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        else:
            self.setFixedWidth(RULER_WIDTH)
            self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Expanding)
        self.setAttribute(Qt.WA_OpaquePaintEvent, True)
        self.setToolTip("从标尺拖出参考线；右键参考线可删除")
        self._dragging_guide = False
        canvas.view_changed.connect(self.update)

    @staticmethod
    def _major_step(scale: float) -> int:
        for step in (10, 20, 25, 50, 100, 200, 250, 500, 1000, 2000, 5000):
            if step * scale >= 55:
                return step
        return 10000

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#f7f7f7"))
        painter.setPen(QPen(QColor("#d6d6d6"), 1))
        if self.horizontal:
            painter.drawLine(0, self.height() - 1, self.width(), self.height() - 1)
        else:
            painter.drawLine(self.width() - 1, 0, self.width() - 1, self.height())

        scene = self.canvas.scene()
        if scene is None:
            painter.end()
            return
        scene_rect = scene.sceneRect()
        if scene_rect.isEmpty():
            painter.end()
            return

        scale = abs(self.canvas.transform().m11())
        if scale <= 0.001:
            painter.end()
            return

        major = self._major_step(scale)
        minor = max(1, major // 5)
        font = QFont("Segoe UI")
        font.setPixelSize(8)
        painter.setFont(font)
        painter.setRenderHint(QPainter.TextAntialiasing, True)
        tick_color = QColor("#a3a3a3")
        text_color = QColor("#666666")

        if self.horizontal:
            height = self.height()
            for value in range(0, int(scene_rect.width()) + minor, minor):
                x = round(self.canvas.mapFromScene(QPointF(value, 0)).x())
                if x < -1 or x > self.width() + 1:
                    continue
                tick = 7 if value % major == 0 else 4
                painter.setPen(QPen(tick_color, 1))
                painter.drawLine(x, height - tick, x, height - 1)
                if value % major == 0:
                    painter.setPen(text_color)
                    painter.drawText(
                        QRectF(x + 2, 1, 58, height - 7),
                        Qt.AlignLeft | Qt.AlignTop,
                        str(value),
                    )
        else:
            width = self.width()
            for value in range(0, int(scene_rect.height()) + minor, minor):
                y = round(self.canvas.mapFromScene(QPointF(0, value)).y())
                if y < -1 or y > self.height() + 1:
                    continue
                tick = 7 if value % major == 0 else 4
                painter.setPen(QPen(tick_color, 1))
                painter.drawLine(width - tick, y, width - 1, y)
                if value % major == 0:
                    painter.setPen(text_color)
                    painter.drawText(
                        QRectF(1, y - 6, width - 5, 12),
                        Qt.AlignCenter,
                        str(value),
                    )

        painter.end()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.LeftButton and self.canvas.template is not None:
            self._dragging_guide = True
            self.canvas.begin_ruler_guide(self.horizontal)
            self.canvas.update_ruler_guide_drag(event.globalPosition().toPoint())
            self.setCursor(
                Qt.SizeVerCursor if self.horizontal else Qt.SizeHorCursor
            )
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._dragging_guide:
            self.canvas.update_ruler_guide_drag(event.globalPosition().toPoint())
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if self._dragging_guide:
            self._dragging_guide = False
            self.canvas.commit_ruler_guide()
            self.unsetCursor()
            event.accept()
            return
        super().mouseReleaseEvent(event)


class CanvasArea(QWidget):
    """把画布和顶部/左侧标尺组合在一起。"""

    def __init__(self, canvas, parent=None):
        super().__init__(parent)
        self.canvas = canvas
        self.h_ruler = Ruler(canvas, True)
        self.v_ruler = Ruler(canvas, False)

        corner = QLabel("px")
        corner.setAlignment(Qt.AlignCenter)
        corner.setFixedSize(RULER_WIDTH, RULER_HEIGHT)
        corner.setStyleSheet(
            "background: #f7f7f7; color: #999999; font-size: 9px;"
            " border-right: 1px solid #d6d6d6; border-bottom: 1px solid #d6d6d6;"
        )

        grid = QGridLayout(self)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(0)
        grid.addWidget(corner, 0, 0)
        grid.addWidget(self.h_ruler, 0, 1)
        grid.addWidget(self.v_ruler, 1, 0)
        grid.addWidget(canvas, 1, 1)
        grid.setRowStretch(1, 1)
        grid.setColumnStretch(1, 1)
