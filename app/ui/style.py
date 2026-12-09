"""全局界面样式（Windows 11 浅色风格）。"""

from __future__ import annotations

import tempfile
from pathlib import Path

from PIL import Image, ImageDraw

from ..paths import APP_DIR

ASSETS_DIR = APP_DIR / "assets"

STYLESHEET = """
QWidget {
    font-family: "Segoe UI Variable Text", "Segoe UI", "Microsoft YaHei UI",
                 "Microsoft YaHei", sans-serif;
    font-size: 13px;
    color: #1b1b1b;
}
QMainWindow, QDialog { background: #f3f3f3; }

QMenuBar {
    background: #f3f3f3;
    border-bottom: 1px solid #e5e5e5;
    padding: 2px 4px;
}
QMenuBar::item {
    background: transparent;
    padding: 6px 12px;
    border-radius: 4px;
}
QMenuBar::item:selected { background: #e8e8e8; }
QMenuBar::item:pressed { background: #dedede; }

QMenu {
    background: #f9f9f9;
    border: 1px solid #dcdcdc;
    border-radius: 8px;
    padding: 6px;
}
QMenu::item { padding: 7px 28px 7px 14px; border-radius: 4px; }
QMenu::item:selected { background: #e5f1fb; color: #1b1b1b; }
QMenu::separator { height: 1px; background: #e5e5e5; margin: 4px 6px; }

QGroupBox {
    background: #ffffff;
    border: 1px solid #e3e3e3;
    border-radius: 8px;
    margin-top: 18px;
    padding: 14px 14px 12px 14px;
    font-weight: 600;
}
QGroupBox::title {
    subcontrol-origin: margin;
    left: 12px;
    padding: 0 4px;
    color: #1b1b1b;
}

QLineEdit, QPlainTextEdit, QSpinBox, QDoubleSpinBox, QComboBox, QFontComboBox {
    background: #fbfbfb;
    border: 1px solid #d6d6d6;
    border-bottom: 1px solid #c8c8c8;
    border-radius: 4px;
    padding: 5px 8px;
    min-height: 20px;
    selection-background-color: #005fb8;
}
QLineEdit:focus, QPlainTextEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus,
QComboBox:focus, QFontComboBox:focus {
    background: #ffffff;
    border: 1px solid #005fb8;
}
QLineEdit:disabled, QPlainTextEdit:disabled, QSpinBox:disabled,
QDoubleSpinBox:disabled, QComboBox:disabled, QFontComboBox:disabled {
    background: #f5f5f5;
    color: #9a9a9a;
    border-color: #e5e5e5;
}

/* 自定义样式会隐藏 QSpinBox 的原生箭头，这里显式补齐按钮和箭头图片。 */
QSpinBox, QDoubleSpinBox { padding-right: 24px; }
QSpinBox::up-button, QDoubleSpinBox::up-button {
    subcontrol-origin: border;
    subcontrol-position: top right;
    width: 20px;
    height: 14px;
    background: #fbfbfb;
    border-left: 1px solid #d6d6d6;
    border-top-right-radius: 4px;
}
QSpinBox::down-button, QDoubleSpinBox::down-button {
    subcontrol-origin: border;
    subcontrol-position: bottom right;
    width: 20px;
    height: 14px;
    background: #fbfbfb;
    border-left: 1px solid #d6d6d6;
    border-bottom-right-radius: 4px;
}
QSpinBox::up-button:hover, QDoubleSpinBox::up-button:hover,
QSpinBox::down-button:hover, QDoubleSpinBox::down-button:hover {
    background: #ededed;
}
QSpinBox::up-button:pressed, QDoubleSpinBox::up-button:pressed,
QSpinBox::down-button:pressed, QDoubleSpinBox::down-button:pressed {
    background: #e0e0e0;
}
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {
    image: url("@SPIN_UP@");
    width: 10px;
    height: 10px;
}
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {
    image: url("@SPIN_DOWN@");
    width: 10px;
    height: 10px;
}
QSpinBox::up-arrow:disabled, QSpinBox::up-arrow:off,
QDoubleSpinBox::up-arrow:disabled, QDoubleSpinBox::up-arrow:off {
    image: url("@SPIN_UP_DISABLED@");
}
QSpinBox::down-arrow:disabled, QSpinBox::down-arrow:off,
QDoubleSpinBox::down-arrow:disabled, QDoubleSpinBox::down-arrow:off {
    image: url("@SPIN_DOWN_DISABLED@");
}

QPushButton {
    background: #fdfdfd;
    border: 1px solid #d6d6d6;
    border-bottom-color: #c2c2c2;
    border-radius: 4px;
    padding: 6px 14px;
    min-height: 20px;
}
QPushButton:hover { background: #f5f5f5; }
QPushButton:pressed { background: #ededed; }
QPushButton:disabled {
    color: #9a9a9a;
    background: #f5f5f5;
    border-color: #e5e5e5;
}
QPushButton#primary {
    background: #005fb8;
    border: 1px solid #005fb8;
    color: #ffffff;
    font-weight: 600;
}
QPushButton#primary:hover { background: #1a6fc4; border-color: #1a6fc4; }
QPushButton#primary:pressed { background: #004c96; border-color: #004c96; }
QPushButton#primary:disabled {
    background: #c3d9f0;
    border-color: #c3d9f0;
    color: #f5f5f5;
}
QPushButton#nudge { padding: 2px; font-size: 15px; }

QListWidget {
    background: #ffffff;
    border: 1px solid #e3e3e3;
    border-radius: 8px;
    padding: 4px;
}
QListWidget::item { padding: 7px 10px; border-radius: 4px; }
QListWidget::item:hover { background: #f0f0f0; }
QListWidget::item:selected { background: #e5f1fb; color: #1b1b1b; }

QTabWidget::pane { border: none; background: transparent; }
QTabBar::tab {
    background: transparent;
    color: #5a5a5a;
    padding: 8px 16px;
    margin-right: 4px;
    border-bottom: 2px solid transparent;
}
QTabBar::tab:hover { background: #eaeaea; }
QTabBar::tab:selected {
    color: #1b1b1b;
    border-bottom: 2px solid #005fb8;
    font-weight: 600;
}

QCheckBox, QRadioButton { spacing: 7px; }

QScrollArea { border: none; background: transparent; }
QScrollArea > QWidget > QWidget { background: transparent; }
QSplitter::handle { background: transparent; }
QWidget#footerBar { background: #f3f3f3; border-top: 1px solid #e3e3e3; }

QScrollBar:vertical { background: transparent; width: 12px; margin: 2px; }
QScrollBar::handle:vertical {
    background: #c8c8c8;
    min-height: 24px;
    border-radius: 4px;
}
QScrollBar::handle:vertical:hover { background: #a8a8a8; }
QScrollBar:horizontal { background: transparent; height: 12px; margin: 2px; }
QScrollBar::handle:horizontal {
    background: #c8c8c8;
    min-width: 24px;
    border-radius: 4px;
}
QScrollBar::handle:horizontal:hover { background: #a8a8a8; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }

QStatusBar {
    background: #f3f3f3;
    color: #5f5f5f;
    border-top: 1px solid #e3e3e3;
}
QToolTip {
    background: #2b2b2b;
    color: #ffffff;
    border: 1px solid #2b2b2b;
    padding: 5px 8px;
    border-radius: 4px;
}
QLabel#pageTitle { font-size: 22px; font-weight: 600; color: #1b1b1b; }
QLabel#pageSubtitle { color: #6b6b6b; font-size: 12px; }
QPlainTextEdit#logView {
    background: #fbfbfb;
    font-family: "Cascadia Mono", Consolas, "Microsoft YaHei UI", monospace;
}
"""


