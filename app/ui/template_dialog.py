"""水印模板编辑窗口（从「模板编辑器」菜单打开）。"""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtGui import QGuiApplication, QIcon
from PySide6.QtWidgets import QDialog, QDialogButtonBox, QStatusBar, QVBoxLayout

from ..store import Store
from ..version import LOGO_PATH, WINDOW_TITLE
from .template_page import TemplatePage


class TemplateEditorDialog(QDialog):
    templates_changed = Signal()

    def __init__(self, store: Store, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"水印模板编辑 - {WINDOW_TITLE}")
        if LOGO_PATH.is_file():
            self.setWindowIcon(QIcon(str(LOGO_PATH)))
        self.setSizeGripEnabled(True)

        screen = parent.screen() if parent is not None else QGuiApplication.primaryScreen()
        if screen is not None:
            available = screen.availableGeometry()
            self.resize(
                min(1400, int(available.width() * 0.94)),
                min(880, int(available.height() * 0.9)),
            )
        else:
            self.resize(1280, 800)
        self.setMinimumSize(1000, 620)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 8)

        self.page = TemplatePage(store)
        self.page.templates_changed.connect(self.templates_changed)
        layout.addWidget(self.page, 1)

        self._status_bar = QStatusBar()
        self._status_bar.setSizeGripEnabled(False)
        layout.addWidget(self._status_bar)

        self.buttons = QDialogButtonBox(QDialogButtonBox.Close)
        self.buttons.button(QDialogButtonBox.Close).setText("关闭")
        self.buttons.rejected.connect(self.close)
        layout.addWidget(self.buttons)

        # 关闭、Esc、标题栏 X 都先询问是否有未保存修改；不再自动保存。
        self._close_confirmed = False

    def statusBar(self) -> QStatusBar:
        return self._status_bar

    def closeEvent(self, event) -> None:
        if not self._close_confirmed and not self.page.maybe_save():
            event.ignore()
            return
        self._close_confirmed = True
        super().closeEvent(event)

    def reject(self) -> None:
        if not self._close_confirmed and not self.page.maybe_save():
            return
        self._close_confirmed = True
        super().reject()
