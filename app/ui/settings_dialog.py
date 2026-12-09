"""批量处理设置对话框。"""

from __future__ import annotations

import os

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QRadioButton,
    QSpinBox,
    QVBoxLayout,
)

from ..settings import AppSettings


class SettingsDialog(QDialog):
    def __init__(self, settings: AppSettings, parent=None):
        super().__init__(parent)
        self.setWindowTitle("批量处理设置")
        self.resize(500, 440)

        layout = QVBoxLayout(self)

        thread_group = QGroupBox("线程")
        thread_form = QFormLayout(thread_group)
        self.multithread_check = QCheckBox("启用多线程批量处理")
        self.multithread_check.setChecked(settings.multithread)

        self.thread_spin = QSpinBox()
        self.thread_spin.setRange(1, 16)
        self.thread_spin.setValue(max(1, min(16, settings.thread_count)))
        self.thread_spin.setSuffix(" 个线程")
        self.thread_spin.setEnabled(settings.multithread)

        self.multithread_check.toggled.connect(self.thread_spin.setEnabled)
        thread_form.addRow(self.multithread_check)
        thread_form.addRow("并行线程数", self.thread_spin)

        cpu = os.cpu_count() or 0
        self.thread_info = QLabel(
            f"多线程可明显加快大批量处理（本机 CPU 核心数：{cpu}）。\n"
            "线程越多内存占用越高，建议 4–8；照片特别大时可先用单线程。"
        )
        self.thread_info.setWordWrap(True)
        self.thread_info.setStyleSheet("color: #666;")
        thread_form.addRow(self.thread_info)
        layout.addWidget(thread_group)

        output_group = QGroupBox("输出")
        out_layout = QVBoxLayout(output_group)
        out_row = QHBoxLayout()
        self.out_new = QRadioButton("输出到新文件夹")
        self.out_new.setChecked(not settings.overwrite)
        self.folder_edit = QLineEdit(settings.output_folder)
        self.folder_edit.setEnabled(not settings.overwrite)
        out_row.addWidget(self.out_new)
        out_row.addWidget(self.folder_edit, 1)
        out_layout.addLayout(out_row)
        self.out_over = QRadioButton("直接覆盖原图（请谨慎）")
        self.out_over.setChecked(settings.overwrite)
        out_layout.addWidget(self.out_over)
        self.out_new.toggled.connect(self.folder_edit.setEnabled)

        quality_row = QHBoxLayout()
        quality_row.addWidget(QLabel("图片质量"))
        self.quality_combo = QComboBox()
        self.quality_combo.setMinimumWidth(110)
        for label, value in (("低", "low"), ("中", "medium"), ("高", "high")):
            self.quality_combo.addItem(label, value)
        index = self.quality_combo.findData(settings.image_quality)
        self.quality_combo.setCurrentIndex(max(0, index))
        quality_row.addWidget(self.quality_combo)
        quality_row.addStretch(1)
        out_layout.addLayout(quality_row)
        layout.addWidget(output_group)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setText("保存")
        buttons.button(QDialogButtonBox.Cancel).setText("取消")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def result_settings(self) -> AppSettings:
        return AppSettings(
            multithread=self.multithread_check.isChecked(),
            thread_count=self.thread_spin.value(),
            overwrite=self.out_over.isChecked(),
            output_folder=self.folder_edit.text().strip() or "水印输出",
            image_quality=self.quality_combo.currentData() or "high",
        )
