"""Pillow 渲染：卡片合成、文字绘制、锚点定位。"""

from __future__ import annotations

import math
from datetime import datetime
from pathlib import Path

from PIL import Image, ImageColor, ImageDraw, ImageFont, ImageOps

from . import fonts, models, timeparse


def parse_color(value: str) -> tuple[int, int, int, int]:
    """解析 #RGB / #RRGGBB / #RRGGBBAA 或颜色名，返回 RGBA。"""
    v = (value or "").strip()
    try:
        if v.startswith("#"):
            h = v[1:]
            if len(h) == 3:
                return tuple(int(c * 2, 16) for c in h) + (255,)
            if len(h) == 4:
                return tuple(int(c * 2, 16) for c in h)
            if len(h) == 6:
                return tuple(int(h[i : i + 2], 16) for i in (0, 2, 4)) + (255,)
            if len(h) == 8:
                return tuple(int(h[i : i + 2], 16) for i in (0, 2, 4, 6))
        rgb = ImageColor.getrgb(v)
        if len(rgb) == 4:
            return rgb  # type: ignore[return-value]
        return rgb + (255,)  # type: ignore[operator]
    except (ValueError, AttributeError):
        return (255, 255, 255, 255)


def _load_font_path(path: str | None, size: int) -> ImageFont.FreeTypeFont:
    if path:
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            pass
    try:
        return ImageFont.load_default(size)
    except TypeError:  # Pillow < 10.1
        return ImageFont.load_default()


def _wrap_lines(draw: ImageDraw.ImageDraw, text: str, font, max_width: float) -> list[str]:
    lines: list[str] = []
    for para in text.split("\n"):
        if max_width <= 0 or draw.textlength(para, font=font) <= max_width:
            lines.append(para)
            continue
        current = ""
        for ch in para:
            if not current or draw.textlength(current + ch, font=font) <= max_width:
                current += ch
            else:
                lines.append(current)
                current = ch
        lines.append(current)
    return lines


def draw_field(
    draw: ImageDraw.ImageDraw,
    field: models.Field,
    text: str,
    scale: float,
    tpl_dir: Path,
) -> None:
    if not text:
        return
    size = max(1, round(field.font_size * scale))
    path = fonts.resolve_font(field.font_family, field.bold, field.font_file, tpl_dir)
    simulate_bold = field.bold and not fonts.has_bold_face(
        field.font_family, field.font_file, tpl_dir
    )

    # 字体解析失败或不含中文字形时，整段改用中文字体，避免出现方框
    if fonts.text_has_cjk(text or ""):
        if not path or not fonts.has_cjk_glyphs(path):
            fallback_regular = fonts.fallback_font_path(bold=False)
            if fallback_regular:
                fallback_bold = fonts.fallback_font_path(bold=True)
                path = fallback_bold if (field.bold and fallback_bold) else fallback_regular
                simulate_bold = field.bold and (
                    fallback_bold is None or fallback_bold == fallback_regular
                )

    font = _load_font_path(path, size)
    fill = parse_color(field.color)

    stroke = max(1, round(size / 28)) if simulate_bold else 0

    max_w = field.width * scale if field.width > 0 else 0
    lines = _wrap_lines(draw, text, font, max_w)
    ascent, descent = font.getmetrics()
    line_h = round((ascent + descent) * 1.18)

    x0 = field.x * scale
    y0 = field.y * scale
    for i, line in enumerate(lines):
        w = draw.textlength(line, font=font)
        if field.align == "center" and max_w > 0:
            x = x0 + (max_w - w) / 2
        elif field.align == "right" and max_w > 0:
            x = x0 + max_w - w
        else:
            x = x0
        draw.text(
            (round(x), round(y0 + i * line_h)),
            line,
            font=font,
            fill=fill,
            stroke_width=stroke,
            stroke_fill=fill,
        )


def render_card(
    template: models.Template,
    tpl_dir: Path,
    values: dict[str, str],
    target_width: int,
) -> Image.Image:
    """把模板卡片渲染成指定宽度的 RGBA 图片（含全部文字）。

    先在卡片原始设计尺寸上排版，再整体缩放到目标宽度。
    这样换行/间距不会因为输出分辨率不同而变化，和模板编辑器里的
    设计尺寸保持一致。
    """
    tpl_dir = Path(tpl_dir)
    with Image.open(tpl_dir / template.card_file) as im:
        card = im.convert("RGBA")

    canvas = card.copy()
    draw = ImageDraw.Draw(canvas)
    for field in template.fields:
        if field.role == "text":
            text = field.text
        else:
            text = values.get(field.role, "")
        draw_field(draw, field, text or "", 1.0, tpl_dir)

    target_width = max(1, int(round(target_width)))
    if target_width == canvas.width:
        return canvas
    scale = target_width / canvas.width
    new_size = (target_width, max(1, int(round(canvas.height * scale))))
    return canvas.resize(new_size, Image.Resampling.LANCZOS)


