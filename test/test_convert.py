"""不依赖 Calibre 或本地样书的命令行测试。"""

import io
import subprocess
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from convert import main


class ConversionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.out = self.root / "输出 目录"

    def sample(self, name="中文 书名.epub", metadata="", media_type="application/xhtml+xml"):
        path = self.root / name
        with ZipFile(path, "w") as z:
            z.writestr("mimetype", "application/epub+zip")
            z.writestr("META-INF/container.xml",
                       '<container><rootfiles><rootfile full-path="OPS/book.opf"/></rootfiles></container>')
            z.writestr("OPS/book.opf", f"""<package xmlns="http://www.idpf.org/2007/opf">
                <metadata>{metadata}</metadata>
                <manifest><item id="c" media-type="{media_type}" href="c.xhtml"/></manifest>
                <spine><itemref idref="c"/></spine></package>""")
            z.writestr("OPS/c.xhtml", "<html><body><p>示例正文</p></body></html>")
        return path

    def cli(self, *paths):
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            return main(["--use-calibre", "true", "-o", str(self.out), *map(str, paths)])

    @patch("calibre.shutil.which", return_value="calibre-debug")
    @patch("calibre.subprocess.run")
    def test_batch_continues_after_plugin_failure(self, run, which):
        first = self.sample("失败.epub")
        second = self.sample("含 空格.EPUB")
        original = second.read_bytes()

        def fake_plugin(command):
            self.assertEqual(command[:4], ["calibre-debug", "-r", "KFX Output", "--"])
            Path(command[-1]).write_bytes(b"result")
            return subprocess.CompletedProcess(command, int(command[-2] == str(first)))

        run.side_effect = fake_plugin
        self.assertEqual(self.cli(first, second), 1)
        self.assertEqual(run.call_count, 2)
        self.assertEqual(list(self.out.iterdir()), [self.out / "含 空格.kfx"])
        self.assertEqual(second.read_bytes(), original)
        self.assertEqual(self.cli(first.with_suffix(".txt"), self.sample("第三本.epub")), 1)
        self.assertTrue((self.out / "第三本.kfx").exists())

    @patch("calibre.run_kfx_output")
    def test_preserve_existing_file(self, plugin):
        book = self.sample()
        self.out.mkdir()
        dest = self.out / "中文 书名.kfx"
        dest.write_bytes(b"keep")
        self.assertEqual(self.cli(book), 1)
        self.assertEqual(dest.read_bytes(), b"keep")
        plugin.assert_not_called()

    @patch("calibre.run_kfx_output")
    def test_reject_unsupported_inputs(self, plugin):
        damaged = self.root / "损坏.epub"
        damaged.write_bytes(b"invalid")
        fixed = self.sample(metadata='<meta property="rendition:layout">pre-paginated</meta>')
        images = self.sample("图片.epub", media_type="image/jpeg")
        for item in (damaged, fixed, images, self.sample("改名.pdf"), self.root / "不存在.epub"):
            with self.subTest(item=item):
                self.assertEqual(self.cli(item), 1)
        plugin.assert_not_called()

    @patch("calibre.shutil.which", return_value="calibre-debug")
    @patch("calibre.subprocess.run", return_value=subprocess.CompletedProcess([], 0))
    def test_empty_output_is_an_error(self, run, which):
        self.assertEqual(self.cli(self.sample()), 1)
        self.assertEqual(list(self.out.iterdir()), [])

    @patch("calibre.shutil.which", return_value=None)
    def test_missing_calibre(self, which):
        self.assertEqual(self.cli(self.sample()), 1)
        self.assertEqual(list(self.out.iterdir()), [])

    @patch("calibre.run_kfx_output")
    def test_success(self, plugin):
        plugin.side_effect = lambda source, target: target.write_bytes(b"result")
        self.assertEqual(self.cli(self.sample()), 0)
        self.assertEqual((self.out / "中文 书名.kfx").read_bytes(), b"result")

    @patch("calibre.run_kfx_output")
    def test_file_created_during_conversion_is_preserved(self, plugin):
        book = self.sample()
        other = self.out / "中文 书名.kfx"

        def write_both(source, staged):
            staged.write_bytes(b"new")
            other.write_bytes(b"other process")

        plugin.side_effect = write_both
        self.assertEqual(self.cli(book), 1)
        self.assertEqual(other.read_bytes(), b"other process")
        self.assertEqual(list(self.out.iterdir()), [other])
