"""批量处理页：选目录、选模板、输入时间、输出。"""

from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path

from PIL import Image
from PySide6.QtCore import QDate, Qt, QThread, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDateEdit,
    QFileDialog,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from .. import models, rendering, timeparse
from ..settings import AppSettings
from ..store import Store
from .template_info_dialog import TemplateInfoDialog

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".bmp", ".webp", ".tif", ".tiff"}


def natural_key(name: str) -> list:
    return [int(part) if part.isdigit() else part.lower() for part in re.split(r"(\d+)", name)]


def list_images(folder: Path) -> list[Path]:
    try:
        files = [p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in IMAGE_EXTS]
    except OSError:
        return []
    return sorted(files, key=lambda p: natural_key(p.name))


_QUALITY_LEVELS = {
    "low": (70, 2),
    "medium": (85, 1),
    "high": (95, 0),
}


def save_image(image: Image.Image, dest: Path, quality: str = "high") -> None:
    ext = dest.suffix.lower()
    jpeg_quality, subsampling = _QUALITY_LEVELS.get(quality, _QUALITY_LEVELS["high"])
    if ext in (".jpg", ".jpeg"):
        image.convert("RGB").save(
            dest, quality=jpeg_quality, subsampling=subsampling
        )
    elif ext == ".webp":
        image.save(dest, quality=jpeg_quality)
    else:
        image.save(dest)


class BatchWorker(QThread):
    progressed = Signal(int, int, str)
    done = Signal(str, str)  # (摘要, 失败明细)

    def __init__(self, task: dict, parent=None):
        super().__init__(parent)
        self.task = task

    def run(self) -> None:  # noqa: D401
        task = self.task
        total = task["count"]
        threads = max(1, int(task.get("threads", 1)))
        template: models.Template = task["template"]
        times = task["times"]
        rel_dirs = task.get("rel_dirs") or []

        def process(index: int) -> tuple[str, str]:
            try:
                path: Path = task["images"][index]
                rel = rel_dirs[index] if index < len(rel_dirs) else ""
                raw = times[index] if times and index < len(times) else None
                if raw:
                    time_text = timeparse.format_time(raw, template.time_format)
                else:
                    mtime = datetime.fromtimestamp(path.stat().st_mtime)
                    try:
                        time_text = mtime.strftime(
                            template.time_format or models.DEFAULT_TIME_FORMAT
                        )
                    except ValueError:
                        time_text = mtime.strftime(models.DEFAULT_TIME_FORMAT)

                values = {"time": time_text, "name": task["name"], "remark": task["remark"]}
                with Image.open(path) as im:
                    im.load()
                    out = rendering.apply_watermark(im, template, task["tpl_dir"], values)

                if task["overwrite"]:
                    dest = path
                else:
                    dest = (
                        task["out_dir"] / rel / path.name
                        if rel
                        else task["out_dir"] / path.name
                    )
                    dest.parent.mkdir(parents=True, exist_ok=True)
                save_image(out, dest, task.get("quality", "high"))
                display = f"{rel}/{path.name}" if rel else path.name
                return display, ""
            except Exception as exc:  # noqa: BLE001
                images = task["images"]
                name = images[index].name if index < len(images) else f"#{index}"
                rel = rel_dirs[index] if index < len(rel_dirs) else ""
                if rel:
                    name = f"{rel}/{name}"
                return name, str(exc)

        saved = 0
        errors: list[str] = []
        finished = 0
        with ThreadPoolExecutor(max_workers=threads) as pool:
            futures = [pool.submit(process, i) for i in range(total)]
            for future in as_completed(futures):
                name, error = future.result()
                finished += 1
                if error:
                    errors.append(f"{name}: {error}")
                    self.progressed.emit(finished, total, f"失败：{name}")
                else:
                    saved += 1
                    self.progressed.emit(finished, total, name)

        summary = f"完成：成功 {saved} 张"
        if errors:
            summary += f"，失败 {len(errors)} 张"
        self.done.emit(summary, "\n".join(errors))