def anchor_position(
    photo_size: tuple[int, int],
    card_size: tuple[int, int],
    anchor: str,
    margin_x: float,
    margin_y: float,
) -> tuple[int, int]:
    pw, ph = photo_size
    cw, ch = card_size
    off_x = round(pw * margin_x)
    off_y = round(ph * margin_y)

    if anchor.endswith("right"):
        x = pw - cw - off_x
    elif anchor.endswith("left"):
        x = off_x
    else:
        x = (pw - cw) // 2

    if anchor.startswith("top"):
        y = off_y
    elif anchor.startswith("bottom"):
        y = ph - ch - off_y
    else:
        y = (ph - ch) // 2
    return max(0, x), max(0, y)


def card_target_size(
    template: models.Template,
    tpl_dir: Path,
    photo_size: tuple[int, int],
) -> tuple[int, int]:
    """按照片尺寸计算水印卡片的绘制尺寸（与最终输出一致）。"""
    tpl_dir = Path(tpl_dir)
    with Image.open(tpl_dir / template.card_file) as im:
        card_w, card_h = im.size
    pw, ph = photo_size
    ratio = min(max(template.scale_ratio, 0.01), 1.0)
    if template.auto_size:
        # 按图片面积等比缩放：水印面积 / 图片面积 保持恒定。
        # reference_aspect 是示例图片的 宽/高，用来保证示例图处仍满足相对宽度。
        ref_aspect = template.reference_aspect or (4.0 / 3.0)
        target_w = max(1, round(ratio * math.sqrt(pw * ph * ref_aspect)))
    elif template.fixed_width > 0:
        target_w = min(max(1, int(template.fixed_width)), max(1, pw))
    else:
        # 旧模板/异常数据：固定尺寸缺失时退回按宽度比例，避免突然出现设计尺寸大图
        target_w = max(1, round(pw * ratio))
    # 卡片太高时按高度上限缩小，避免溢出照片
    if target_w * card_h / max(1, card_w) > ph * 0.96:
        target_w = max(1, round(ph * 0.96 * card_w / max(1, card_h)))
    target_h = max(1, round(card_h * target_w / max(1, card_w)))
    return target_w, target_h


def card_position(
    template: models.Template,
    photo_size: tuple[int, int],
    card_size: tuple[int, int],
) -> tuple[int, int]:
    """计算卡片左上角在照片上的位置。"""
    if template.position_mode == "free":
        pw, ph = photo_size
        cw, ch = card_size
        x = round(pw * min(max(template.pos_x, 0.0), 1.0))
        y = round(ph * min(max(template.pos_y, 0.0), 1.0))
        x = min(max(0, x), max(0, pw - cw))
        y = min(max(0, y), max(0, ph - ch))
        return x, y
    return anchor_position(
        photo_size, card_size, template.anchor, template.margin_x, template.margin_y
    )


def apply_watermark(
    photo: Image.Image,
    template: models.Template,
    tpl_dir: Path,
    values: dict[str, str],
) -> Image.Image:
    """给一张照片加水印，返回 RGBA 图。"""
    photo = ImageOps.exif_transpose(photo)
    photo = photo.convert("RGBA")

    tpl_dir = Path(tpl_dir)
    target_w, _target_h = card_target_size(template, tpl_dir, photo.size)
    card = render_card(template, tpl_dir, values, target_w)
    pos = card_position(template, photo.size, card.size)
    out = photo.copy()
    out.alpha_composite(card, pos)
    return out


def preview_values(
    template: models.Template,
    time_text: str | None = None,
) -> dict[str, str]:
    if time_text:
        display = timeparse.format_time(time_text, template.time_format)
    else:
        try:
            display = datetime.now().strftime(template.time_format or models.DEFAULT_TIME_FORMAT)
        except ValueError:
            display = datetime.now().strftime(models.DEFAULT_TIME_FORMAT)
    return {
        "time": display,
        "name": template.default_name,
        "remark": template.default_remark,
    }
