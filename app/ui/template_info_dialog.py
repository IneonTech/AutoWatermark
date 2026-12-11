"""模板信息窗口：水印信息、时间格式和位置。"""

from __future__ import annotations

from collections import Counter
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QGroupBox,
    QLabel,
    QVBoxLayout,
)

from .. import models


class TemplateInfoDialog(QDialog):
    def __init__(self, template: models.Template, tpl_dir: Path, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"模板信息 - {template.name}")
        self.resize(540, 520)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 14)
        layout.setSpacing(10)

        card_size = "-"
        card_path = Path(tpl_dir) / template.card_file
        if card_path.is_file():
            pix = QPixmap(str(card_path))
            if not pix.isNull():
                card_size = f"{pix.width()} × {pix.height()} px"

        role_counts = Counter(field.role for field in template.fields)
        role_parts = [
            f"{models.ROLE_LABELS.get(role, role)} {role_counts[role]} 个"
            for role in ("time", "name", "remark", "text")
            if role_counts.get(role)
        ]
        fields_text = f"共 {len(template.fields)} 个"
        if role_parts:
            fields_text += "（" + "、".join(role_parts) + "）"

        info_group = QGroupBox("水印信息")
        info_form = QFormLayout(info_group)
        self.name_value = QLabel(template.name)
        self.card_size_value = QLabel(card_size)
        self.scale_value = QLabel(f"{template.scale_ratio * 100:.1f}% × 图片宽")
        self.size_mode_value = QLabel(
            "按图片大小自动缩放"
            if template.auto_size
            else f"固定像素尺寸（{template.fixed_width} px）"
        )
        self.time_format_value = QLabel(template.time_format)
        self.fields_value = QLabel(fields_text)
        self.default_name_value = QLabel(template.default_name or "（空）")
        self.default_remark_value = QLabel(template.default_remark or "（空）")
        for label in (
            self.name_value,
            self.card_size_value,
            self.scale_value,
            self.size_mode_value,
            self.time_format_value,
            self.fields_value,
            self.default_name_value,
            self.default_remark_value,
        ):
            label.setWordWrap(True)
            label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        info_form.addRow("模板名称", self.name_value)
        info_form.addRow("卡片尺寸", self.card_size_value)
        info_form.addRow("相对宽度", self.scale_value)
        info_form.addRow("尺寸模式", self.size_mode_value)
        info_form.addRow("时间格式", self.time_format_value)
        info_form.addRow("水印字段", self.fields_value)
        info_form.addRow("默认名称", self.default_name_value)
        info_form.addRow("默认备注", self.default_remark_value)
        layout.addWidget(info_group)

        position_group = QGroupBox("位置")
        position_form = QFormLayout(position_group)
        self.position_mode_value = QLabel(
            "自由位置"
            if template.position_mode == "free"
            else "锚点定位"
        )
        self.position_mode_value.setTextInteractionFlags(Qt.TextSelectableByMouse)

        if template.position_mode == "free":
            self.anchor_value = QLabel("-")
            self.position_value = QLabel(
                f"X {template.pos_x * 100:.2f}% · Y {template.pos_y * 100:.2f}%"
            )
            position_form.addRow("定位方式", self.position_mode_value)
            position_form.addRow("相对位置", self.position_value)
        else:
            anchor_label = dict(models.ANCHORS).get(template.anchor, template.anchor)
            self.anchor_value = QLabel(anchor_label)
            self.margin_x_value = QLabel(f"{template.margin_x * 100:.2f}%")
            self.margin_y_value = QLabel(f"{template.margin_y * 100:.2f}%")
            position_form.addRow("定位方式", self.position_mode_value)
            position_form.addRow("锚点", self.anchor_value)
            position_form.addRow("水平边距", self.margin_x_value)
            position_form.addRow("垂直边距", self.margin_y_value)
        layout.addWidget(position_group)
        layout.addStretch(1)

        path_label = QLabel(f"模板目录：{tpl_dir}")
        path_label.setWordWrap(True)
        path_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        path_label.setStyleSheet("color: #777;")
        layout.addWidget(path_label)

        buttons = QDialogButtonBox(QDialogButtonBox.Close)
        buttons.button(QDialogButtonBox.Close).setText("关闭")
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
