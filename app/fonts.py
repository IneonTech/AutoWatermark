"""字体解析：把界面里的字体名称映射到 Pillow 可用的字体文件。

来源优先级：
1. 字段里自定义的字体文件
2. 常见中文字体预设
3. Windows 注册表 Fonts 项（覆盖绝大多数已安装字体）
4. 扫描字体目录的 name 表（兜底）
"""

from __future__ import annotations

import os
import re
import threading
from pathlib import Path

FONT_DIR = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"

# 常见中文字体：字体名 -> (常规文件, 粗体文件)
PRESETS: dict[str, tuple[str, str | None]] = {
    "微软雅黑": ("msyh.ttc", "msyhbd.ttc"),
    "黑体": ("simhei.ttf", None),
    "宋体": ("simsun.ttc", None),
    "楷体": ("simkai.ttf", None),
    "仿宋": ("simfang.ttf", None),
    "等线": ("Deng.ttf", "Dengb.ttf"),
    "Arial": ("arial.ttf", "arialbd.ttf"),
    "Times New Roman": ("times.ttf", "timesbd.ttf"),
}

_BOLD_WORDS = ("bold", "black", "heavy", "semibold", "demibold")
_LIGHT_WORDS = ("light", "thin", "extralight", "semilight", "ultralight")
_ITALIC_WORDS = ("italic", "oblique")

_LOCK = threading.Lock()
_REGULAR_MAP: dict[str, str] | None = None
_BOLD_MAP: dict[str, str] | None = None
_SCAN_REGULAR: dict[str, str] | None = None
_SCAN_BOLD: dict[str, str] | None = None

_CJK_CACHE: dict[str, bool] = {}
_CJK_LOCK = threading.Lock()
FALLBACK_FAMILIES = ("微软雅黑", "黑体", "宋体", "楷体", "等线")


def normalize(name: str) -> str:
    return re.sub(r"\s+", "", (name or "")).lower()


def available_presets() -> list[str]:
    """返回本机实际存在的预设字体名。"""
    return [name for name, (regular, _bold) in PRESETS.items() if (FONT_DIR / regular).exists()]


def _font_dirs() -> list[Path]:
    dirs = [FONT_DIR]
    local = os.environ.get("LOCALAPPDATA")
    if local:
        dirs.append(Path(local) / "Microsoft" / "Windows" / "Fonts")
    return dirs


def _custom_path(custom_file: str, base_dir: Path | None) -> Path | None:
    if not custom_file:
        return None
    p = Path(custom_file)
    candidates: list[Path] = []
    if p.is_absolute():
        candidates.append(p)
    else:
        if base_dir is not None:
            candidates.append(Path(base_dir) / p)
        candidates.append(FONT_DIR / p.name)
        candidates.append(p)
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return None


def _register(maps: dict[str, dict[str, str]], display_name: str, path: Path) -> None:
    """把注册表里的一条字体记录拆成字体族名，分别记入常规/粗体表。"""
    name = re.sub(r"\s*\([^)]*\)\s*$", "", display_name).strip()
    for part in re.split(r"\s*&\s*", name):
        part = part.strip()
        if not part:
            continue
        low = part.lower()
        if any(word in low for word in _ITALIC_WORDS):
            continue
        key = normalize(part)
        if any(word in low for word in _BOLD_WORDS):
            base = normalize(
                re.sub(r"(?i)\b(bold|black|heavy|semibold|demibold)\b", "", part)
            )
            if base:
                maps["bold"].setdefault(base, str(path))
        elif any(word in low for word in _LIGHT_WORDS):
            continue
        else:
            maps["regular"].setdefault(key, str(path))


def _build_registry_maps() -> None:
    global _REGULAR_MAP, _BOLD_MAP
    if _REGULAR_MAP is not None:
        return
    maps: dict[str, dict[str, str]] = {"regular": {}, "bold": {}}
    try:
        import winreg
    except ImportError:
        _REGULAR_MAP, _BOLD_MAP = maps["regular"], maps["bold"]
        return

    subkey = r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Fonts"
    for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        try:
            with winreg.OpenKey(hive, subkey) as key:
                index = 0
                while True:
                    try:
                        name, value, _kind = winreg.EnumValue(key, index)
                    except OSError:
                        break
                    index += 1
                    if not isinstance(name, str) or not isinstance(value, str):
                        continue
                    path = Path(value)
                    if not path.is_absolute():
                        path = FONT_DIR / value
                    if path.is_file():
                        _register(maps, name, path)
        except OSError:
            continue
    _REGULAR_MAP, _BOLD_MAP = maps["regular"], maps["bold"]


