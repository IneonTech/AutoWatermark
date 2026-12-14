"""无界面冒烟测试：模板创建、渲染、时间解析。"""

from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PIL import Image, ImageDraw  # noqa: E402

from app import fonts, models, rendering, store, timeparse  # noqa: E402

OUT = Path(__file__).resolve().parent / "output"


def make_card(path: Path) -> None:
    img = Image.new("RGBA", (1200, 500), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.rounded_rectangle(
        [0, 0, 1199, 499], radius=40, fill=(0, 0, 0, 150), outline=(255, 255, 255, 220), width=4
    )
    img.save(path)


def make_photo(path: Path) -> None:
    img = Image.new("RGB", (1600, 1200), (60, 120, 180))
    draw = ImageDraw.Draw(img)
    for y in range(0, 1200, 40):
        draw.rectangle([0, y, 1600, y + 20], fill=(70, 140 + (y % 100), 200))
    img.save(path, quality=92)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    card = OUT / "card.png"
    photo = OUT / "photo.jpg"
    make_card(card)
    make_photo(photo)

    templates_root = OUT / "templates"
    if templates_root.exists():
        import shutil

        shutil.rmtree(templates_root)

    s = store.Store(templates_root)
    template, folder = s.create("测试模板", card)
    template.default_name = "张三"
    template.default_remark = "现场巡检"
    template.scale_ratio = 0.45
    template.time_format = "%Y年%m月%d日 %H:%M"

    # 自定义字体文件（复制进模板目录，相对路径解析）
    import shutil

    font_src = fonts.font_file_for_family("Arial")
    assert font_src
    shutil.copyfile(font_src, folder / "custom.ttf")
    template.fields[0].font_file = "custom.ttf"
    s.save(template, folder)

    loaded, loaded_dir = s.load("测试模板")
    assert loaded.name == "测试模板"
    assert len(loaded.fields) == 3, loaded.fields
    assert loaded.fields[0].font_file == "custom.ttf"
    resolved = fonts.resolve_font(
        loaded.fields[0].font_family, False, loaded.fields[0].font_file, loaded_dir
    )
    assert resolved and Path(resolved).name == "custom.ttf", resolved

    with Image.open(photo) as im:
        values = rendering.preview_values(loaded, "2026-12-08 19:48")
        out = rendering.apply_watermark(im, loaded, loaded_dir, values)
    assert values["time"] == "2026年12月08日 19:48", values
    assert out.size == (1600, 1200), out.size

    # 不同输出宽度下的排版必须一致：小尺寸应是设计尺寸整体缩放的结果
    full_card = rendering.render_card(loaded, loaded_dir, values, 1200)
    small_card = rendering.render_card(loaded, loaded_dir, values, 220)
    expected_small = full_card.resize(
        small_card.size, Image.Resampling.LANCZOS
    )
    assert small_card.tobytes() == expected_small.tobytes(), (
        "缩小时文字换行/间距发生变化"
    )

    result_path = OUT / "result.jpg"
    out.convert("RGB").save(result_path, quality=92)

    # 自由定位（预览拖动后会使用这条路径）
    loaded.position_mode = "free"
    loaded.pos_x = 0.2
    loaded.pos_y = 0.3
    card_w, card_h = rendering.card_target_size(loaded, loaded_dir, (1600, 1200))
    pos = rendering.card_position(loaded, (1600, 1200), (card_w, card_h))
    assert pos == (320, 360), pos
    with Image.open(photo) as im:
        out_free = rendering.apply_watermark(im, loaded, loaded_dir, values)
    assert out_free.size == (1600, 1200)

    # 锚点 + 相对边距应适配不同分辨率
    adapted = models.Template(
        name="adapt",
        anchor="bottom-right",
        scale_ratio=0.35,
        margin_x=0.1,
        margin_y=0.1,
        fields=[],
    )
    for size in ((1600, 1200), (800, 600), (2000, 1500)):
        card_w, card_h = rendering.card_target_size(adapted, folder, size)
        x, y = rendering.card_position(adapted, size, (card_w, card_h))
        assert size[0] - x - card_w == round(size[0] * 0.1), (size, x, card_w)
        assert size[1] - y - card_h == round(size[1] * 0.1), (size, y, card_h)

    # 自动缩放与固定尺寸
    loaded.auto_size = True
    full_w, _ = rendering.card_target_size(loaded, folder, (1600, 1200))
    half_w, _ = rendering.card_target_size(loaded, folder, (800, 600))
    assert full_w == round(half_w * 2), (full_w, half_w)
    loaded.auto_size = False
    loaded.fixed_width = 300
    for size in ((1600, 1200), (800, 600)):
        fixed_w, _ = rendering.card_target_size(loaded, folder, size)
        assert fixed_w == 300, (size, fixed_w)
    # 自动缩放按图片面积：相同面积的 1200×1800 与 2400×900 水印宽度相同
    area_template = models.Template(
        name="area",
        card_file="card.png",
        scale_ratio=0.4,
        auto_size=True,
        reference_aspect=4.0 / 3.0,
        fields=[],
    )
    base_w, _ = rendering.card_target_size(area_template, folder, (1200, 900))
    tall_w, _ = rendering.card_target_size(area_template, folder, (1200, 1800))
    wide_w, _ = rendering.card_target_size(area_template, folder, (2400, 900))
    assert base_w == 480, base_w
    assert tall_w == wide_w, (tall_w, wide_w)
    assert tall_w > base_w, (tall_w, base_w)

    loaded.auto_size = True
    loaded.fixed_width = 0

    with Image.open(photo) as orig:
        orig_rgba = orig.convert("RGBA")
    box = (780, 820, 1600, 1200)
    a = orig_rgba.crop(box).tobytes()
    b = out.crop(box).tobytes()
    changed = sum(1 for i in range(0, len(a), 4) if a[i : i + 3] != b[i : i + 3])
    assert changed > 5000, f"水印区域变化像素太少: {changed}"

    # 时间解析
    dt = timeparse.parse_time("2026年12月8日 19:48")
    assert dt is not None and dt.hour == 19 and dt.day == 8
    assert timeparse.parse_time("2026/12/08 19:48:30").second == 30
    assert timeparse.format_time("2026-12-08 19:48", "%Y/%m/%d %H:%M") == "2026/12/08 19:48"
    assert timeparse.format_time("没写时间", "%Y") == "没写时间"

    # 只写日期时，不再补 00:00
    assert timeparse.format_time("2026-01-01", "%Y年%m月%d日 %H:%M") == "2026年01月01日"
    assert (
        timeparse.format_time("2026-01-01 09:30", "%Y年%m月%d日 %H:%M")
        == "2026年01月01日 09:30"
    )
    assert timeparse.format_time("2026-01-01", "%Y-%m-%d %H:%M:%S") == "2026-01-01"
    assert (
        timeparse.format_time("2026-01-01T09:30", "%Y-%m-%dT%H:%M")
        == "2026-01-01T09:30"
    )
    assert timeparse.format_time("2026-01-01", "%Y年%m月%d日%H时%M分") == "2026年01月01日"

    # 点号作为日期和时间分隔符
    dot_fmt = "%Y年%m月%d日 %H:%M"
    assert timeparse.format_time("2026.01.01", dot_fmt) == "2026年01月01日"
    assert (
        timeparse.format_time("2026.01.01 09.30", dot_fmt)
        == "2026年01月01日 09:30"
    )
    assert (
        timeparse.format_time("2026.01.01.09.30", dot_fmt)
        == "2026年01月01日 09:30"
    )

    # 点分隔的显示格式预设
    assert "%Y.%m.%d" in models.TIME_FORMAT_PRESETS
    assert timeparse.format_time("2026-12-01", "%Y.%m.%d") == "2026.12.01"

    # 只写月日时，年份默认为本机当前年份
    year = datetime.now().year
    assert timeparse.format_time("01.01", dot_fmt) == f"{year}年01月01日"
    assert timeparse.format_time("1月1日", dot_fmt) == f"{year}年01月01日"
    assert (
        timeparse.format_time("01.01 09.30", dot_fmt)
        == f"{year}年01月01日 09:30"
    )
    assert timeparse.format_time("12-08", "%Y/%m/%d") == f"{year}/12/08"

    # 字体解析：预设、注册表族名、粗体
    for family in ("微软雅黑", "Microsoft YaHei", "Arial"):
        path = fonts.font_file_for_family(family)
        assert path and Path(path).is_file(), (family, path)
    bold_path = fonts.font_file_for_family("Arial", bold=True)
    assert bold_path and Path(bold_path).is_file(), bold_path

    # 中文字形检测：Arial 不含中文，微软雅黑包含
    assert fonts.has_cjk_glyphs(fonts.font_file_for_family("Arial")) is False
    assert fonts.has_cjk_glyphs(fonts.font_file_for_family("微软雅黑")) is True

    # Arial / 不存在的字体渲染中文时，应自动回退，不同汉字不会变成同一个方框
    def render_char(ch: str, family: str) -> bytes:
        tpl = models.Template(
            name="font_test",
            card_file="card.png",
            fields=[
                models.Field(
                    role="text", text=ch, x=100, y=100, font_size=160,
                    width=800, font_family=family,
                )
            ],
        )
        return rendering.render_card(tpl, folder, {}, 1200).tobytes()

    assert render_char("年", "Arial") != render_char("月", "Arial")
    assert render_char("年", "不存在的字体") != render_char("月", "不存在的字体")

    # 模板导出 / 导入（含卡片和自定义字体文件）
    export_path = OUT / "exported_template.awtpl"
    s.export_template(loaded.name, export_path)
    imported, imported_dir = s.import_template(export_path)
    assert len(imported.fields) == len(loaded.fields)
    assert (imported_dir / "card.png").is_file()
    assert (imported_dir / "custom.ttf").is_file()
    assert imported.default_name == loaded.default_name

    # 模板重命名 / 再制
    renamed, renamed_dir = s.rename("测试模板", "重命名模板")
    assert renamed.name == "重命名模板"
    assert renamed_dir.is_dir() and not folder.exists()
    duplicated, duplicated_dir = s.duplicate("重命名模板")
    assert duplicated.name.startswith("重命名模板_副本")
    assert duplicated_dir.is_dir()
    assert (duplicated_dir / "card.png").is_file()

    print(f"OK: 渲染成功，水印区域变化像素 {changed}")
    print(f"示例输出: {result_path}")


if __name__ == "__main__":
    main()
