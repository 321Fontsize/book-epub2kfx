"""Read EPUB 2/3 in spine order. Never extract member paths to the filesystem."""

import posixpath
import re
from collections import defaultdict
from io import BytesIO
from urllib.parse import unquote, urlsplit

from lxml import etree as ET
from PIL import Image

from styles import resolve_styles
from vendor.kfxgen.converter import _prepend_keys, _resolve_link_target, extract_blocks_from_html

TYPE = "{http://www.idpf.org/2007/ops}type"
XLINK = "{http://www.w3.org/1999/xlink}href"


def text(elem):
    return "".join(elem.itertext()).strip()


def content_key(s):
    return re.sub(r"[\s\u200b\u00ad\ufeff\u2060\u200c]", "", s)


def path_for(doc, href):
    url = urlsplit(href)
    if url.scheme or url.netloc:
        raise ValueError(f"不支持外部资源 {href}")
    path = posixpath.normpath(posixpath.join(posixpath.dirname(doc), unquote(url.path)))
    if path == ".." or path.startswith(("../", "/")):
        raise ValueError(f"无效的 EPUB 路径 {href}")
    return path


def image_bytes(data, name):
    with Image.open(BytesIO(data)) as image:
        if getattr(image, "is_animated", False):
            raise ValueError(f"无法无损保留动画图片 {name}")
        if image.format in {"JPEG", "PNG"}:
            image.verify()
            return data
        out = BytesIO()
        image.convert("RGBA").save(out, "PNG")
        return out.getvalue()


