# SPDX-License-Identifier: MIT
"""Synthetic metadata and non-video file stubs, created only in a temporary directory."""
import csv
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import library


class Catalogue(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "private"
        self.root.mkdir()
        (self.root / "media").mkdir()
        (self.root / "media/甲.mp4").write_bytes(b"non-video test stub")
        (self.root / "media/b.webm").write_bytes(b"second stub")
        self.first = ["one", "习作", "<script>bad()</script>", "图解", "media/甲.mp4", "测试", "仅测试"]
        self.second = ["two", "练习", "B", "转场", "media/b.webm", "测试", "仅测试"]

    def write(self, *rows, header=library.FIELDS):
        with (self.root / "catalog.csv").open("w", encoding="utf-8-sig", newline="") as f:
            csv.writer(f).writerows([header, *rows])

    def command(self, *args):
        return subprocess.run([sys.executable, "-B", library.__file__, *args, "--root", self.root],
                              capture_output=True, check=False).returncode

    def test_query_and_html(self):
        self.write(self.first, self.second)
        rows = library.load(self.root)
        self.assertEqual(library.select(rows, "习作", "图解", "ONE"), rows[:1])
        self.assertEqual(library.select(rows, category="转场"), rows[1:])
        self.assertEqual(self.command("build", "--query", "one"), 0)
        page = (self.root / "preview.html").read_text(encoding="utf-8")
        self.assertIn("media/%E7%94%B2.mp4", page)
        self.assertIn("&lt;script&gt;", page)
        self.assertNotIn("<script>bad()", page)
        self.assertNotIn("b.webm", page)
        self.assertNotIn(str(self.root), page)
        self.assertNotEqual(self.command("build"), 0)
        self.assertEqual((self.root / "preview.html").read_text(encoding="utf-8"), page)

    def test_public_index(self):
        rows = library.read_index()
        main = library.select(rows, scope="十作")
        extra = library.select(rows, scope="番外")
        self.assertEqual((len(rows), len(main), len(extra)), (425, 396, 29))
        self.assertEqual(len({r["url"] for r in rows}), 11)
        self.assertEqual(len({r["id"] for r in rows}), 425)
        self.assertEqual(len(library.select(main, category="纯全屏图解")), 124)
        self.assertEqual(len(library.select(main, category="模拟与混合")), 107)
        self.assertEqual(len(library.select(extra, category="纯全屏图解")), 4)
        self.assertEqual(len(library.select(extra, category="模拟与混合")), 15)
        self.assertTrue(all("path" not in row for row in rows))

    def test_empty(self):
        self.write()
        self.assertEqual(library.load(self.root), [])
        self.assertNotEqual(self.command("build"), 0)
        self.assertFalse((self.root / "preview.html").exists())

    def test_invalid_records(self):
        for rows in ((self.first, self.first), (self.first, ["ONE"] + self.second[1:]),
                     (self.first, ["other"] + self.first[1:]), (self.first[:-1],),
                     (self.first + ["extra"],), (self.first[:-1] + [""],)):
            self.write(*rows)
            with self.assertRaises(ValueError):
                library.load(self.root)
        self.write(header=library.FIELDS + ["id"])
        with self.assertRaises(ValueError):
            library.load(self.root)

    def test_paths(self):
        (self.root.parent / "out.mp4").write_bytes(b"outside")
        (self.root / "media/empty.mp4").touch()
        (self.root / "media/x.html").write_bytes(b"text")
        for path in ("../out.mp4", "media/../../out.mp4", "/a.mp4", "C:/a.mp4",
                     r"C:\a.mp4", r"\\server\share\a.mp4", "C:a.mp4", "media//a.mp4",
                     "file:///a.mp4", "https://invalid/a.mp4", "%2e%2e/out.mp4",
                     "media/甲.mp4:alt.mp4", "NUL.mp4", "media/empty.mp4", "media/x.html",
                     "media/missing.mp4", "media/甲.mp4?x", "./media/甲.mp4"):
            with self.subTest(path=path), self.assertRaises((ValueError, OSError)):
                library.local(self.root.resolve(), path, {".mp4"})
        with self.assertRaises(ValueError):
            library.load(self.root, "../outside.csv")

    def test_link(self):
        outside = self.root.parent / "outside.mp4"
        outside.write_bytes(b"outside")
        try:
            (self.root / "alias.mp4").symlink_to(outside)
        except OSError:
            self.skipTest("当前系统未允许创建软链接")
        with self.assertRaises(ValueError):
            library.local(self.root.resolve(), "alias.mp4", {".mp4"})

    def test_read_only(self):
        self.write(["研究", "习作", "'001", "A", "测试", "图解", "media/甲.mp4"],
                   header=library.RESEARCH)
        rows = library.load(self.root, research=True)
        self.assertEqual(library.select(rows, scope="研究")[0]["id"], "001-A")
        self.assertNotEqual(self.command("build", "--research"), 0)
        self.assertFalse((self.root / "preview.html").exists())


if __name__ == "__main__":
    unittest.main()