def _build_scan_maps() -> None:
    global _SCAN_REGULAR, _SCAN_BOLD
    if _SCAN_REGULAR is not None:
        return
    maps: dict[str, dict[str, str]] = {"regular": {}, "bold": {}}
    try:
        from PIL import ImageFont
    except ImportError:
        _SCAN_REGULAR, _SCAN_BOLD = maps["regular"], maps["bold"]
        return

    for folder in _font_dirs():
        if not folder.is_dir():
            continue
        for path in folder.iterdir():
            if path.suffix.lower() not in (".ttf", ".ttc", ".otf"):
                continue
            try:
                font = ImageFont.truetype(str(path), 12)
                family, style = font.getname()
            except Exception:  # noqa: BLE001
                continue
            if not family:
                continue
            low = (style or "").lower()
            if any(word in low for word in _ITALIC_WORDS):
                continue
            key = normalize(family)
            if any(word in low for word in _BOLD_WORDS):
                maps["bold"].setdefault(key, str(path))
            elif any(word in low for word in _LIGHT_WORDS):
                continue
            else:
                maps["regular"].setdefault(key, str(path))
    _SCAN_REGULAR, _SCAN_BOLD = maps["regular"], maps["bold"]


def _registry_maps() -> tuple[dict[str, str], dict[str, str]]:
    with _LOCK:
        _build_registry_maps()
        return _REGULAR_MAP or {}, _BOLD_MAP or {}


def _scan_maps() -> tuple[dict[str, str], dict[str, str]]:
    with _LOCK:
        _build_scan_maps()
        return _SCAN_REGULAR or {}, _SCAN_BOLD or {}


def font_file_for_family(family: str, bold: bool = False) -> str | None:
    """按字体族名查找字体文件。"""
    family = (family or "").strip()
    if not family:
        return None

    if family in PRESETS:
        regular, bold_file = PRESETS[family]
        name = bold_file if bold and bold_file else regular
        if name and (FONT_DIR / name).exists():
            return str(FONT_DIR / name)

    key = normalize(family)
    regular_map, bold_map = _registry_maps()
    if bold and key in bold_map:
        return bold_map[key]
    if key in regular_map:
        return regular_map[key]

    scan_regular, scan_bold = _scan_maps()
    if bold and key in scan_bold:
        return scan_bold[key]
    return scan_regular.get(key)


def resolve_font(
    family: str,
    bold: bool = False,
    custom_file: str = "",
    base_dir: Path | None = None,
) -> str | None:
    """返回字体文件路径；找不到时返回 None。"""
    custom = _custom_path(custom_file, base_dir)
    if custom is not None:
        return str(custom)
    return font_file_for_family(family, bold)


def has_bold_face(family: str, custom_file: str = "", base_dir: Path | None = None) -> bool:
    """所选字体是否有独立粗体文件；没有时渲染器用描边模拟粗体。"""
    if _custom_path(custom_file, base_dir) is not None:
        return False
    if family in PRESETS:
        bold_file = PRESETS[family][1]
        return bool(bold_file) and (FONT_DIR / bold_file).exists()

    key = normalize(family)
    _regular, bold_map = _registry_maps()
    if key in bold_map:
        return True
    _scan_regular, scan_bold = _scan_maps()
    return key in scan_bold


def text_has_cjk(text: str) -> bool:
    """文本中是否包含中日韩字符或全角标点。"""
    for ch in text:
        code = ord(ch)
        if (
            0x3400 <= code <= 0x4DBF
            or 0x4E00 <= code <= 0x9FFF
            or 0xF900 <= code <= 0xFAFF
            or 0x3000 <= code <= 0x303F
            or 0xFF00 <= code <= 0xFFEF
        ):
            return True
    return False


def has_cjk_glyphs(font_path: str | Path) -> bool:
    """判断字体文件是否包含中文字形（用缺字字形对比，带缓存）。"""
    key = str(font_path)
    with _CJK_LOCK:
        cached = _CJK_CACHE.get(key)
    if cached is not None:
        return cached

    supported = False
    try:
        from PIL import ImageFont

        font = ImageFont.truetype(key, 32)
        missing = font.getmask("\U0010fffd")
        cjk = font.getmask("中")
        supported = not (missing.size == cjk.size and bytes(missing) == bytes(cjk))
    except Exception:  # noqa: BLE001
        supported = False

    with _CJK_LOCK:
        _CJK_CACHE[key] = supported
    return supported


def fallback_font_path(bold: bool = False) -> str | None:
    """找一个包含中文字形的后备字体。"""
    for family in FALLBACK_FAMILIES:
        path = font_file_for_family(family, bold)
        if path:
            return path
    return None


def family_name_from_file(path: str | Path) -> str:
    """读取字体文件的字体族名，失败时用文件名。"""
    try:
        from PIL import ImageFont

        font = ImageFont.truetype(str(path), 24)
        family, _style = font.getname()
        return family or Path(path).stem
    except Exception:  # noqa: BLE001
        return Path(path).stem
