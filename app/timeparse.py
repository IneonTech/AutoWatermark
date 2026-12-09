"""时间文本解析与格式化。"""

from __future__ import annotations

import re
from datetime import datetime

_PATTERN = re.compile(
    r"(?P<y>\d{4})\s*[-/.年]\s*(?P<m>\d{1,2})\s*[-/.月]\s*(?P<d>\d{1,2})\s*日?"
    r"(?:\s*[.]?\s*(?P<H>\d{1,2})\s*[:：时.]\s*(?P<M>\d{1,2})"
    r"(?:\s*[:：分.]\s*(?P<S>\d{1,2}))?\s*[秒]?)?"
)

_MD_PATTERN = re.compile(
    r"(?<!\d)(?P<m>\d{1,2})\s*[.\-/月]\s*(?P<d>\d{1,2})\s*日?"
    r"(?:\s*[.]?\s*(?P<H>\d{1,2})\s*[:：时.]\s*(?P<M>\d{1,2})"
    r"(?:\s*[:：分.]\s*(?P<S>\d{1,2}))?\s*[秒]?)?"
)

_TIME_DIRECTIVE = re.compile(r"%(?:H|I|M|S|f|p|X|T)")
_TIME_IN_TEXT = re.compile(r"[T\s]\d{1,2}[:：]\d{1,2}")


def parse_time_detail(text: str) -> tuple[datetime | None, bool]:
    """解析日期时间，并返回输入里是否包含时分。

    支持 2026-12-08 19:48、2026/12/08 19:48:30、2026年12月8日 19时48分 等写法。
    """
    if not text:
        return None, False
    text = text.strip()
    if not text:
        return None, False

    m = _PATTERN.search(text)
    if m:
        try:
            dt = datetime(
                int(m.group("y")),
                int(m.group("m")),
                int(m.group("d")),
                int(m.group("H") or 0),
                int(m.group("M") or 0),
                int(m.group("S") or 0),
            )
        except ValueError:
            return None, False
        has_time = m.group("H") is not None
        if not has_time:
            # 2026-01-01T09:30 这类 ISO 写法
            time_match = re.search(
                r"T\s*(\d{1,2})\s*[:：]\s*(\d{1,2})(?:\s*[:：]\s*(\d{1,2}))?", text
            )
            if time_match:
                dt = dt.replace(
                    hour=int(time_match.group(1)),
                    minute=int(time_match.group(2)),
                    second=int(time_match.group(3) or 0),
                )
                has_time = True
        return dt, has_time

    md = _MD_PATTERN.search(text)
    if md:
        try:
            dt = datetime(
                datetime.now().year,
                int(md.group("m")),
                int(md.group("d")),
                int(md.group("H") or 0),
                int(md.group("M") or 0),
                int(md.group("S") or 0),
            )
        except ValueError:
            return None, False
        return dt, md.group("H") is not None

    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00")).replace(tzinfo=None)
    except ValueError:
        return None, False
    return dt, bool(_TIME_IN_TEXT.search(text))


def parse_time(text: str) -> datetime | None:
    return parse_time_detail(text)[0]


def _format_without_time(fmt: str) -> str:
    """把格式里的时分秒指令去掉，并清理遗留的分隔符。"""
    cleaned = _TIME_DIRECTIVE.sub("", fmt)
    cleaned = cleaned.replace("（）", "").replace("()", "")
    cleaned = re.sub(r"\s+", " ", cleaned)
    cleaned = re.sub(r"[\s:：T时分秒]+$", "", cleaned)
    return cleaned.strip()


def format_time(text: str, fmt: str) -> str:
    """按模板格式输出。

    如果用户只写了日期、没有写时分，则自动省略格式里的时分秒部分，
    例如输入 2026-01-01，模板 %Y年%m月%d日 %H:%M，输出 2026年01月01日。
    """
    dt, has_time = parse_time_detail(text)
    if dt is None:
        return text.strip()

    use_fmt = fmt or ""
    if use_fmt and not has_time:
        use_fmt = _format_without_time(use_fmt)
    try:
        return dt.strftime(use_fmt) if use_fmt else ""
    except ValueError:
        return text.strip()
