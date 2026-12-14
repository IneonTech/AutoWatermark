"""数据模型：水印模板与文本字段。"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field as dc_field, fields as dc_fields

ROLES = [
    ("time", "时间"),
    ("name", "名称"),
    ("remark", "备注"),
    ("text", "固定文字"),
]
ROLE_LABELS = dict(ROLES)

ANCHORS = [
    ("bottom-right", "右下角"),
    ("bottom-left", "左下角"),
    ("top-right", "右上角"),
    ("top-left", "左上角"),
    ("bottom-center", "底部居中"),
    ("center", "居中"),
]

ALIGNS = [("left", "左对齐"), ("center", "居中"), ("right", "右对齐")]

DEFAULT_TIME_FORMAT = "%Y年%m月%d日 %H:%M"

TIME_FORMAT_PRESETS = [
    "%Y年%m月%d日 %H:%M",
    "%Y年%m月%d日",
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%d %H:%M",
    "%Y-%m-%d",
    "%Y.%m.%d",
    "%m月%d日 %H:%M",
]


def new_id() -> str:
    return uuid.uuid4().hex[:8]


@dataclass
class Field:
    """卡片上的一个文本字段。坐标和字号都以卡片设计像素为单位。"""

    id: str = dc_field(default_factory=new_id)
    role: str = "text"          # time / name / remark / text
    text: str = "固定文字"       # 固定文字内容；其他角色用作占位
    x: int = 40                 # 相对卡片左上角的 x
    y: int = 40                 # 相对卡片左上角的 y
    width: int = 0              # 自动换行宽度；0 表示不换行
    font_family: str = "微软雅黑"
    font_file: str = ""         # 自定义字体文件（相对模板目录或绝对路径）
    font_size: int = 36         # 设计像素
    color: str = "#FFFFFF"
    bold: bool = False
    align: str = "left"

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "role": self.role,
            "text": self.text,
            "x": self.x,
            "y": self.y,
            "width": self.width,
            "font_family": self.font_family,
            "font_file": self.font_file,
            "font_size": self.font_size,
            "color": self.color,
            "bold": self.bold,
            "align": self.align,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Field":
        known = {f.name for f in dc_fields(cls)}
        return cls(**{k: v for k, v in data.items() if k in known})


@dataclass
class Template:
    """一个水印模板：一张卡片底图 + 若干文本字段。"""

    name: str = "新模板"
    card_file: str = "card.png"
    anchor: str = "bottom-right"   # 卡片在照片上的锚点
    scale_ratio: float = 0.35      # 卡片宽度 / 照片宽度
    margin_x: float = 0.03         # 边距，相对照片宽度
    margin_y: float = 0.03         # 边距，相对照片高度
    position_mode: str = "anchor"  # anchor / free
    pos_x: float = 0.0             # 自由位置：卡片左上角占照片宽度的比例
    pos_y: float = 0.0             # 自由位置：卡片左上角占照片高度的比例
    time_format: str = DEFAULT_TIME_FORMAT
    default_name: str = ""
    default_remark: str = ""
    fields: list[Field] = dc_field(default_factory=list)
    guide_x: list[float] = dc_field(default_factory=list)
    guide_y: list[float] = dc_field(default_factory=list)
    auto_size: bool = True
    fixed_width: int = 0
    reference_aspect: float = 4.0 / 3.0

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "card_file": self.card_file,
            "anchor": self.anchor,
            "scale_ratio": self.scale_ratio,
            "margin_x": self.margin_x,
            "margin_y": self.margin_y,
            "position_mode": self.position_mode,
            "pos_x": self.pos_x,
            "pos_y": self.pos_y,
            "time_format": self.time_format,
            "default_name": self.default_name,
            "default_remark": self.default_remark,
            "fields": [f.to_dict() for f in self.fields],
            "guide_x": [round(float(v), 2) for v in self.guide_x],
            "guide_y": [round(float(v), 2) for v in self.guide_y],
            "auto_size": bool(self.auto_size),
            "fixed_width": int(self.fixed_width or 0),
            "reference_aspect": round(float(self.reference_aspect or 4 / 3), 6),
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Template":
        known = {f.name for f in dc_fields(cls)}
        kwargs = {k: v for k, v in data.items() if k in known and k != "fields"}
        tpl = cls(**kwargs)
        tpl.fields = [Field.from_dict(d) for d in data.get("fields", [])]
        for attr in ("guide_x", "guide_y"):
            values = data.get(attr, [])
            if not isinstance(values, list):
                values = []
            setattr(
                tpl,
                attr,
                [float(v) for v in values if isinstance(v, (int, float))],
            )
        tpl.auto_size = bool(data.get("auto_size", True))
        try:
            tpl.fixed_width = max(0, int(data.get("fixed_width", 0) or 0))
        except (TypeError, ValueError):
            tpl.fixed_width = 0
        try:
            aspect = float(data.get("reference_aspect", 4 / 3) or 4 / 3)
        except (TypeError, ValueError):
            aspect = 4 / 3
        tpl.reference_aspect = aspect if aspect > 0 else 4 / 3
        return tpl

    def field_by_id(self, field_id: str) -> Field | None:
        for f in self.fields:
            if f.id == field_id:
                return f
        return None
