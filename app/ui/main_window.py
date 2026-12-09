"""主窗口：默认进入批量处理，模板编辑器与「菜单」并列。"""

from __future__ import annotations

from PySide6.QtGui import QAction, QGuiApplication, QIcon, QKeySequence
from PySide6.QtWidgets import QMainWindow, QMessageBox

from ..settings import AppSettings
from ..store import Store
from ..version import APP_NAME, LOGO_PATH, WINDOW_TITLE
from .about_dialog import AboutDialog
from .batch_page import BatchPage
from .settings_dialog import SettingsDialog
from .template_dialog import TemplateEditorDialog


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(WINDOW_TITLE)
        if LOGO_PATH.is_file():
            self.setWindowIcon(QIcon(str(LOGO_PATH)))
        screen = QGuiApplication.primaryScreen()
        if screen is not None:
            available = screen.availableGeometry()
            self.resize(
                640,
                min(880, int(available.height() * 0.9)),
            )
        else:
            self.resize(640, 820)
        self.setMinimumSize(640, 560)

        self.store = Store()
        self.batch_page = BatchPage(self.store)
        self.setCentralWidget(self.batch_page)

        self._build_menu()
        self.batch_page.edit_templates_requested.connect(self._open_template_editor)
        self.statusBar().showMessage(f"{WINDOW_TITLE} 就绪")

    def _build_menu(self) -> None:
        settings_menu = self.menuBar().addMenu("菜单")
        batch_settings = QAction("批量处理设置…", self)
        batch_settings.triggered.connect(self._open_settings)
        settings_menu.addAction(batch_settings)

        settings_menu.addSeparator()
        about_action = QAction(f"关于 {APP_NAME}…", self)
        about_action.triggered.connect(self._show_about)
        settings_menu.addAction(about_action)

        template_menu = self.menuBar().addMenu("模板编辑器")
        edit_templates = QAction("打开模板编辑器…", self)
        edit_templates.setShortcut(QKeySequence("Ctrl+T"))
        edit_templates.triggered.connect(self._open_template_editor)
        template_menu.addAction(edit_templates)

    def _open_template_editor(self) -> None:
        dialog = TemplateEditorDialog(self.store, self)
        dialog.templates_changed.connect(self.batch_page.reload_templates)
        dialog.exec()
        self.batch_page.reload_templates()

    def _show_about(self) -> None:
        AboutDialog(self.store.root, self).exec()

    def _open_settings(self) -> None:
        dialog = SettingsDialog(AppSettings.load(), self)
        if not dialog.exec():
            return
        settings = dialog.result_settings()
        settings.save()
        self.batch_page.apply_settings(settings)
        if settings.multithread:
            message = f"已保存：多线程（{settings.thread_count} 线程）"
        else:
            message = "已保存：单线程"
        self.statusBar().showMessage(message, 5000)

    def closeEvent(self, event) -> None:
        worker = self.batch_page.worker
        if worker is not None and worker.isRunning():
            QMessageBox.warning(self, "正在处理", "图片正在处理中，请等待完成后再关闭程序。")
            event.ignore()
            return
        event.accept()