class Epub:
    def __init__(self, archive):
        self.zip = archive
        self.images = {}
        self.warnings = set()
        self.notes = set()
        self.links = set()
        self.link_text = defaultdict(list)
        self.cover_keys = []
        self.targets = defaultdict(set)
        self.landmarks = []
        self.toc = []
        self.chapters = []
        self.parts = []
        self.resource_refs = []
        self.sheets = {}
        root = self.xml("META-INF/container.xml").find(".//{*}rootfile")
        opf = root.get("full-path")
        package = self.xml(opf)
        self.manifest = {
            e.get("id"): path_for(opf, e.get("href"))
            for e in package.findall("{*}manifest/{*}item")
            if not urlsplit(e.get("href")).scheme
        }
        meta = package.find("{*}metadata")
        authors = [text(a) for a in meta.findall("{*}creator") if text(a)]
        self.metadata = dict(
            title=meta.findtext("{*}title") or "无题",
            author=" & ".join(authors), authors=authors or None,
            language=meta.findtext("{*}language") or "und",
            publisher=meta.findtext("{*}publisher") or "",
            description=meta.findtext("{*}description") or None,
            issue_date=(meta.findtext("{*}date") or "")[:10] or None,
        )
        cover = meta.find("{*}meta[@name='cover']")
        self.cover = self.manifest.get(cover.get("content")) if cover is not None else None
        nav = ncx = None
        spine = package.find("{*}spine")
        for e in package.findall("{*}manifest/{*}item"):
            name = self.manifest.get(e.get("id"))
            props = e.get("properties", "").split()
            if "cover-image" in props:
                self.cover = name
            if "nav" in props:
                nav = name
            if e.get("media-type") == "application/x-dtbncx+xml":
                ncx = name
        if nav:
            self.read_nav(nav)
        if not self.toc and ncx:
            self.read_ncx(self.manifest.get(spine.get("toc"), ncx))
        for ref in package.findall("{*}guide/{*}reference"):
            kind = {"toc": "toc", "text": "start"}.get(ref.get("type"))
            if kind and not any(m[0] == kind for m in self.landmarks):
                self.landmarks.append((kind, ref.get("title") or kind, self.target(opf, ref)))
        if self.cover:
            self.load_image(self.cover)
        order = [self.manifest[e.get("idref")] for e in spine.findall("{*}itemref")]
        for i, name in enumerate(order, 1):
            if i == 1 or i % 100 == 0 or i == len(order):
                print(f"读取章节 {i}/{len(order)}", flush=True)
            self.chapter(name)
        if not self.chapters:
            raise ValueError("未找到可转换的内容。")
        if self.toc:
            # The writer resolves sub-entries against the entire book. Preserve
            # the source TOC order even when it differs from the spine.
            self.chapters[0]["sub_entries"] = self.toc
        else:
            self.warnings.add("原书没有目录，按阅读顺序生成章节入口")
            for ch in self.chapters:
                ch["_omit_from_toc"] = False
                ch["_omit_title_heading"] = True
                ch["title"] = ch["label"]

    def xml(self, name):
        parser = ET.XMLParser(resolve_entities=False, load_dtd=False, no_network=True,
                              remove_comments=True, remove_pis=True)
        root = ET.fromstring(self.zip.read(name), parser)
        if next(root.iter(ET.Entity), None) is not None:
            raise ValueError(f"{name} 含未解析的实体")
        return root

    def target(self, name, elem, attr="href"):
        key = _resolve_link_target(elem.get(attr), name)
        if not key:
            raise ValueError(f"无效的目录目标 {name} {elem.get(attr)}")
        doc, _, anchor = key.partition("#")
        self.targets[doc].add(anchor)
        return key

    def read_nav(self, name):
        for nav in self.xml(name).iter("{*}nav"):
            kind = nav.get(TYPE, "").split()
            for a in nav.iter("{*}a"):
                if "toc" in kind:
                    depth = sum(1 for _ in a.iterancestors("{*}li")) - 1
                    self.toc.append(dict(title=text(a), level=max(0, depth), key=self.target(name, a)))
                elif "landmarks" in kind:
                    for token in a.get(TYPE, "").split():
                        mark = {"bodymatter": "start", "toc": "toc"}.get(token)
                        if mark:
                            self.landmarks.append((mark, text(a), self.target(name, a)))

    def read_ncx(self, name):
        for point in self.xml(name).iter("{*}navPoint"):
            label = text(point.find("{*}navLabel"))
            level = sum(1 for _ in point.iterancestors("{*}navPoint"))
            key = self.target(name, point.find("{*}content"), "src")
            self.toc.append(dict(title=label, level=level, key=key))

    def load_image(self, name):
        if name not in self.images:
            try:
                self.images[name] = image_bytes(self.zip.read(name), name)
            except KeyError as exc:
                raise ValueError(f"EPUB 内缺少图片 {name}") from exc

    def css(self, name, doc):
        for e in doc.iter("{*}style", "{*}link"):
            if e.tag.endswith("style"):
                yield text(e)
            elif "stylesheet" in e.get("rel", "").split():
                try:
                    sheet = path_for(name, e.get("href", ""))
                    if sheet not in self.sheets:
                        self.sheets[sheet] = self.zip.read(sheet).decode("utf-8-sig")
                    yield self.sheets[sheet]
                except (KeyError, ValueError):
                    self.warnings.add(f"无法加载样式表 {e.get('href')}")

    def chapter(self, name):
        doc = self.xml(name)
        body = doc.find("{*}body")
        if body is None:
            raise ValueError(f"{name} 缺少正文")
        for e in body.iter("{*}video", "{*}audio", "{*}canvas", "{*}object", "{*}math",
                           "{*}path", "{*}rect", "{*}circle", "{*}polygon", "{*}line", "{*}use"):
            raise ValueError(f"{name} 含无法可靠保留的元素 {e.tag}")
        sheets = list(self.css(name, doc))
        for e in list(body.iter("{*}script", "{*}style")):
            parent = e.getparent()
            prev = e.getprevious()
            if prev is not None:
                prev.tail = (prev.tail or "") + (e.tail or "")
            else:
                parent.text = (parent.text or "") + (e.tail or "")
            parent.remove(e)
        for a in body.iter("{*}a"):
            if a.get("href"):
                key = _resolve_link_target(a.get("href"), name)
                if key:
                    self.links.add(key)
                    ref = "noteref" in a.get(TYPE, "").split()
                    self.link_text[key, ref].append(content_key(text(a)))
                elif not urlsplit(a.get("href")).scheme:
                    raise ValueError(f"{name} 有无效的链接 {a.get('href')}")
        for e in body.iter():
            if "footnote" in e.get(TYPE, "").split():
                self.notes.update(name + "#" + x.get("id") for x in e.iter() if x.get("id"))
                if e.find(".//{*}table") is not None:
                    self.warnings.add("脚注含表格，弹窗可能仅显示表前文字，表格保留在阅读顺序中")
        pictures = []
        for img in body.iter("{*}img", "{*}image"):
            src = img.get("src") or img.get(XLINK) or img.get("href")
            if not src:
                raise ValueError(f"{name} 有缺少来源的图片")
            pic = path_for(name, src)
            self.load_image(pic)
            pictures.append(pic)
        source = content_key(text(body))
        # Some EPUBs put the chapter's only ID on the body or html element.
        keys = [name] + [name + "#" + e.get("id") for e in (doc, body) if e.get("id")]
        if not source and pictures == [self.cover] and not self.chapters and not self.cover_keys:
            self.cover_keys = [name] + [name + "#" + e.get("id") for e in doc.iter() if e.get("id")]
            return
        self.resource_refs.extend(pictures)
        self.parts.append(source)
        styles = resolve_styles(doc, sheets, self.warnings)
        flattened = []
        blocks = extract_blocks_from_html(
            doc, base_href=name, style_resolver=styles, native_tables=True,
            tables_seen=flattened, toc_targets=self.targets[name], keep_nav_listings=True,
        )
        if flattened:
            self.warnings.add(f"{name} 的 {len(flattened)} 张表格按行显示")
        if not blocks:
            if source or pictures:
                raise ValueError(f"{name} 的内容无法解析")
            return
        _prepend_keys(blocks[0], keys)
        self.chapters.append(dict(
            title="", label=doc.findtext(".//{*}title") or name, blocks=blocks,
            text="\n\n".join(b.get("text", "") for b in blocks) or " ",
            _omit_from_toc=True, _omit_title_heading=True,
        ))
