"""关于窗口。"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFrame,
    QLabel,
    QVBoxLayout,
)

from ..version import APP_NAME, LOGO_PATH, VERSION


class AboutDialog(QDialog):
    def __init__(self, templates_dir: Path, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"关于 {APP_NAME}")
        self.setMinimumWidth(460)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 24, 28, 18)
        layout.setSpacing(6)

        if LOGO_PATH.is_file():
            pix = QPixmap(str(LOGO_PATH))
            if not pix.isNull():
                logo = QLabel()
                logo.setPixmap(
                    pix.scaled(
                        120, 120, Qt.KeepAspectRatio, Qt.SmoothTransformation
                    )
                )
                logo.setAlignment(Qt.AlignCenter)
                layout.addWidget(logo)

        name = QLabel(APP_NAME)
        name.setAlignment(Qt.AlignCenter)
        name.setStyleSheet("font-size: 26px; font-weight: bold; color: #1b2a3d;")
        layout.addWidget(name)

        version = QLabel(f"版本 {VERSION}")
        version.setAlignment(Qt.AlignCenter)
        version.setStyleSheet("color: #7a889a;")
        layout.addWidget(version)

        self.creator_label = QLabel("项目创作者：Spoon")
        self.creator_label.setAlignment(Qt.AlignCenter)
        self.creator_label.setStyleSheet("color: #4a5a6a;")
        layout.addWidget(self.creator_label)

        self.project_link = QLabel(
            '<a href="https://github.com/IneonTech/AutoWatermark" '
            'style="color: #005fb8; text-decoration: underline;">项目地址</a>'
        )
        self.project_link.setAlignment(Qt.AlignCenter)
        self.project_link.setTextFormat(Qt.RichText)
        self.project_link.setOpenExternalLinks(True)
        self.project_link.setTextInteractionFlags(
            Qt.LinksAccessibleByMouse | Qt.LinksAccessibleByKeyboard
        )
        self.project_link.setToolTip("https://github.com/IneonTech/AutoWatermark")
        layout.addWidget(self.project_link)

        description = QLabel(
            "批量图片水印工具\n上传 PNG 卡片作为底图，在照片上排版时间并批量套用"
        )
        description.setAlignment(Qt.AlignCenter)
        description.setWordWrap(True)
        layout.addWidget(description)

        line = QFrame()
        line.setFrameShape(QFrame.HLine)
        line.setFrameShadow(QFrame.Sunken)
        layout.addWidget(line)

        info = QLabel(
            f"技术栈：Python 3.12 · PySide6 · Pillow\n模板目录：{templates_dir}"
        )
        info.setWordWrap(True)
        info.setTextInteractionFlags(Qt.TextSelectableByMouse)
        info.setStyleSheet("color: #666;")
        layout.addWidget(info)

        buttons = QDialogButtonBox(QDialogButtonBox.Close)
        buttons.button(QDialogButtonBox.Close).setText("关闭")
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
