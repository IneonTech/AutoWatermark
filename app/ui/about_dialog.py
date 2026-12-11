"""关于窗口。"""

from __future__ import annotations

import json
import re
from pathlib import Path

from PySide6.QtCore import QTimer, Qt, QUrl
from PySide6.QtGui import QDesktopServices, QPixmap
from PySide6.QtNetwork import (
    QNetworkAccessManager,
    QNetworkReply,
    QNetworkRequest,
)
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
)

from ..version import APP_NAME, LOGO_PATH, VERSION

RELEASES_API = "https://api.github.com/repos/IneonTech/AutoWatermark/releases/latest"
RELEASES_PAGE = "https://github.com/IneonTech/AutoWatermark/releases"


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

        bottom = QHBoxLayout()
        bottom.addStretch(1)
        self.update_button = QPushButton("检测更新")
        self.update_button.setToolTip("从 GitHub Releases 检查最新版本")
        self.update_button.clicked.connect(self._check_updates)
        close_button = QPushButton("关闭")
        close_button.clicked.connect(self.reject)
        bottom.addWidget(self.update_button)
        bottom.addWidget(close_button)
        layout.addLayout(bottom)

        self._update_manager = QNetworkAccessManager(self)
        self._update_reply = None
        self._update_timed_out = False
        self._update_timer = QTimer(self)
        self._update_timer.setSingleShot(True)
        self._update_timer.setInterval(15000)
        self._update_timer.timeout.connect(self._on_update_timeout)

    @staticmethod
    def _version_tuple(text: str) -> tuple[int, ...]:
        parts = re.findall(r"\d+", str(text or ""))
        return tuple(int(part) for part in parts) if parts else (0,)

    def _check_updates(self) -> None:
        if self._update_reply is not None:
            return
        self.update_button.setEnabled(False)
        self.update_button.setText("检测中…")
        self._update_timed_out = False
        request = QNetworkRequest(QUrl(RELEASES_API))
        request.setRawHeader(b"User-Agent", b"AutoWatermark")
        request.setRawHeader(b"Accept", b"application/vnd.github+json")
        reply = self._update_manager.get(request)
        self._update_reply = reply
        reply.finished.connect(self._on_update_finished)
        self._update_timer.start()

    def _on_update_timeout(self) -> None:
        if self._update_reply is not None:
            self._update_timed_out = True
            self._update_reply.abort()

    def _on_update_finished(self) -> None:
        self._update_timer.stop()
        reply = self._update_reply
        self._update_reply = None
        self.update_button.setEnabled(True)
        self.update_button.setText("检测更新")
        if reply is None:
            return

        timed_out = self._update_timed_out
        self._update_timed_out = False
        if timed_out:
            reply.deleteLater()
            QMessageBox.warning(
                self,
                "检测更新",
                "连接 GitHub 超时，请检查网络后重试。",
            )
            return

        if reply.error() != QNetworkReply.NoError:
            message = reply.errorString()
            reply.deleteLater()
            QMessageBox.warning(
                self,
                "检测更新",
                f"无法获取 GitHub Release 信息：\n{message}\n\n"
                f"也可以手动打开：{RELEASES_PAGE}",
            )
            return

        raw = bytes(reply.readAll()).decode("utf-8", errors="replace")
        reply.deleteLater()
        try:
            release = json.loads(raw)
        except ValueError:
            QMessageBox.warning(self, "检测更新", "GitHub 返回的数据无法解析。")
            return
        if not isinstance(release, dict):
            QMessageBox.warning(self, "检测更新", "GitHub 返回的数据格式异常。")
            return

        tag = str(release.get("tag_name") or release.get("name") or "").strip()
        if not tag:
            QMessageBox.warning(self, "检测更新", "最新 Release 缺少版本号。")
            return
        page = str(release.get("html_url") or RELEASES_PAGE)

        if self._version_tuple(tag) > self._version_tuple(VERSION):
            box = QMessageBox(self)
            box.setWindowTitle("发现新版本")
            box.setIcon(QMessageBox.Information)
            box.setText(f"发现新版本：{tag}")
            box.setInformativeText(
                f"当前版本：v{VERSION}\n是否打开 GitHub Release 下载页面？"
            )
            open_btn = box.addButton("打开下载页面", QMessageBox.ActionRole)
            box.addButton("关闭", QMessageBox.RejectRole)
            box.exec()
            clicked = box.clickedButton()
            if clicked is not None and box.buttonRole(clicked) == QMessageBox.ActionRole:
                QDesktopServices.openUrl(QUrl(page))
        else:
            QMessageBox.information(
                self,
                "检查更新",
                f"当前已是最新版本（v{VERSION}）。",
            )
