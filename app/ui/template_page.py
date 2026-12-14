"""模板编辑页：模板列表 + 画布 + 属性面板。"""

from __future__ import annotations

import copy
import json
import shutil
from pathlib import Path

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QFont, QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFontComboBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QSplitter,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from .. import fonts, models, rendering
from ..store import Store
from .canvas import WatermarkCanvas, qcolor, qt_family_for_file, sample_text
from .dialogs import NewTemplateDialog, pil_to_pixmap
from .photo_preview import PhotoPreview
from .rulers import CanvasArea


class TemplatePage(QWidget):
    templates_changed = Signal()

    def __init__(self, store: Store, parent=None):
        super().__init__(parent)
        self.store = store
        self.template: models.Template | None = None
        self.tpl_dir: Path | None = None
        self.current_field: models.Field | None = None
        self._loading = False
        self._saved_snapshot = ""
        self.color_value = "#FFFFFF"
        self._field_clipboard: models.Field | None = None
        self._paste_counter = 0

        self._build_ui()
        self._connect_signals()
        self.refresh_list()

    # ---------- UI ----------

    def _build_ui(self) -> None:
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        splitter = QSplitter(Qt.Horizontal)

        # 左：模板列表
        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(8, 8, 4, 8)
        title = QLabel("水印模板")
        title.setStyleSheet("font-weight: bold; font-size: 14px;")
        lv.addWidget(title)
        self.list = QListWidget()
        self.list.setIconSize(QSize(64, 40))
        self.list.setContextMenuPolicy(Qt.CustomContextMenu)
        lv.addWidget(self.list, 1)
        self.btn_new = QPushButton("＋ 新建模板")
        self.btn_delete = QPushButton("删除当前模板")
        lv.addWidget(self.btn_new)
        lv.addWidget(self.btn_delete)

        io_row = QHBoxLayout()
        self.btn_export = QPushButton("导出模板")
        self.btn_export.setToolTip("把当前模板（含卡片和字体）导出为 .awtpl 文件")
        self.btn_import = QPushButton("导入模板")
        self.btn_import.setToolTip("从 .awtpl / zip 文件导入模板")
        io_row.addWidget(self.btn_export)
        io_row.addWidget(self.btn_import)
        lv.addLayout(io_row)
        left.setMaximumWidth(260)

        # 中：卡片编辑 / 照片预览
        center = QWidget()
        cv = QVBoxLayout(center)
        cv.setContentsMargins(4, 8, 4, 8)

        self.center_tabs = QTabWidget()

        card_tab = QWidget()
        ct = QVBoxLayout(card_tab)
        ct.setContentsMargins(0, 0, 0, 0)
        bar = QHBoxLayout()
        bar.addWidget(QLabel("添加字段："))
        for role in ("time", "name", "remark", "text"):
            btn = QPushButton("＋" + models.ROLE_LABELS[role])
            btn.clicked.connect(lambda _=False, r=role: self._add_field(r))
            bar.addWidget(btn)
        bar.addStretch(1)
        hint = QLabel("拖动/方向键调位置；双击改文字；右下角调宽")
        hint.setToolTip("按住 Alt 拖动可临时取消吸附")
        hint.setStyleSheet("color: #666;")
        bar.addWidget(hint)
        ct.addLayout(bar)
        self.canvas = WatermarkCanvas()
        self.canvas_area = CanvasArea(self.canvas)
        ct.addWidget(self.canvas_area, 1)
        self.center_tabs.addTab(card_tab, "卡片编辑")

        self.photo_preview = PhotoPreview()
        self.center_tabs.addTab(self.photo_preview, "照片预览")
        cv.addWidget(self.center_tabs)

        # 右：属性面板
        right_inner = QWidget()
        rv = QVBoxLayout(right_inner)
        rv.setContentsMargins(8, 8, 8, 8)

        # -- 模板设置 --
        self.settings_group = QGroupBox("模板设置")
        sf = QFormLayout(self.settings_group)
        self.name_label = QLabel("-")
        self.name_label.setWordWrap(True)
        self.card_label = QLabel("-")
        self.card_label.setStyleSheet("color: #666;")
        self.anchor_combo = QComboBox()
        for value, label in models.ANCHORS:
            self.anchor_combo.addItem(label, value)
        self.scale_spin = QDoubleSpinBox()
        self.scale_spin.setRange(0.05, 1.0)
        self.scale_spin.setSingleStep(0.01)
        self.scale_spin.setDecimals(2)
        self.scale_spin.setSuffix(" × 图片宽")
        self.margin_x_spin = QDoubleSpinBox()
        self.margin_x_spin.setRange(0.0, 1.0)
        self.margin_x_spin.setSingleStep(0.005)
        self.margin_x_spin.setDecimals(3)
        self.margin_y_spin = QDoubleSpinBox()
        self.margin_y_spin.setRange(0.0, 1.0)
        self.margin_y_spin.setSingleStep(0.005)
        self.margin_y_spin.setDecimals(3)
        self.position_label = QLabel("锚点定位")
        self.position_label.setWordWrap(True)
        self.btn_reset_anchor = QPushButton("恢复锚点定位")
        self.btn_reset_anchor.setEnabled(False)
        position_row = QWidget()
        position_layout = QHBoxLayout(position_row)
        position_layout.setContentsMargins(0, 0, 0, 0)
        position_layout.addWidget(self.position_label, 1)
        position_layout.addWidget(self.btn_reset_anchor)
        self.time_format_combo = QComboBox()
        self.time_format_combo.setEditable(True)
        self.time_format_combo.addItems(models.TIME_FORMAT_PRESETS)
        self.default_name_edit = QLineEdit()
        self.default_name_edit.setPlaceholderText("例如：张三")
        self.default_remark_edit = QLineEdit()
        self.default_remark_edit.setPlaceholderText("例如：现场巡检")

        sf.addRow("模板名称", self.name_label)
        sf.addRow("卡片尺寸", self.card_label)
        sf.addRow("相对宽度", self.scale_spin)
        sf.addRow("定位方式", position_row)
        sf.addRow("锚点", self.anchor_combo)
        sf.addRow("水平边距", self.margin_x_spin)
        sf.addRow("垂直边距", self.margin_y_spin)
        sf.addRow("时间格式", self.time_format_combo)
        sf.addRow("默认名称", self.default_name_edit)
        sf.addRow("默认备注", self.default_remark_edit)
        tip = QLabel("锚点、相对宽度、边距的效果可在「照片预览」页实时查看")
        tip.setWordWrap(True)
        tip.setStyleSheet("color: #888;")
        sf.addRow(tip)

        # -- 字段属性 --
        self.field_group = QGroupBox("字段属性")
        fg = QVBoxLayout(self.field_group)
        self.field_empty = QLabel("在画布上点击文字字段进行编辑")
        self.field_empty.setStyleSheet("color: #888;")
        self.field_empty.setAlignment(Qt.AlignCenter)
        fg.addWidget(self.field_empty)

        self.field_form = QWidget()
        ff = QFormLayout(self.field_form)
        ff.setContentsMargins(0, 0, 0, 0)

        self.role_combo = QComboBox()
        for value, label in models.ROLES:
            self.role_combo.addItem(label, value)
        self.text_edit = QPlainTextEdit()
        self.text_edit.setFixedHeight(64)
        self.text_edit.setPlaceholderText("固定文字，回车可换行")
        self.copy_text_btn = QPushButton("复制")
        self.copy_text_btn.setFixedWidth(56)
        self.copy_text_btn.setToolTip("复制固定文字内容")
        self.paste_text_btn = QPushButton("粘贴")
        self.paste_text_btn.setFixedWidth(56)
        self.paste_text_btn.setToolTip("从剪贴板粘贴文字")
        self.font_combo = QFontComboBox()
        self.font_combo.setToolTip("列出全部系统字体，带字体预览")
        self.font_file_btn = QPushButton("使用字体文件…")
        self.font_file_btn.setToolTip("字体列表里没有想要的字体时，可直接选择 .ttf/.ttc/.otf 文件")
        self.font_file_label = QLabel("未使用（按字体名称）")
        self.font_file_label.setWordWrap(True)
        self.font_file_label.setStyleSheet("color: #888;")
        self.size_spin = QSpinBox()
        self.size_spin.setRange(6, 500)
        self.size_spin.setSuffix(" px")
        self.size_spin.setToolTip("字体大小，以卡片设计像素为单位")
        self.bold_check = QCheckBox("加粗")
        self.color_btn = QPushButton("#FFFFFF")
        self.color_btn.setToolTip("点击选择字体颜色")
        self.align_combo = QComboBox()
        for value, label in models.ALIGNS:
            self.align_combo.addItem(label, value)
        self.width_spin = QSpinBox()
        self.width_spin.setRange(0, 20000)
        self.width_spin.setSingleStep(10)
        self.width_spin.setSuffix(" px（0 不换行）")
        self.btn_delete_field = QPushButton("删除该字段")

        text_row = QWidget()
        text_layout = QHBoxLayout(text_row)
        text_layout.setContentsMargins(0, 0, 0, 0)
        text_layout.addWidget(self.text_edit, 1)
        text_buttons = QVBoxLayout()
        text_buttons.setSpacing(4)
        text_buttons.addWidget(self.copy_text_btn)
        text_buttons.addWidget(self.paste_text_btn)
        text_buttons.addStretch(1)
        text_layout.addLayout(text_buttons)

        ff.addRow("内容类型", self.role_combo)
        ff.addRow("固定文字", text_row)
        ff.addRow("字体", self.font_combo)
        ff.addRow(self.font_file_btn)
        ff.addRow("字体文件", self.font_file_label)
        ff.addRow("字号", self.size_spin)
        ff.addRow("", self.bold_check)
        ff.addRow("颜色", self.color_btn)
        ff.addRow("对齐", self.align_combo)
        ff.addRow("换行宽度", self.width_spin)
        ff.addRow(self.btn_delete_field)

        fg.addWidget(self.field_form)
        self.field_form.setVisible(False)

        rv.addWidget(self.field_group)
        rv.addWidget(self.settings_group)
        rv.addStretch(1)

        right_scroll = QScrollArea()
        right_scroll.setWidgetResizable(True)
        right_scroll.setWidget(right_inner)
        right_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)

        right_panel = QWidget()
        right_layout = QVBoxLayout(right_panel)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(8)
        right_layout.addWidget(right_scroll, 1)

        save_bar = QWidget()
        save_bar.setObjectName("footerBar")
        save_layout = QHBoxLayout(save_bar)
        save_layout.setContentsMargins(8, 6, 8, 6)
        save_layout.addStretch(1)
        self.btn_save = QPushButton("保存模板")
        self.btn_save.setObjectName("primary")
        self.btn_save.setMinimumWidth(140)
        save_layout.addWidget(self.btn_save)
        right_layout.addWidget(save_bar)
        right_panel.setMinimumWidth(430)

        splitter.addWidget(left)
        splitter.addWidget(center)
        splitter.addWidget(right_panel)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([220, 720, 450])
        root.addWidget(splitter)

        # 滚轮放在数字框上时不要误改值，滚轮用于滚动面板
        for widget in (
            self.anchor_combo,
            self.time_format_combo,
            self.role_combo,
            self.font_combo,
            self.align_combo,
            self.scale_spin,
            self.margin_x_spin,
            self.margin_y_spin,
            self.size_spin,
            self.width_spin,
        ):
            widget.setFocusPolicy(Qt.StrongFocus)

        shortcut = QShortcut(QKeySequence.Save, self)
        shortcut.activated.connect(self._save_with_status)

        self._set_editing_enabled(False)

    def _connect_signals(self) -> None:
        self.btn_new.clicked.connect(self._new_template)
        self.btn_delete.clicked.connect(self._delete_template)
        self.btn_export.clicked.connect(self._export_template)
        self.btn_import.clicked.connect(self._import_template)
        self.btn_save.clicked.connect(self._save_with_status)
        self.list.currentItemChanged.connect(self._on_template_changed)
        self.list.customContextMenuRequested.connect(self._show_template_menu)

        self.canvas.selection_changed.connect(self._on_selection)
        self.canvas.field_moved.connect(self._on_field_moved)
        self.canvas.field_resized.connect(self._on_field_resized)
        self.canvas.field_double_clicked.connect(self._on_field_double_clicked)
        self.canvas.field_context_menu.connect(self._show_field_menu)
        self.canvas.canvas_context_menu.connect(self._show_canvas_menu)
        self.center_tabs.currentChanged.connect(self._on_center_tab_changed)

        self.anchor_combo.currentIndexChanged.connect(self._on_anchor_changed)
        self.scale_spin.valueChanged.connect(self._apply_settings)
        self.margin_x_spin.valueChanged.connect(self._on_anchor_changed)
        self.margin_y_spin.valueChanged.connect(self._on_anchor_changed)
        self.time_format_combo.currentTextChanged.connect(self._apply_settings)
        self.default_name_edit.textChanged.connect(self._apply_settings)
        self.default_remark_edit.textChanged.connect(self._apply_settings)

        self.role_combo.currentIndexChanged.connect(self._on_role_changed)
        self.text_edit.textChanged.connect(self._apply_field)
        self.copy_text_btn.clicked.connect(self._copy_text)
        self.paste_text_btn.clicked.connect(self._paste_text)
        self.font_combo.currentFontChanged.connect(self._on_font_changed)
        self.btn_reset_anchor.clicked.connect(self._reset_anchor)
        self.photo_preview.position_changed.connect(self._on_preview_position_changed)
        self.photo_preview.scale_changed.connect(self._on_preview_scale_changed)
        self.photo_preview.size_mode_changed.connect(
            self._on_preview_size_mode_changed
        )
        self.font_file_btn.clicked.connect(self._choose_font_file)
        self.size_spin.valueChanged.connect(self._apply_field)
        self.bold_check.toggled.connect(self._apply_field)
        self.align_combo.currentIndexChanged.connect(self._apply_field)
        self.width_spin.valueChanged.connect(self._apply_field)
        self.color_btn.clicked.connect(self._pick_color)
        self.btn_delete_field.clicked.connect(self._delete_field)

    # ---------- 模板列表 ----------

    def refresh_list(self, select: str | None = None) -> None:
        names = self.store.names()
        self.list.blockSignals(True)
        self.list.clear()
        for name in names:
            item = QListWidgetItem(self._template_icon(name), name)
            item.setToolTip(name)
            self.list.addItem(item)
        self.list.blockSignals(False)

        if not names:
            self.template = None
            self.tpl_dir = None
            self._saved_snapshot = ""
            self.canvas.clear()
            self.photo_preview.clear()
            self.field_empty.setText("还没有模板，请先点左侧「新建模板」")
            self._set_editing_enabled(False)
            return

        target = select if select in names else None
        if target is None and self.template and self.template.name in names:
            target = self.template.name
        if target is None:
            target = names[0]
        self.list.setCurrentRow(names.index(target))

    def _template_icon(self, name: str) -> QIcon:
        """渲染模板卡片缩略图，失败时返回空图标。"""
        try:
            template, folder = self.store.load(name)
            card = rendering.render_card(
                template, folder, rendering.preview_values(template), 220
            )
            pix = pil_to_pixmap(card)
            return QIcon(
                pix.scaled(64, 40, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            )
        except Exception:  # noqa: BLE001
            return QIcon()

    def _update_item_icon(self, name: str) -> None:
        for row in range(self.list.count()):
            item = self.list.item(row)
            if item.text() == name:
                item.setIcon(self._template_icon(name))
                return

    def _on_template_changed(self, current, previous) -> None:
        if current is None:
            return
        if not self.maybe_save():
            if previous is not None:
                self.list.blockSignals(True)
                self.list.setCurrentItem(previous)
                self.list.blockSignals(False)
            return
        self._load_template(current.text())

    def _load_template(self, name: str) -> None:
        try:
            template, folder = self.store.load(name)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "加载模板失败", f"{name}\n\n{exc}")
            return
        self.template = template
        self.tpl_dir = folder
        self.canvas.load(template, folder)
        self.field_empty.setText("在画布上点击文字字段进行编辑")

        rect = self.canvas.scene().sceneRect()
        self.name_label.setText(template.name)
        self.card_label.setText(f"{int(rect.width())} × {int(rect.height())} px")
        self._load_settings()
        self._on_selection(None)
        self._set_editing_enabled(True)
        self.photo_preview.set_template(template, folder)
        self._saved_snapshot = self._snapshot()

    def _new_template(self) -> None:
        default_name = f"水印模板{len(self.store.names()) + 1}"
        dialog = NewTemplateDialog(default_name, self)
        if not dialog.exec():
            return
        if not self.maybe_save():
            return
        try:
            if dialog.custom_mode:
                template, _folder = self.store.create_image(
                    dialog.template_name, dialog.make_card_image()
                )
            else:
                template, _folder = self.store.create(
                    dialog.template_name, dialog.png_path
                )
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "创建模板失败", str(exc))
            return
        self.refresh_list(select=template.name)
        self.templates_changed.emit()
        self._status(f"已创建模板：{template.name}")

    def _export_template(self) -> None:
        if self.template is None or self.tpl_dir is None:
            return
        if not self.save_current():
            return
        default = str(Path.home() / f"{self.template.name}.awtpl")
        path, _ = QFileDialog.getSaveFileName(
            self,
            "导出水印模板",
            default,
            "AutoWatermark 模板 (*.awtpl);;ZIP 压缩包 (*.zip);;所有文件 (*)",
        )
        if not path:
            return
        if Path(path).suffix.lower() not in (".awtpl", ".zip"):
            path += ".awtpl"
        try:
            self.store.export_template(self.template.name, path)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "导出失败", str(exc))
            return
        self._status(f"模板已导出：{path}")

    def _import_template(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "导入水印模板",
            "",
            "AutoWatermark 模板 (*.awtpl *.zip);;所有文件 (*)",
        )
        if not path:
            return
        if not self.maybe_save():
            return
        try:
            template, _folder = self.store.import_template(path)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "导入失败", str(exc))
            return
        self.refresh_list(select=template.name)
        self.templates_changed.emit()
        self._status(f"已导入模板：{template.name}")

    def _show_template_menu(self, pos) -> None:
        item = self.list.itemAt(pos)
        if item is None:
            return
        if item is not self.list.currentItem():
            self.list.setCurrentItem(item)
            if self.list.currentItem() is not item:
                return
        name = item.text()
        menu = QMenu(self)
        rename_action = menu.addAction("重命名")
        duplicate_action = menu.addAction("再制")
        menu.addSeparator()
        delete_action = menu.addAction("删除")
        action = menu.exec(self.list.viewport().mapToGlobal(pos))
        if action is rename_action:
            self._rename_template(name)
        elif action is duplicate_action:
            self._duplicate_template(name)
        elif action is delete_action:
            self._delete_template(name)

    def _rename_template(self, name: str | None = None) -> None:
        if self.template is None:
            return
        if not self.maybe_save():
            return
        current = self.template.name
        new_name, ok = QInputDialog.getText(
            self, "重命名模板", "模板名称", text=current
        )
        if not ok:
            return
        new_name = new_name.strip()
        if not new_name or new_name == current:
            return
        try:
            template, _folder = self.store.rename(current, new_name)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "重命名失败", str(exc))
            return
        self.template = None
        self.tpl_dir = None
        self.refresh_list(select=template.name)
        self.templates_changed.emit()
        self._status(f"已重命名为：{template.name}")

    def _duplicate_template(self, name: str | None = None) -> None:
        if self.template is None:
            return
        if not self.maybe_save():
            return
        try:
            template, _folder = self.store.duplicate(self.template.name)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "再制失败", str(exc))
            return
        self.refresh_list(select=template.name)
        self.templates_changed.emit()
        self._status(f"已再制模板：{template.name}")

    def _delete_template(self, name: str | None = None) -> None:
        item = self.list.currentItem()
        name = name or (item.text() if item is not None else "")
        if not name:
            return
        answer = QMessageBox.question(
            self,
            "删除模板",
            f"确定删除模板「{name}」吗？该操作不可撤销。",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return
        was_current = self.template is not None and self.template.name == name
        try:
            self.store.delete(name)
        except OSError as exc:
            QMessageBox.critical(self, "删除失败", str(exc))
            return
        if was_current:
            self.template = None
            self.tpl_dir = None
        self.refresh_list()
        self.templates_changed.emit()
        self._status(f"已删除模板：{name}")

    def _snapshot(self) -> str:
        if self.template is None:
            return ""
        return json.dumps(
            self.template.to_dict(), ensure_ascii=False, sort_keys=True
        )

    def is_dirty(self) -> bool:
        return self.template is not None and self._snapshot() != self._saved_snapshot

    def maybe_save(self) -> bool:
        """有未保存修改时询问；返回 False 表示取消当前操作。"""
        if not self.is_dirty():
            return True
        box = QMessageBox(self)
        box.setWindowTitle("未保存的修改")
        box.setIcon(QMessageBox.Question)
        box.setText(f"模板「{self.template.name}」有未保存的修改，是否保存？")
        save_btn = box.addButton("保存", QMessageBox.AcceptRole)
        box.addButton("不保存", QMessageBox.DestructiveRole)
        box.addButton("取消", QMessageBox.RejectRole)
        box.setDefaultButton(save_btn)
        box.exec()
        clicked = box.clickedButton()
        if clicked is None:
            return False
        role = box.buttonRole(clicked)
        if role == QMessageBox.AcceptRole:
            return self.save_current()
        if role == QMessageBox.DestructiveRole:
            return True  # 不保存：直接放弃内存中的修改
        return False  # 取消或直接关闭询问框

    def save_current(self) -> bool:
        if self.template is None or self.tpl_dir is None:
            return False
        try:
            self.store.save(self.template, self.tpl_dir)
        except OSError as exc:
            QMessageBox.critical(self, "保存失败", str(exc))
            return False
        self._saved_snapshot = self._snapshot()
        self._update_item_icon(self.template.name)
        return True

    def _save_with_status(self) -> None:
        if self.save_current():
            self._status("模板已保存")

    # ---------- 设置面板 ----------

    def _set_editing_enabled(self, enabled: bool) -> None:
        self.settings_group.setEnabled(enabled)
        self.field_group.setEnabled(enabled)
        self.btn_delete.setEnabled(enabled)
        self.btn_save.setEnabled(enabled)
        self.btn_export.setEnabled(enabled)
        self.btn_import.setEnabled(True)

    def _load_settings(self) -> None:
        if self.template is None:
            return
        t = self.template
        self._loading = True
        self.anchor_combo.setCurrentIndex(max(0, self.anchor_combo.findData(t.anchor)))
        self.scale_spin.setValue(t.scale_ratio)
        self.margin_x_spin.setValue(t.margin_x)
        self.margin_y_spin.setValue(t.margin_y)
        self.time_format_combo.setCurrentText(t.time_format)
        self.default_name_edit.setText(t.default_name)
        self.default_remark_edit.setText(t.default_remark)
        self._loading = False
        self._update_position_widgets()
        self._update_size_mode(t.auto_size)

    def _update_position_widgets(self) -> None:
        free = self.template is not None and self.template.position_mode == "free"
        self.position_label.setText(
            "自由位置（可在「照片预览」中拖动）" if free else "锚点定位"
        )
        self.btn_reset_anchor.setEnabled(free)

    def _on_anchor_changed(self, *_args) -> None:
        if self._loading or self.template is None:
            return
        if self.template.position_mode == "free":
            self.template.position_mode = "anchor"
            self._update_position_widgets()
            self._status("已切换回锚点定位")
        self._apply_settings()
        self.photo_preview.render_now()

    def _on_preview_position_changed(self) -> None:
        self._update_position_widgets()
        if self.template is not None and self.template.position_mode == "anchor":
            self._loading = True
            self.anchor_combo.setCurrentIndex(
                max(0, self.anchor_combo.findData(self.template.anchor))
            )
            self.margin_x_spin.setValue(self.template.margin_x)
            self.margin_y_spin.setValue(self.template.margin_y)
            self._loading = False

    def _on_preview_scale_changed(self, scale: float) -> None:
        if self.template is None:
            return
        self._loading = True
        self.scale_spin.setValue(scale)
        self._loading = False
        self._status(f"相对宽度：{scale:.2f} × 图片宽")

    def _update_size_mode(self, auto: bool) -> None:
        self.scale_spin.setEnabled(auto)
        self.scale_spin.setToolTip(
            "自动缩放开启时，按相对宽度适配每张图片"
            if auto
            else "自动缩放已关闭，使用照片预览中的固定像素宽度"
        )

    def _on_preview_size_mode_changed(self, auto: bool) -> None:
        self._update_size_mode(auto)
        if auto and self.template is not None:
            self._status(
                "水印大小：按图片面积自动缩放"
                f"（示例图 {self.template.scale_ratio * 100:.1f}% 图片宽）"
            )
        else:
            self._status("水印大小：固定为当前像素尺寸")

    def _reset_anchor(self) -> None:
        if self.template is None:
            return
        if not self.photo_preview.lock_to_anchor():
            self.template.position_mode = "anchor"
            self._update_position_widgets()
            self.photo_preview.render_now()
        self._status("已恢复锚点定位")

    def _apply_settings(self, *_args) -> None:
        if self._loading or self.template is None:
            return
        t = self.template
        t.anchor = self.anchor_combo.currentData() or "bottom-right"
        t.scale_ratio = self.scale_spin.value()
        t.margin_x = self.margin_x_spin.value()
        t.margin_y = self.margin_y_spin.value()
        fmt = self.time_format_combo.currentText().strip()
        t.time_format = fmt or models.DEFAULT_TIME_FORMAT
        t.default_name = self.default_name_edit.text()
        t.default_remark = self.default_remark_edit.text()
        self.canvas.refresh_all()
        self.photo_preview.schedule()

    # ---------- 字段 ----------

    def _on_field_moved(self, _field_id: str) -> None:
        # 位置已实时写回模型，拖拽时无需额外处理
        pass

    def _on_field_resized(self, field_id: str) -> None:
        if self.template is None:
            return
        field = self.template.field_by_id(field_id)
        if field is None:
            return
        if self.current_field is field:
            self._loading = True
            self.width_spin.setValue(field.width)
            self._loading = False
        self.photo_preview.schedule()

    def _on_field_double_clicked(self, field_id: str) -> None:
        if self.template is None:
            return
        field = self.template.field_by_id(field_id)
        if field is None:
            return
        self.canvas.select_field(field_id)

        if field.role == "text":
            text, ok = QInputDialog.getMultiLineText(
                self, "编辑文字", "文字内容", field.text
            )
            if not ok:
                return
            field.text = text
            self._loading = True
            self.text_edit.setPlainText(text)
            self._loading = False
            self.canvas.refresh_item(field)
            self.photo_preview.schedule()
            self._status("文字已更新")
        elif field.role == "name":
            text, ok = QInputDialog.getText(
                self, "编辑名称", "默认名称", text=self.template.default_name
            )
            if ok:
                self.template.default_name = text
                self._loading = True
                self.default_name_edit.setText(text)
                self._loading = False
                self.canvas.refresh_all()
                self.photo_preview.schedule()
        elif field.role == "remark":
            text, ok = QInputDialog.getText(
                self, "编辑备注", "默认备注", text=self.template.default_remark
            )
            if ok:
                self.template.default_remark = text
                self._loading = True
                self.default_remark_edit.setText(text)
                self._loading = False
                self.canvas.refresh_all()
                self.photo_preview.schedule()
        elif field.role == "time":
            fmt, ok = QInputDialog.getText(
                self, "编辑时间格式", "时间格式", text=self.template.time_format
            )
            if ok and fmt.strip():
                self.template.time_format = fmt.strip()
                self._loading = True
                self.time_format_combo.setCurrentText(fmt.strip())
                self._loading = False
                self.canvas.refresh_all()
                self.photo_preview.schedule()

    def _on_center_tab_changed(self, index: int) -> None:
        if index == 1:
            self.photo_preview.render_now()
        else:
            self.canvas.fit()

    def _on_selection(self, field: models.Field | None) -> None:
        self.current_field = field
        has_field = field is not None
        self.field_form.setVisible(has_field)
        self.field_empty.setVisible(not has_field)
        if not has_field:
            return

        self._loading = True
        f = field
        self.role_combo.setCurrentIndex(max(0, self.role_combo.findData(f.role)))
        self.text_edit.setPlainText(f.text)
        self._set_text_editing_enabled(f.role == "text")

        self.font_combo.setCurrentFont(QFont(f.font_family))
        self._update_font_file_label(f)

        self.size_spin.setValue(f.font_size)
        self.bold_check.setChecked(f.bold)
        self.color_value = f.color
        self._update_color_button()
        self.align_combo.setCurrentIndex(max(0, self.align_combo.findData(f.align)))
        self.width_spin.setValue(f.width)
        self._loading = False

    def _on_role_changed(self, *_args) -> None:
        if self._loading:
            return
        self._set_text_editing_enabled(self.role_combo.currentData() == "text")
        self._apply_field()

    def _set_text_editing_enabled(self, enabled: bool) -> None:
        self.text_edit.setEnabled(enabled)
        self.copy_text_btn.setEnabled(enabled)
        self.paste_text_btn.setEnabled(enabled)

    def _copy_text(self) -> None:
        QApplication.clipboard().setText(self.text_edit.toPlainText())
        self._status("文字已复制到剪贴板")

    def _paste_text(self) -> None:
        text = QApplication.clipboard().text()
        if text:
            self.text_edit.insertPlainText(text)
            self._status("已粘贴")

    def _apply_field(self, *_args) -> None:
        if self._loading or self.current_field is None:
            return
        f = self.current_field
        f.role = self.role_combo.currentData() or "text"
        f.text = self.text_edit.toPlainText()
        f.font_size = self.size_spin.value()
        f.bold = self.bold_check.isChecked()
        f.color = self.color_value
        f.align = self.align_combo.currentData() or "left"
        f.width = self.width_spin.value()
        self.canvas.refresh_item(f)
        self.photo_preview.schedule()

    def _on_font_changed(self, font: QFont) -> None:
        if self._loading or self.current_field is None:
            return
        f = self.current_field
        f.font_family = font.family()
        f.font_file = ""
        self._update_font_file_label(f)
        font_path = fonts.font_file_for_family(f.font_family)
        if font_path is None:
            self._status(
                f"未找到「{f.font_family}」的字体文件，渲染时将使用后备字体；"
                "可点「使用字体文件…」直接指定 .ttf/.ttc"
            )
        elif not fonts.has_cjk_glyphs(font_path):
            self._status("该字体不含中文字形：含中文的字段会自动改用微软雅黑渲染")
        self.canvas.refresh_item(f)
        self.photo_preview.schedule()

    def _choose_font_file(self) -> None:
        if self.current_field is None or self.tpl_dir is None:
            return
        path, _ = QFileDialog.getOpenFileName(
            self,
            "选择字体文件",
            "",
            "字体文件 (*.ttf *.ttc *.otf);;所有文件 (*)",
        )
        if not path:
            return
        src = Path(path)
        try:
            font_dir = self.tpl_dir / "fonts"
            font_dir.mkdir(parents=True, exist_ok=True)
            dest = font_dir / src.name
            if src.resolve() != dest.resolve():
                shutil.copyfile(src, dest)
        except OSError as exc:
            QMessageBox.critical(self, "复制字体文件失败", str(exc))
            return

        f = self.current_field
        f.font_file = dest.relative_to(self.tpl_dir).as_posix()
        family = qt_family_for_file(dest) or fonts.family_name_from_file(dest)
        if family:
            f.font_family = family
        self._loading = True
        self.font_combo.setCurrentFont(QFont(f.font_family))
        self._loading = False
        self._update_font_file_label(f)
        self.canvas.refresh_item(f)
        self.photo_preview.schedule()
        if fonts.has_cjk_glyphs(dest):
            self._status(f"已使用字体文件：{src.name}")
        else:
            self._status(f"已使用字体文件：{src.name}（不含中文字形，中文将自动改用微软雅黑）")

    def _update_font_file_label(self, field: models.Field | None = None) -> None:
        f = field if field is not None else self.current_field
        if f is not None and f.font_file:
            self.font_file_label.setText(f"自定义：{Path(f.font_file).name}")
        else:
            self.font_file_label.setText("未使用（按字体名称）")

    def _update_color_button(self) -> None:
        color = self.color_value
        qc = qcolor(color)
        luma = 0.299 * qc.red() + 0.587 * qc.green() + 0.114 * qc.blue()
        fg = "#000000" if luma > 150 else "#FFFFFF"
        self.color_btn.setText(color.upper())
        self.color_btn.setStyleSheet(
            f"background-color: {color}; color: {fg}; padding: 4px 8px;"
            " border: 1px solid #c8c8c8; border-radius: 4px;"
        )

    def _pick_color(self) -> None:
        initial = qcolor(self.color_value) if self.color_value else qcolor("#FFFFFF")
        color = QColorDialog.getColor(initial, self, "选择文字颜色")
        if color.isValid():
            self.color_value = color.name().upper()
            self._update_color_button()
            self._apply_field()

    def _add_field(self, role: str) -> None:
        if self.template is None:
            QMessageBox.information(self, "提示", "请先新建一个模板。")
            return
        rect = self.canvas.scene().sceneRect()
        w = int(rect.width()) or 800
        h = int(rect.height()) or 400
        same_role = len([f for f in self.template.fields if f.role == role])
        field = models.Field(
            role=role,
            text=models.ROLE_LABELS[role],
            x=round(w * 0.08),
            y=round(h * 0.35) + 40 * same_role,
            font_size=max(12, round(h * 0.08)),
            width=round(w * 0.84),
        )
        self.template.fields.append(field)
        self.canvas.scene().clearSelection()
        item = self.canvas.add_field_item(field)
        item.setSelected(True)
        self.canvas.ensureVisible(item)
        self.photo_preview.schedule()

    # ---------- 字段右键菜单 ----------

    def _build_add_field_menu(self, menu: QMenu):
        add_menu = menu.addMenu("增加字段")
        entries = []
        for role in ("time", "name", "remark", "text"):
            entries.append((add_menu.addAction(models.ROLE_LABELS[role]), role))
        return entries

    def _handle_add_field_action(self, action, entries) -> bool:
        for candidate, role in entries:
            if action is candidate:
                self._add_field(role)
                return True
        return False

    def _show_field_menu(self, field_id: str, global_pos) -> None:
        if self.template is None:
            return
        if self.template.field_by_id(field_id) is None:
            return
        self.canvas.select_field(field_id)
        menu = QMenu(self)
        delete_action = menu.addAction("删除")
        copy_action = menu.addAction("复制")
        cut_action = menu.addAction("剪切")
        paste_action = menu.addAction("粘贴")
        paste_action.setEnabled(self._field_clipboard is not None)
        menu.addSeparator()
        add_entries = self._build_add_field_menu(menu)
        action = menu.exec(global_pos)
        if action is delete_action:
            self._delete_field()
        elif action is copy_action:
            self._copy_field(field_id)
        elif action is cut_action:
            self._cut_field(field_id)
        elif action is paste_action:
            self._paste_field()
        else:
            self._handle_add_field_action(action, add_entries)

    def _show_canvas_menu(self, global_pos) -> None:
        if self.template is None:
            return
        menu = QMenu(self)
        paste_action = menu.addAction("粘贴")
        paste_action.setEnabled(self._field_clipboard is not None)
        menu.addSeparator()
        add_entries = self._build_add_field_menu(menu)
        action = menu.exec(global_pos)
        if action is paste_action:
            self._paste_field()
        else:
            self._handle_add_field_action(action, add_entries)

    def _field_text(self, field: models.Field) -> str:
        if self.template is None:
            return field.text
        if field.role == "name":
            return self.template.default_name
        if field.role == "remark":
            return self.template.default_remark
        if field.role == "time":
            return sample_text(self.template, field)
        return field.text

    def _copy_field(self, field_id: str) -> None:
        if self.template is None:
            return
        field = self.template.field_by_id(field_id)
        if field is None:
            return
        self._field_clipboard = copy.deepcopy(field)
        self._paste_counter = 0
        text = self._field_text(field)
        if text:
            QApplication.clipboard().setText(text)
        self._status("字段已复制，可在画布右键粘贴")

    def _cut_field(self, field_id: str) -> None:
        if self.template is None:
            return
        field = self.template.field_by_id(field_id)
        if field is None:
            return
        self._field_clipboard = copy.deepcopy(field)
        self._paste_counter = 0
        text = self._field_text(field)
        if text:
            QApplication.clipboard().setText(text)
        self._remove_field(field)
        self._status("字段已剪切，可在画布右键粘贴")

    def _paste_field(self) -> None:
        if self.template is None or self._field_clipboard is None:
            return
        field = copy.deepcopy(self._field_clipboard)
        field.id = models.new_id()
        self._paste_counter += 1
        offset = 24 * self._paste_counter
        rect = self.canvas.scene().sceneRect()
        max_x = max(0, int(rect.width()) - 40)
        max_y = max(0, int(rect.height()) - 40)
        field.x = min(max(0, field.x + offset), max_x)
        field.y = min(max(0, field.y + offset), max_y)
        self.template.fields.append(field)

        self.canvas.scene().clearSelection()
        item = self.canvas.add_field_item(field)
        item.setSelected(True)
        self.canvas.ensureVisible(item)
        self.photo_preview.schedule()
        self._status("已粘贴字段")

    def _remove_field(self, field: models.Field) -> None:
        if self.template is None:
            return
        self.template.fields = [f for f in self.template.fields if f.id != field.id]
        self.canvas.remove_field_item(field.id)
        self.canvas.set_guides([])
        self.canvas.clear_measure()
        if self.current_field is field:
            self.current_field = None
            self._on_selection(None)
        self.photo_preview.schedule()

    def _delete_field(self) -> None:
        field = self.current_field
        if field is None or self.template is None:
            return
        answer = QMessageBox.question(
            self,
            "删除字段",
            "确定删除选中的文字字段吗？",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return
        self._remove_field(field)

    # ---------- 其他 ----------

    def _status(self, message: str) -> None:
        window = self.window()
        if hasattr(window, "statusBar"):
            window.statusBar().showMessage(message, 5000)

    def closeEvent(self, event) -> None:
        super().closeEvent(event)
