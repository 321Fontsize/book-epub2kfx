"""Standalone reflowable KFX backend."""

import logging
from collections import defaultdict
from zipfile import ZipFile

from epub_reader import Epub, content_key
from vendor.kfxgen.inline_style import NOTEREF_FLAG, link_target
from vendor.kfxgen.native_generator import NativeKFXGenerator


class CheckedWriter(NativeKFXGenerator):
    def __init__(self, book):
        super().__init__()
        self.book = book
        self.dropped_cover = False

    def _without_leading_cover(self, chapter, cover_resource_name):
        if self.book.cover_keys:
            return None
        blocks = super()._without_leading_cover(chapter, cover_resource_name)
        self.dropped_cover = blocks is not None
        return blocks

    def _build_chapter_content(self, chapters):
        book = self.book
        if book.cover_keys:
            chapters[0]["blocks"] = [dict(text=chapters[0]["text"], spans=[], anchor_keys=book.cover_keys)]
        data = super()._build_chapter_content(chapters)
        keys = set(data["key_to_chunk"]) | set(data["file_to_chunk"])
        required = book.links | {e["key"] for e in book.toc} | {m[2] for m in book.landmarks}
        missing = sorted(required - keys)
        if missing:
            raise ValueError(f"{len(missing)} 个目标丢失，示例 {missing[:3]}")
        chunks = data["all_chunks"]
        pictures = sum((c["type"] == "image") + len(c.get("pictures") or ()) for c in chunks)
        expected = len(book.resource_refs) + int(bool(book.cover)) - int(self.dropped_cover)
        if pictures != expected:
            raise ValueError(f"图片引用校验失败，原书 {expected}，输出 {pictures}")
        # The writer represents an inline picture with one object placeholder.
        result = content_key("".join(c.get("text", "") for c in chunks if c["type"] == "text")).replace("\ufffc", "")
        source = "".join(book.parts)
        if result != source:
            i = next((i for i, (a, b) in enumerate(zip(source, result)) if a != b),
                     min(len(source), len(result)))
            raise ValueError(f"正文校验失败 {len(source)} / {len(result)}，首个差异位于第 {i+1} 字，"
                             f"{source[max(i-10,0):i+22]!r} / {result[max(i-10,0):i+22]!r}")
        # A link may span multiple styles. Check its label in reading order,
        # keeping ordinary links separate from footnote references.
        labels = defaultdict(list)
        for chunk in chunks:
            for start, length, flags in chunk.get("spans") or ():
                key = link_target(flags)
                if key in book.links:
                    label = chunk["text"][start:start + length].replace("\ufffc", "")
                    labels[key, NOTEREF_FLAG in flags].append(content_key(label))
        for pair, parts in book.link_text.items():
            if pair not in labels or "".join(labels[pair]) != "".join(parts):
                raise ValueError(f"链接文字或标记丢失，目标为 {pair[0]}")
            if pair[1] and pair[0] not in book.notes:
                book.warnings.add("存在未指向 EPUB footnote 的 noteref，可能只能跳转")
        return data


def run_python(source, target):
    with ZipFile(source) as archive:
        book = Epub(archive)
        print("写入 KFX…", flush=True)
        payload = CheckedWriter(book).generate_full_book(
            **book.metadata, chapters=book.chapters, images=book.images,
            cover_image=book.images.get(book.cover), resolved_image_refs=True,
            footnote_keys=book.notes, landmarks=book.landmarks,
        )
    for warning in sorted(book.warnings):
        logging.warning(warning)
    target.write_bytes(payload)
