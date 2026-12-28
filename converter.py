"""检查 EPUB 容器，在临时目录完成单本转换。"""

import os
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path
from zipfile import BadZipFile, ZipFile


def check_epub(source: Path) -> None:
    if source.suffix.lower() != ".epub":
        raise ValueError("只接受 .epub 文件。")
    if not source.is_file():
        raise FileNotFoundError(f"找不到文件 {source}")

    try:
        with ZipFile(source) as book:
            container = ET.fromstring(book.read("META-INF/container.xml"))
            package_path = container.find(".//{*}rootfile")
            if package_path is None or not package_path.get("full-path"):
                raise ValueError("EPUB 未声明内容清单。")
            package = ET.fromstring(book.read(package_path.attrib["full-path"]))
    except (BadZipFile, LookupError, ET.ParseError) as exc:
        raise ValueError(f"无法读取 EPUB 结构，{exc}") from exc

    for meta in package.findall("{*}metadata/{*}meta"):
        name = meta.get("name", "").lower()
        value = meta.get("content", "").strip().lower()
        layout = meta.get("property") == "rendition:layout" and (meta.text or "").strip() == "pre-paginated"
        if layout or (name, value) in {("fixed-layout", "true"), ("book-type", "comic")}:
            raise ValueError("仅支持可重排的 EPUB 文字书。")

    # 只检查清单和阅读顺序，正文由所选转换器解析。
    chapters = {
        item.get("id")
        for item in package.findall("{*}manifest/{*}item")
        if item.get("media-type") in {"application/xhtml+xml", "text/html"} and item.get("id")
    }
    if not any(ref.get("idref") in chapters for ref in package.findall("{*}spine/{*}itemref")):
        raise ValueError("EPUB 阅读顺序中未找到 HTML 正文。")


def convert_to_kfx(source: Path, output_dir: Path, *, use_calibre: bool = False) -> Path:
    source = source.absolute()
    check_epub(source)
    output_dir = output_dir.absolute()
    output_dir.mkdir(parents=True, exist_ok=True)
    target = output_dir / source.with_suffix(".kfx").name
    if target.exists() or target.is_symlink():
        raise FileExistsError(f"输出已存在，跳过 {target}")

    # 同一文件系统内发布成品，避免半成品或并发任务覆盖已有文件。
    with tempfile.TemporaryDirectory(dir=output_dir, prefix=".epub2kfx-") as tmp:
        staged = Path(tmp) / "book.kfx"
        if use_calibre:
            from calibre import run_kfx_output as convert
        else:
            try:
                from native import run_python as convert
            except ImportError as exc:
                raise RuntimeError(f"{exc}，请执行 python -m pip install -r requirements.txt") from exc
        convert(source, staged)
        if os.name == "nt":
            staged.rename(target)
        else:
            os.link(staged, target)
    return target
