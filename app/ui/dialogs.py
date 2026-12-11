"""对话框：新建模板、图片预览。"""

from __future__ import annotations

from PIL import Image, ImageDraw
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QImage, QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QColorDialog,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)


def pil_to_pixmap(image) -> QPixmap:
    """直接按原始像素构造 QPixmap，避免每次预览都做 PNG 编码。"""
    if image.mode not in ("RGB", "RGBA"):
        image = image.convert("RGBA")
    if image.mode == "RGBA":
        data = image.tobytes("raw", "RGBA")
        qimage = QImage(
            data, image.width, image.height, image.width * 4, QImage.Format_RGBA8888
        )
    else:
        data = image.tobytes("raw", "RGB")
        qimage = QImage(
            data, image.width, image.height, image.width * 3, QImage.Format_RGB888
        )
    # QImage 不拥有 data 内存，copy 一份再转 QPixmap
    return QPixmap.fromImage(qimage.copy())


class NewTemplateDialog(QDialog):
    def __init__(self, default_name: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle("新建水印模板")
        self.resize(560, 330)
        self.png_path = ""
        self.color = QColor(30, 58, 95, 191)
        self._file_container: QWidget | None = None
        self._custom_container: QWidget | None = None

        layout = QVBoxLayout(self)

        name_row = QHBoxLayout()
        name_row.addWidget(QLabel("模板名称"))
        self.name_edit = QLineEdit(default_name)
        name_row.addWidget(self.name_edit, 1)
        layout.addLayout(name_row)

        self.custom_check = QCheckBox("自定义颜色和尺寸生成底版")
        layout.addWidget(self.custom_check)

        self._file_container = QWidget()
        file_row = QHBoxLayout(self._file_container)
        file_row.setContentsMargins(0, 0, 0, 0)
        file_row.addWidget(QLabel("卡片底图"))
        self.file_edit = QLineEdit()
        self.file_edit.setReadOnly(True)
        self.file_edit.setPlaceholderText("上传作为水印底图的 PNG（建议透明背景）")
        file_row.addWidget(self.file_edit, 1)
        self.btn_file = QPushButton("选择图片…")
        self.btn_file.clicked.connect(self._choose_file)
        file_row.addWidget(self.btn_file)
        layout.addWidget(self._file_container)

        self._custom_container = QWidget()
        custom_layout = QVBoxLayout(self._custom_container)
        custom_layout.setContentsMargins(0, 0, 0, 0)
        custom_layout.setSpacing(8)

        custom_row = QHBoxLayout()
        custom_row.addWidget(QLabel("底版颜色"))
        self.color_btn = QPushButton()
        self.color_btn.setFixedWidth(110)
        self.color_btn.clicked.connect(self._choose_color)
        custom_row.addWidget(self.color_btn)
        custom_row.addSpacing(18)
        custom_row.addWidget(QLabel("底版尺寸"))
        self.width_spin = QSpinBox()
        self.width_spin.setRange(200, 6000)
        self.width_spin.setValue(1200)
        custom_row.addWidget(self.width_spin)
        custom_row.addWidget(QLabel("×"))
        self.height_spin = QSpinBox()
        self.height_spin.setRange(80, 4000)
        self.height_spin.setValue(480)
        custom_row.addWidget(self.height_spin)
        custom_row.addWidget(QLabel("px"))
        custom_row.addStretch(1)
        custom_layout.addLayout(custom_row)

        opacity_row = QHBoxLayout()
        opacity_row.addWidget(QLabel("透明度"))
        self.opacity_slider = QSlider(Qt.Horizontal)
        self.opacity_slider.setRange(0, 100)
        self.opacity_slider.setValue(25)
        self.opacity_slider.setMinimumWidth(220)
        self.opacity_slider.setToolTip("0% 为完全不透明，100% 为完全透明")
        opacity_row.addWidget(self.opacity_slider, 1)
        self.opacity_value = QLabel("25% 透明")
        self.opacity_value.setMinimumWidth(70)
        opacity_row.addWidget(self.opacity_value)
        custom_layout.addLayout(opacity_row)
        layout.addWidget(self._custom_container)

        self.opacity_slider.valueChanged.connect(self._on_opacity_changed)

        tip = QLabel(
            "提示：卡片会按「模板设置」里的相对宽度缩放到照片上，"
            "文字在卡片内拖动定位。自定义底版会生成纯色圆角卡片。"
        )
        tip.setWordWrap(True)
        tip.setStyleSheet("color: #666;")
        layout.addWidget(tip)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setText("创建")
        buttons.button(QDialogButtonBox.Cancel).setText("取消")
        buttons.accepted.connect(self._validate)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        self.custom_check.toggled.connect(self._update_mode)
        self._update_color_button()
        self._update_mode(False)

    @property
    def template_name(self) -> str:
        return self.name_edit.text().strip()

    @property
    def custom_mode(self) -> bool:
        return self.custom_check.isChecked()

    def _update_mode(self, custom: bool) -> None:
        if self._file_container is not None:
            self._file_container.setVisible(not custom)
        if self._custom_container is not None:
            self._custom_container.setVisible(custom)

    def _choose_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "选择水印底图",
            "",
            "图片 (*.png *.jpg *.jpeg *.webp *.bmp);;所有文件 (*)",
        )
        if path:
            self.png_path = path
            self.file_edit.setText(path)

    def _choose_color(self) -> None:
        color = QColorDialog.getColor(
            self.color, self, "选择底版颜色", QColorDialog.ShowAlphaChannel
        )
        if color.isValid():
            self.color = color
            value = round((1 - color.alpha() / 255) * 100)
            self.opacity_slider.blockSignals(True)
            self.opacity_slider.setValue(value)
            self.opacity_slider.blockSignals(False)
            self.opacity_value.setText(f"{value}% 透明")
            self._update_color_button()

    def _on_opacity_changed(self, value: int) -> None:
        alpha = round(255 * (1 - value / 100))
        self.color.setAlpha(alpha)
        self.opacity_value.setText(f"{value}% 透明")
        self._update_color_button()

    def _update_color_button(self) -> None:
        color = self.color
        r, g, b, a = color.red(), color.green(), color.blue(), color.alpha()
        luma = 0.299 * r + 0.587 * g + 0.114 * b
        fg = "#000000" if luma > 150 else "#ffffff"
        self.color_btn.setText(color.name().upper())
        self.color_btn.setStyleSheet(
            f"background-color: rgba({r}, {g}, {b}, {a}); color: {fg};"
            " border: 1px solid #c8c8c8; border-radius: 4px; padding: 4px 8px;"
        )
        self.color_btn.setToolTip(
            f"RGBA：{r}, {g}, {b}, {a}（Alpha {a} 为透明度）"
        )

    def make_card_image(self) -> Image.Image:
        width = int(self.width_spin.value())
        height = int(self.height_spin.value())
        color = self.color
        image = Image.new("RGBA", (width, height), (0, 0, 0, 0))
        radius = max(0, min(28, width // 12, height // 6))
        ImageDraw.Draw(image).rounded_rectangle(
            [0, 0, width - 1, height - 1],
            radius=radius,
            fill=(color.red(), color.green(), color.blue(), color.alpha()),
        )
        return image

    def _validate(self) -> None:
        if not self.template_name:
            QMessageBox.warning(self, "缺少名称", "请填写模板名称。")
            return
        if self.custom_mode:
            if self.color.alpha() <= 0:
                QMessageBox.warning(
                    self, "颜色无效", "透明度不能为 100%（底版会完全不可见）。"
                )
                return
            self.accept()
            return
        if not self.png_path:
            QMessageBox.warning(self, "缺少底图", "请选择一张 PNG 作为水印底图。")
            return
        self.accept()


class ImagePreviewDialog(QDialog):
    def __init__(self, title: str, image, parent=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(900, 720)

        pix = pil_to_pixmap(image)
        if pix.width() > 1000:
            pix = pix.scaledToWidth(1000, Qt.SmoothTransformation)

        label = QLabel()
        label.setPixmap(pix)
        label.setAlignment(Qt.AlignCenter)

        scroll = QScrollArea()
        scroll.setWidget(label)
        scroll.setWidgetResizable(False)
        scroll.setAlignment(Qt.AlignCenter)

        layout = QVBoxLayout(self)
        hint = QLabel("此窗口为只读预览；拖动水印请到「模板编辑器」的「照片预览」页")
        hint.setStyleSheet("color: #666;")
        hint.setWordWrap(True)
        layout.addWidget(hint)
        layout.addWidget(scroll, 1)

        buttons = QDialogButtonBox(QDialogButtonBox.Close)
        buttons.button(QDialogButtonBox.Close).setText("关闭")
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