def _write_arrow(path: Path, points, color: tuple[int, int, int, int]) -> None:
    image = Image.new("RGBA", (24, 24), (0, 0, 0, 0))
    ImageDraw.Draw(image).polygon(points, fill=color)
    image.save(path)


def _ensure_spin_arrows() -> dict[str, str]:
    """生成上下箭头图片，返回 QSS 用的绝对路径。"""
    try:
        ASSETS_DIR.mkdir(parents=True, exist_ok=True)
        assets_dir = ASSETS_DIR
    except OSError:
        assets_dir = Path(tempfile.gettempdir()) / "AutoWatermark_assets"
        try:
            assets_dir.mkdir(parents=True, exist_ok=True)
        except OSError:
            return {}
    files = {
        "@SPIN_UP@": ("spin_up.png", [(5, 16), (19, 16), (12, 7)], (52, 52, 52, 255)),
        "@SPIN_DOWN@": ("spin_down.png", [(5, 8), (19, 8), (12, 17)], (52, 52, 52, 255)),
        "@SPIN_UP_DISABLED@": (
            "spin_up_disabled.png",
            [(5, 16), (19, 16), (12, 7)],
            (165, 165, 165, 255),
        ),
        "@SPIN_DOWN_DISABLED@": (
            "spin_down_disabled.png",
            [(5, 8), (19, 8), (12, 17)],
            (165, 165, 165, 255),
        ),
    }
    paths: dict[str, str] = {}
    for token, (filename, points, color) in files.items():
        path = assets_dir / filename
        try:
            _write_arrow(path, points, color)
            paths[token] = path.as_posix()
        except OSError:
            paths[token] = ""
    return paths


def apply_theme(app) -> None:
    app.setStyle("Fusion")
    stylesheet = STYLESHEET
    paths = _ensure_spin_arrows()
    for token in (
        "@SPIN_UP@",
        "@SPIN_DOWN@",
        "@SPIN_UP_DISABLED@",
        "@SPIN_DOWN_DISABLED@",
    ):
        stylesheet = stylesheet.replace(token, paths.get(token, ""))
    app.setStyleSheet(stylesheet)
