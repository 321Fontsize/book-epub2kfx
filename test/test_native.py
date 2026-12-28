"""Small, synthetic EPUBs exercise the actual Python writer."""

import io
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from lxml import etree
from PIL import Image

from convert import main
from converter import convert_to_kfx
from native import CheckedWriter
from styles import resolve_styles


class NativeTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.out = self.root / "output"
        self.path = self.root / "一 本书.epub"

    def sample(self, body="<p>第一段</p>", *, ncx=False):
        if ncx:
            item = '<item id="n" href="toc.ncx" media-type="application/x-dtbncx+xml"/>'
            toc = '<ncx><navMap><navPoint><navLabel><text>开始</text></navLabel>' \
                  '<content src="a.xhtml#start"/></navPoint></navMap></ncx>'
        else:
            item = '<item id="n" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>'
            toc = '''<html xmlns:epub="http://www.idpf.org/2007/ops">
                <body><nav epub:type="toc"><ol><li><a href="a.xhtml#start">甲</a>
                <ol><li><a href="b.xhtml">乙</a></li></ol></li></ol></nav></body></html>'''
        with ZipFile(self.path, "w") as z:
            z.writestr("mimetype", "application/epub+zip")
            z.writestr("META-INF/container.xml", '<container><rootfiles><rootfile '
                       'full-path="OPS/content.opf"/></rootfiles></container>')
            z.writestr("OPS/content.opf", f'''<package xmlns="http://www.idpf.org/2007/opf">
              <metadata><title>小样</title><language>zh</language></metadata>
              <manifest>{item}<item id="a" href="a.xhtml" media-type="application/xhtml+xml"/>
              <item id="b" href="b.xhtml" media-type="application/xhtml+xml"/></manifest>
              <spine toc="n"><itemref idref="a"/><itemref idref="b"/></spine></package>''')
            z.writestr("OPS/toc.ncx" if ncx else "OPS/nav.xhtml", toc)
            for name, content in (("a", body), ("b", '<aside epub:type="footnote" id="note">'
                                    '<p><a href="a.xhtml#start">1</a>说明</p></aside>')):
                z.writestr(f"OPS/{name}.xhtml", f'''<html xmlns="http://www.w3.org/1999/xhtml"
                    xmlns:epub="http://www.idpf.org/2007/ops"><head><title>标题</title></head>
                    <body id="start">{content}</body></html>''')
        return self.path

    @patch("subprocess.Popen", side_effect=AssertionError("Python backend launched an application"))
    def test_default_and_explicit_false(self, popen):
        for index, flags in enumerate(([], ["--use-calibre", "false"])):
            with self.subTest(flags=flags), redirect_stdout(io.StringIO()):
                book = self.sample(ncx=index == 1)
                before = book.read_bytes()
                folder = self.out / str(index)
                self.assertEqual(main([str(book), "-o", str(folder), *flags]), 0)
                data = (folder / "一 本书.kfx").read_bytes()
                self.assertEqual(data[:4], b"CONT")
                self.assertGreater(len(data), 512)
                self.assertEqual(before, book.read_bytes())
        popen.assert_not_called()

    def test_shared_note_only_marks_explicit_reference(self):
        self.sample('<p>甲<a epub:type="noteref" href="b.xhtml#note">1</a>乙'
                    '<a href="b.xhtml#note">普通索引</a></p>')
        writers = []

        def record(book):
            writers.append(CheckedWriter(book))
            return writers[-1]

        with patch("native.CheckedWriter", side_effect=record):
            convert_to_kfx(self.path, self.out)
        writer, = writers
        story = "".join(str(f.value) for f in writer.fragments if str(f.ftype) == "$259")
        self.assertEqual(story.count("$617"), 1)
        self.assertEqual(len(writer._popup_positions), 1)
        self.assertEqual([e["level"] for e in writer.book.toc], [0, 1])

    def test_bad_resources_are_not_silently_omitted(self):
        for markup, message in [('<p><a href="#missing">1</a></p>', "目标丢失"),
                                ('<p><img src="missing.jpg"/></p>', "缺少图片"),
                                ('<svg><path d="M0 0"/></svg>', "无法可靠保留")]:
            with self.subTest(markup=markup), self.assertRaisesRegex(ValueError, message):
                convert_to_kfx(self.sample(markup), self.out)
            self.assertFalse(list(self.out.iterdir()))

    def test_text_loss_stops_publication(self):
        with patch("epub_reader.extract_blocks_from_html",
                   side_effect=lambda *args, **kw: [{"text": "错误文字", "spans": []}]):
            with self.assertRaisesRegex(ValueError, "正文校验失败"):
                convert_to_kfx(self.sample(), self.out)
        self.assertFalse(list(self.out.iterdir()))

    def test_inline_png(self):
        self.sample('<p>图前<img src="pic.png"/>图后</p>')
        png = io.BytesIO()
        Image.new("RGB", (32, 32), "white").save(png, "PNG")
        with ZipFile(self.path, "a") as z:
            z.writestr("OPS/pic.png", png.getvalue())
        self.assertIn(png.getvalue(), convert_to_kfx(self.path, self.out).read_bytes())

    def test_style_inheritance_and_priority(self):
        doc = etree.fromstring('<html><body><p><span style="font-size: 0.7em">1</span></p></body></html>')
        get = resolve_styles(doc, ["p {font-size: 20px} span {font-size: 1em !important}"], set())
        self.assertEqual(get(doc.find(".//span"))["font-size"], 20)

    def test_invalid_mode(self):
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as raised:
            main(["--use-calibre", "yes", str(self.path)])
        self.assertEqual(raised.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