class BatchPage(QWidget):
    edit_templates_requested = Signal()

    def __init__(self, store: Store, parent=None):
        super().__init__(parent)
        self.store = store
        self.images: list[Path] = []
        self.source_dir: Path | None = None
        self.worker: BatchWorker | None = None
        self._last_out_dir: Path | None = None
        self._settings = AppSettings.load()
        self.mode = "flat"  # flat：当前目录图片；subfolders：子文件夹名作为时间
        self._auto_times: list[str] = []
        self._rel_dirs: list[str] = []
        self._subfolder_count = 0

        self._build_ui()
        self._connect_signals()
        self.reload_templates()
        self.apply_settings(self._settings)

    # ---------- UI ----------

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        root.addWidget(scroll, 1)

        holder = QWidget()
        holder_layout = QHBoxLayout(holder)
        holder_layout.setContentsMargins(14, 14, 14, 10)
        holder_layout.addStretch(1)

        content = QWidget()
        content.setMinimumWidth(560)
        content.setMaximumWidth(820)
        lv = QVBoxLayout(content)
        lv.setContentsMargins(0, 0, 0, 0)
        lv.setSpacing(10)

        # 1. 目录
        dir_group = QGroupBox("1. 选择图片目录")
        dg = QVBoxLayout(dir_group)
        dir_row = QHBoxLayout()
        self.dir_edit = QLineEdit()
        self.dir_edit.setReadOnly(True)
        self.dir_edit.setPlaceholderText("请选择包含图片的目录")
        self.btn_dir = QPushButton("选择目录…")
        dir_row.addWidget(self.dir_edit, 1)
        dir_row.addWidget(self.btn_dir)
        dg.addLayout(dir_row)

        mode_row = QHBoxLayout()
        self.mode_title = QLabel("模式：")
        mode_row.addWidget(self.mode_title)
        self.mode_all = QRadioButton("当前文件夹图片")
        self.mode_all.setChecked(True)
        self.mode_sub = QRadioButton("子文件夹名作为时间")
        mode_row.addWidget(self.mode_all)
        mode_row.addWidget(self.mode_sub)
        mode_row.addStretch(1)
        dg.addLayout(mode_row)
        lv.addWidget(dir_group)

        # 2. 模板
        tpl_group = QGroupBox("2. 选择水印模板")
        tg = QVBoxLayout(tpl_group)
        tpl_row = QHBoxLayout()
        self.template_combo = QComboBox()
        self.template_combo.setFocusPolicy(Qt.StrongFocus)
        self.btn_edit_templates = QPushButton("模板编辑器…")
        self.btn_edit_templates.setToolTip("打开水印模板编辑窗口")
        self.btn_template_info = QPushButton("模板信息")
        self.btn_template_info.setToolTip("查看当前模板的时间格式、水印信息和位置")
        tpl_row.addWidget(self.template_combo, 1)
        tpl_row.addWidget(self.btn_edit_templates)
        tpl_row.addWidget(self.btn_template_info)
        tg.addLayout(tpl_row)
        lv.addWidget(tpl_group)

        # 3. 时间
        time_group = QGroupBox("3. 水印时间")
        tg3 = QVBoxLayout(time_group)
        count_row = QHBoxLayout()
        count_row.addWidget(QLabel("目录内容："))
        self.count_info = QLabel("未选择目录")
        self.count_info.setStyleSheet("color: #666;")
        count_row.addWidget(self.count_info)
        count_row.addStretch(1)

        self.interval_check = QCheckBox("按时间区间")
        self.interval_check.toggled.connect(self._on_interval_toggled)
        count_row.addWidget(self.interval_check)

        self.btn_import = QPushButton("导入 TXT…")
        count_row.addWidget(self.btn_import)
        tg3.addLayout(count_row)

        self.time_tabs = QTabWidget()
        self.time_tabs.tabBar().hide()

        page_text = QWidget()
        text_layout = QVBoxLayout(page_text)
        text_layout.setContentsMargins(0, 0, 0, 0)
        self.time_edit = QPlainTextEdit()
        self.time_edit.setFixedHeight(100)
        self.time_edit.setPlaceholderText("每行一张图片的时间，按文件名排序依次对应")
        self.time_edit.setToolTip(
            "支持 2026-12-08 19:48、2026年12月8日 19:48、2026-01-01，"
            "以及只写月日的 01.01（年份用本机当前年份）等写法"
        )
        text_layout.addWidget(self.time_edit)
        self.time_line_count_label = QLabel("当前输入：0 行")
        self.time_line_count_label.setStyleSheet("color: #666;")
        text_layout.addWidget(self.time_line_count_label)
        self.time_tabs.addTab(page_text, "")

        page_interval = QWidget()
        interval_layout = QVBoxLayout(page_interval)
        interval_layout.setContentsMargins(0, 0, 0, 0)

        interval_sum_row = QHBoxLayout()
        self.interval_total_label = QLabel("图片：0 张")
        self.interval_edit_total_label = QLabel("合计：0 张")
        interval_sum_row.addWidget(self.interval_total_label)
        interval_sum_row.addStretch(1)
        interval_sum_row.addWidget(self.interval_edit_total_label)
        interval_layout.addLayout(interval_sum_row)

        interval_row = QHBoxLayout()
        self.interval_start_date = QDateEdit(QDate.currentDate())
        self.interval_start_date.setCalendarPopup(True)
        self.interval_start_date.setDisplayFormat("yyyy-MM-dd")
        self.interval_start_date.setToolTip("开始日期")
        self.interval_end_date = QDateEdit(QDate.currentDate())
        self.interval_end_date.setCalendarPopup(True)
        self.interval_end_date.setDisplayFormat("yyyy-MM-dd")
        self.interval_end_date.setToolTip("结束日期")
        self.interval_per_day = QSpinBox()
        self.interval_per_day.setRange(1, 9999)
        self.interval_per_day.setValue(1)
        self.interval_per_day.setSuffix(" 张/天")
        self.interval_per_day.setToolTip("每个日期适用的图片张数")
        self.interval_with_time = QCheckBox("包含时分")
        self.interval_with_time.setToolTip("使用图片文件的时分")
        interval_row.addWidget(self.interval_start_date, 1)
        interval_row.addWidget(self.interval_end_date, 1)
        interval_row.addWidget(self.interval_per_day)
        interval_row.addWidget(self.interval_with_time)
        interval_layout.addLayout(interval_row)

        skip_row = QHBoxLayout()
        self.interval_skip_check = QCheckBox("跳过天数")
        self.interval_skip_days = QComboBox()
        for value in range(1, 11):
            self.interval_skip_days.addItem(str(value), value)
        self.interval_skip_days.setFixedWidth(70)
        self.interval_skip_days.setEnabled(False)
        self.interval_skip_check.toggled.connect(
            self.interval_skip_days.setEnabled
        )
        self.interval_skip_check.toggled.connect(self._update_interval_total)
        self.interval_skip_days.currentIndexChanged.connect(
            self._update_interval_total
        )
        skip_row.addWidget(self.interval_skip_check)
        skip_row.addWidget(self.interval_skip_days)
        skip_row.addStretch(1)
        interval_layout.addLayout(skip_row)
        interval_layout.addStretch(1)
        self.time_tabs.addTab(page_interval, "")

        tg3.addWidget(self.time_tabs)
        lv.addWidget(time_group)

        # 4. 进度与日志
        progress_group = QGroupBox("4. 处理进度")
        pg = QVBoxLayout(progress_group)
        status_row = QHBoxLayout()
        self.status_label = QLabel("就绪")
        self.mode_label = QLabel("-")
        self.mode_label.setStyleSheet("color: #666;")
        status_row.addWidget(self.status_label, 1)
        status_row.addWidget(self.mode_label)
        pg.addLayout(status_row)

        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setTextVisible(True)
        self.progress_bar.setFormat("等待开始")
        self.progress_bar.setMinimumHeight(24)
        self.progress_bar.setStyleSheet(
            "QProgressBar { border: none; border-radius: 4px;"
            " background: #e9e9e9; text-align: center; font-weight: 600;"
            " color: #1b1b1b; }"
            "QProgressBar::chunk { background-color: #005fb8; border-radius: 4px; }"
        )
        pg.addWidget(self.progress_bar)

        self.log = QPlainTextEdit()
        self.log.setObjectName("logView")
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(3000)
        self.log.setFixedHeight(105)
        pg.addWidget(self.log)
        lv.addWidget(progress_group)

        holder_layout.addWidget(content, 0)
        holder_layout.addStretch(1)
        scroll.setWidget(holder)

        # 固定底部按钮区
        footer = QWidget()
        footer.setObjectName("footerBar")
        footer_layout = QHBoxLayout(footer)
        footer_layout.setContentsMargins(16, 8, 16, 10)
        footer_layout.addStretch(1)
        footer_inner = QWidget()
        footer_inner.setMaximumWidth(820)
        fi = QHBoxLayout(footer_inner)
        fi.setContentsMargins(0, 0, 0, 0)
        self.btn_start = QPushButton("开始批量处理")
        self.btn_start.setObjectName("primary")
        self.btn_start.setMinimumHeight(38)
        fi.addWidget(self.btn_start)
        footer_layout.addWidget(footer_inner, 0)
        footer_layout.addStretch(1)
        root.addWidget(footer)

    def _connect_signals(self) -> None:
        self.btn_dir.clicked.connect(self._choose_dir)
        self.btn_import.clicked.connect(self._import_times)
        self.btn_start.clicked.connect(self._start)
        self.btn_edit_templates.clicked.connect(self.edit_templates_requested.emit)
        self.btn_template_info.clicked.connect(self._show_template_info)
        self.mode_all.toggled.connect(self._on_mode_changed)
        self.mode_sub.toggled.connect(self._on_mode_changed)
        self.time_edit.textChanged.connect(self._update_time_line_count)
        self.interval_start_date.dateChanged.connect(self._update_interval_total)
        self.interval_end_date.dateChanged.connect(self._update_interval_total)
        self.interval_per_day.valueChanged.connect(self._update_interval_total)

    # ---------- 模板 ----------

    def reload_templates(self) -> None:
        current = self.template_combo.currentText()
        names = self.store.names()
        self.template_combo.blockSignals(True)
        self.template_combo.clear()
        self.template_combo.addItems(names)
        if current in names:
            self.template_combo.setCurrentText(current)
        self.template_combo.blockSignals(False)

    def _show_template_info(self) -> None:
        name = self.template_combo.currentText().strip()
        if not name:
            QMessageBox.information(self, "还没有模板", "请先新建一个水印模板。")
            return
        try:
            template, folder = self.store.load(name)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "加载模板失败", str(exc))
            return
        TemplateInfoDialog(template, folder, self).exec()

    def _selected_template(self) -> tuple[models.Template | None, Path | None]:
        name = self.template_combo.currentText().strip()
        if not name:
            QMessageBox.information(
                self, "还没有模板", "请先在「水印模板」页新建一个水印模板。"
            )
            return None, None
        try:
            return self.store.load(name)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "加载模板失败", str(exc))
            return None, None

    # ---------- 素材 ----------

    def _choose_dir(self) -> None:
        start = str(self.source_dir) if self.source_dir else ""
        folder = QFileDialog.getExistingDirectory(self, "选择图片目录", start)
        if not folder:
            return
        self.source_dir = Path(folder)
        self.dir_edit.setText(folder)
        self._refresh_source()

        if not self.images:
            if self.mode == "subfolders":
                message = "该目录下没有包含图片的子文件夹。"
            else:
                message = "该目录下没有支持的图片（jpg / png / bmp / webp / tiff）。"
            QMessageBox.information(self, "没有图片", message)

        window = self.window()
        if hasattr(window, "statusBar"):
            if self.mode == "subfolders":
                text = (
                    f"已选择目录：{self._subfolder_count} 个子文件夹，"
                    f"{len(self.images)} 张图片"
                )
            else:
                text = f"已选择目录，共 {len(self.images)} 张图片"
            window.statusBar().showMessage(text, 5000)

    def _on_mode_changed(self, checked: bool) -> None:
        if not checked:
            return
        self.mode = "subfolders" if self.mode_sub.isChecked() else "flat"
        sub_mode = self.mode == "subfolders"
        self.time_edit.setEnabled(not sub_mode)
        self.btn_import.setEnabled(
            not sub_mode and not self.interval_check.isChecked()
        )
        self.interval_check.setVisible(not sub_mode)
        if sub_mode:
            self.time_tabs.setCurrentIndex(0)
        else:
            self.time_tabs.setCurrentIndex(
                1 if self.interval_check.isChecked() else 0
            )
        self._refresh_source()

    def _on_interval_toggled(self, checked: bool) -> None:
        if self.mode == "subfolders":
            self.time_tabs.setCurrentIndex(0)
            return
        self.btn_import.setEnabled(not checked)
        self.time_tabs.setCurrentIndex(1 if checked else 0)
        if checked:
            self._refresh_interval_info()

    def _refresh_interval_info(self) -> None:
        self.interval_total_label.setText(f"图片：{len(self.images)} 张")
        self._update_interval_total()

    def _update_interval_total(self, *_args) -> None:
        start = self.interval_start_date.date()
        end = self.interval_end_date.date()
        if end < start or not self.images:
            total = 0
        else:
            step = 1
            if self.interval_skip_check.isChecked():
                step = int(self.interval_skip_days.currentData() or 1) + 1
            days = start.daysTo(end) // step + 1
            total = min(len(self.images), days * self.interval_per_day.value())
        self.interval_edit_total_label.setText(f"合计：{total} 张")

    def _refresh_source(self) -> None:
        self.images = []
        self._auto_times = []
        self._rel_dirs = []
        self._subfolder_count = 0

        if self.source_dir is not None and self.source_dir.is_dir():
            if self.mode == "flat":
                self.images = list_images(self.source_dir)
                self._auto_times = [""] * len(self.images)
                self._rel_dirs = [""] * len(self.images)
            else:
                output_prefix = (
                    self._settings.output_folder or "水印输出"
                ).strip() or "水印输出"
                try:
                    subdirs = sorted(
                        [
                            path
                            for path in self.source_dir.iterdir()
                            if path.is_dir()
                            and not path.name.startswith(".")
                            and not path.name.startswith("水印输出")
                            and not path.name.startswith(output_prefix)
                        ],
                        key=lambda p: natural_key(p.name),
                    )
                except OSError:
                    subdirs = []
                self._subfolder_count = len(subdirs)
                for subdir in subdirs:
                    for image in list_images(subdir):
                        self.images.append(image)
                        self._auto_times.append(subdir.name)
                        self._rel_dirs.append(subdir.name)

        self._update_count_info()
        self._refresh_interval_info()

    def _update_count_info(self) -> None:
        if self.source_dir is None:
            text = "未选择目录"
        elif self.mode == "flat":
            text = f"当前目录共 {len(self.images)} 张图片"
        else:
            text = f"子文件夹 {self._subfolder_count} 个，图片 {len(self.images)} 张"
        self.count_info.setText(text)
        self.dir_edit.setToolTip(text)

    def _import_times(self) -> None:
        if self.mode == "subfolders":
            return
        path, _ = QFileDialog.getOpenFileName(
            self, "导入时间文本", "", "文本文件 (*.txt *.csv);;所有文件 (*)"
        )
        if not path:
            return
        data = Path(path).read_bytes()
        text = None
        for encoding in ("utf-8-sig", "utf-8", "gbk", "gb18030"):
            try:
                text = data.decode(encoding)
                break
            except UnicodeDecodeError:
                continue
        if text is None:
            QMessageBox.warning(self, "读取失败", "无法识别文件编码，请另存为 UTF-8 后重试。")
            return
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        if not lines:
            QMessageBox.warning(self, "内容为空", "文件里没有可用的时间行。")
            return
        self.time_edit.setPlainText("\n".join(lines))

    def _time_lines(self) -> list[str]:
        return [line.strip() for line in self.time_edit.toPlainText().splitlines() if line.strip()]

    def _update_time_line_count(self) -> None:
        self.time_line_count_label.setText(f"当前输入：{len(self._time_lines())} 行")

    # ---------- 执行 ----------

    def _start(self) -> None:
        if self.worker is not None and self.worker.isRunning():
            return
        if not self.images:
            QMessageBox.information(self, "提示", "请先选择图片目录。")
            return

        template, tpl_dir = self._selected_template()
        if template is None or tpl_dir is None:
            return

        task_images = self.images
        if self.mode == "subfolders":
            times = list(self._auto_times)
            rel_dirs = list(self._rel_dirs)
        elif self.interval_check.isChecked():
            start_date = self.interval_start_date.date()
            end_date = self.interval_end_date.date()
            if end_date < start_date:
                QMessageBox.warning(
                    self, "日期区间无效", "结束日期不能早于开始日期。"
                )
                return
            per_day = self.interval_per_day.value()
            include_time = self.interval_with_time.isChecked()
            step = 1
            if self.interval_skip_check.isChecked():
                step = int(self.interval_skip_days.currentData() or 1) + 1
            task_images = []
            times = []
            index = 0
            current = start_date
            while current <= end_date and index < len(self.images):
                for _ in range(per_day):
                    if index >= len(self.images):
                        break
                    path = self.images[index]
                    if include_time:
                        try:
                            mtime = datetime.fromtimestamp(path.stat().st_mtime)
                            time_part = mtime.strftime("%H:%M:%S")
                        except OSError:
                            time_part = "00:00:00"
                        raw = f"{current.toString('yyyy-MM-dd')} {time_part}"
                    else:
                        raw = current.toString("yyyy-MM-dd")
                    task_images.append(path)
                    times.append(raw)
                    index += 1
                current = current.addDays(step)
            if not task_images:
                QMessageBox.information(self, "没有图片", "该日期区间没有可处理的图片。")
                return
            rel_dirs = [""] * len(task_images)
        else:
            times = self._time_lines()
            if times:
                count = min(len(times), len(self.images))
                task_images = self.images[:count]
                times = times[:count]
                rel_dirs = [""] * count
            else:
                rel_dirs = [""] * len(self.images)
                answer = QMessageBox.question(
                    self,
                    "未填写时间",
                    "时间列表为空，将使用图片文件的修改时间。是否继续？",
                    QMessageBox.Yes | QMessageBox.No,
                    QMessageBox.No,
                )
                if answer != QMessageBox.Yes:
                    return

        count = len(task_images)
        if count <= 0:
            return

        overwrite = self._settings.overwrite
        out_dir = None
        if not overwrite:
            try:
                out_dir = self._make_output_dir()
            except OSError as exc:
                QMessageBox.critical(self, "创建输出目录失败", str(exc))
                return
        self._last_out_dir = out_dir if out_dir is not None else self.source_dir

        threads = self._settings.thread_count if self._settings.multithread else 1
        task = {
            "images": task_images,
            "count": count,
            "times": times,
            "template": template,
            "tpl_dir": tpl_dir,
            "name": template.default_name,
            "remark": template.default_remark,
            "overwrite": overwrite,
            "out_dir": out_dir,
            "threads": threads,
            "rel_dirs": rel_dirs,
            "quality": self._settings.image_quality,
        }

        self.log.clear()
        self.progress_bar.setRange(0, count)
        self.progress_bar.setValue(0)
        self.progress_bar.setFormat("%v / %m（%p%）")
        self.status_label.setText(f"处理中：0 / {count}")
        thread_mode = "单线程" if threads == 1 else f"{threads} 线程"
        if self.mode == "subfolders":
            source_mode = "子文件夹时间"
        elif self.interval_check.isChecked():
            source_mode = "时间区间"
        else:
            source_mode = "时间列表"
        size_mode = (
            "自动按图片面积缩放"
            if template.auto_size
            else f"固定尺寸 {template.fixed_width}px"
        )
        self.log.appendPlainText(
            f"模板：{template.name}，共 {count} 张，{source_mode}，"
            f"{thread_mode}，水印{size_mode}"
        )
        if out_dir:
            self.log.appendPlainText(f"输出目录：{out_dir}")
        else:
            self.log.appendPlainText("输出方式：直接覆盖原图")

        self._set_running(True)
        self.worker = BatchWorker(task)
        self.worker.progressed.connect(self._on_progress)
        self.worker.done.connect(self._on_done)
        self.worker.finished.connect(self._on_worker_finished)
        self.worker.start()

    def _make_output_dir(self) -> Path:
        if self.source_dir is None:
            raise OSError("未选择源目录")
        base = (self._settings.output_folder or "水印输出").strip() or "水印输出"
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        folder = self.source_dir / f"{base}_{stamp}"
        i = 2
        while folder.exists():
            folder = self.source_dir / f"{base}_{stamp}_{i}"
            i += 1
        folder.mkdir(parents=True)
        return folder

    def _on_progress(self, done: int, total: int, name: str) -> None:
        self.progress_bar.setValue(done)
        self.status_label.setText(f"处理中：{done} / {total}")
        self.log.appendPlainText(f"[{done}/{total}] {name}")

    def _on_done(self, summary: str, errors: str) -> None:
        self.progress_bar.setValue(self.progress_bar.maximum())
        self.status_label.setText(summary)
        self.log.appendPlainText(summary)
        self._set_running(False)
        if errors:
            self.log.appendPlainText("失败明细：\n" + errors)

        box = QMessageBox(self)
        box.setWindowTitle("处理完成（有失败）" if errors else "处理完成")
        box.setIcon(QMessageBox.Warning if errors else QMessageBox.Information)
        box.setText(summary)
        if errors:
            box.setInformativeText("部分图片处理失败，失败明细已写入下方日志。")
            box.setDetailedText(errors)
        open_btn = box.addButton("打开输出目录", QMessageBox.ActionRole)
        box.addButton("关闭", QMessageBox.AcceptRole)
        box.exec()
        if box.clickedButton() is open_btn:
            target = self._last_out_dir or self.source_dir
            if target is not None:
                QDesktopServices.openUrl(QUrl.fromLocalFile(str(target)))

    def _on_worker_finished(self) -> None:
        if self.worker is not None:
            self.worker.deleteLater()
            self.worker = None

    def _set_running(self, running: bool) -> None:
        self.btn_start.setEnabled(not running)
        self.btn_start.setText("处理中…" if running else "开始批量处理")

    def apply_settings(self, settings_obj: AppSettings | None = None) -> None:
        if settings_obj is None:
            settings_obj = AppSettings.load()
        self._settings = settings_obj
        threads = settings_obj.thread_count if settings_obj.multithread else 1
        self.mode_label.setText(f"当前线程：{threads}")
