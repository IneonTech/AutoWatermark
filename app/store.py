"""模板存储：每个模板一个文件夹（template.json + card.png）。"""

from __future__ import annotations

import json
import os
import re
import shutil
import zipfile
from pathlib import Path

from PIL import Image

from . import models
from .paths import APP_DIR


def default_fields(w: int, h: int) -> list[models.Field]:
    """新模板的默认文字布局（用户可随意拖动）。"""
    margin = round(w * 0.06)
    text_w = round(w * 0.88)
    base = max(12, round(h * 0.085))
    return [
        models.Field(
            role="time", text="时间",
            x=margin, y=round(h * 0.28),
            font_size=max(14, round(h * 0.105)), width=text_w,
        ),
        models.Field(
            role="name", text="名称",
            x=margin, y=round(h * 0.46), font_size=base, width=text_w,
        ),
        models.Field(
            role="remark", text="备注",
            x=margin, y=round(h * 0.58), font_size=base, width=text_w,
        ),
    ]


class Store:
    def __init__(self, root: Path | None = None):
        if root is None:
            env_root = os.environ.get("AUTOWATERMARK_TEMPLATES")
            root = Path(env_root) if env_root else APP_DIR / "templates"
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    # ---------- 读取 ----------

    def _dirs(self) -> list[Path]:
        return sorted(
            (p for p in self.root.iterdir() if p.is_dir() and (p / "template.json").exists()),
            key=lambda p: p.name.lower(),
        )

    def names(self) -> list[str]:
        return [p.name for p in self._dirs()]

    def load(self, name: str) -> tuple[models.Template, Path]:
        folder = self.root / self.safe_name(name)
        data = json.loads((folder / "template.json").read_text(encoding="utf-8"))
        template = models.Template.from_dict(data)
        template.name = folder.name
        return template, folder

    # ---------- 写入 ----------

    @staticmethod
    def safe_name(name: str) -> str:
        name = re.sub(r'[\\/:*?"<>|]', "_", (name or "").strip())
        return name or "模板"

    def _unique_dir(self, name: str) -> Path:
        base = self.safe_name(name)
        candidate = self.root / base
        i = 2
        while candidate.exists():
            candidate = self.root / f"{base}_{i}"
            i += 1
        return candidate

    def create(self, name: str, png_path: str | Path) -> tuple[models.Template, Path]:
        with Image.open(png_path) as im:
            image = im.convert("RGBA")
        return self.create_image(name, image)

    def create_image(
        self, name: str, image: Image.Image
    ) -> tuple[models.Template, Path]:
        """用一张现成的图片（如程序生成的纯色底版）创建模板。"""
        folder = self._unique_dir(name)
        folder.mkdir(parents=True)
        card = image.convert("RGBA")
        card.save(folder / "card.png")
        w, h = card.size
        template = models.Template(name=folder.name, fields=default_fields(w, h))
        self.save(template, folder)
        return template, folder

    def save(self, template: models.Template, folder: Path) -> None:
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "template.json").write_text(
            json.dumps(template.to_dict(), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def delete(self, name: str) -> None:
        folder = self.root / self.safe_name(name)
        if folder.exists():
            shutil.rmtree(folder)

    def rename(self, old: str, new: str) -> tuple[models.Template, Path]:
        """重命名模板文件夹，并同步 template.json 里的名称。"""
        old_folder = self.root / self.safe_name(old)
        if not (old_folder / "template.json").is_file():
            raise FileNotFoundError(f"模板不存在：{old}")
        base = self.safe_name(new)
        if not base:
            raise ValueError("模板名称不能为空")
        new_folder = self.root / base
        if new_folder.exists():
            raise FileExistsError(f"已存在同名模板：{base}")
        old_folder.rename(new_folder)
        template, folder = self.load(base)
        template.name = base
        self.save(template, folder)
        return template, folder

    def duplicate(self, name: str) -> tuple[models.Template, Path]:
        """复制模板文件夹，生成「原名_副本」。"""
        source = self.root / self.safe_name(name)
        if not (source / "template.json").is_file():
            raise FileNotFoundError(f"模板不存在：{name}")
        folder = self._unique_dir(f"{self.safe_name(name)}_副本")
        shutil.copytree(source, folder)
        template, folder = self.load(folder.name)
        template.name = folder.name
        self.save(template, folder)
        return template, folder

    # ---------- 导入 / 导出 ----------

    def export_template(self, name: str, dest: str | Path) -> None:
        """把模板文件夹打包成 .awtpl（本质是 zip）。"""
        folder = self.root / self.safe_name(name)
        if not (folder / "template.json").is_file():
            raise FileNotFoundError(f"模板不存在：{name}")
        dest = Path(dest)
        with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as archive:
            for path in sorted(folder.rglob("*")):
                if path.is_file():
                    archive.write(path, path.relative_to(folder).as_posix())

    def import_template(
        self, src: str | Path, name: str | None = None
    ) -> tuple[models.Template, Path]:
        """从 .awtpl / zip 导入模板，返回新模板和目录。"""
        src = Path(src)
        with zipfile.ZipFile(src) as archive:
            names = set(archive.namelist())
            if "template.json" not in names:
                raise ValueError("不是有效的模板文件（缺少 template.json）")
            try:
                data = json.loads(archive.read("template.json").decode("utf-8"))
                template = models.Template.from_dict(data)
            except Exception as exc:  # noqa: BLE001
                raise ValueError(f"模板配置无法解析：{exc}") from exc

            base = (name or src.stem or template.name or "导入模板").strip()
            folder = self._unique_dir(base)
            folder.mkdir(parents=True)
            root = folder.resolve()
            try:
                for member in archive.infolist():
                    if member.is_dir():
                        continue
                    target = (folder / member.filename).resolve()
                    try:
                        target.relative_to(root)
                    except ValueError as exc:
                        raise ValueError("模板文件包含非法路径") from exc
                    target.parent.mkdir(parents=True, exist_ok=True)
                    with archive.open(member) as source, open(target, "wb") as output:
                        shutil.copyfileobj(source, output)
            except Exception:
                shutil.rmtree(folder, ignore_errors=True)
                raise

        if not (folder / template.card_file).is_file():
            shutil.rmtree(folder, ignore_errors=True)
            raise ValueError("模板缺少卡片图片")

        template.name = folder.name
        self.save(template, folder)
        return template, folder
