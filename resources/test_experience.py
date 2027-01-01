"""Synthetic fixtures only. No project mapping, account data or network."""
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import tempfile
import unittest

from experience import lookup, load, rank


class PassageTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.cfg = self.root / "map.json"
        self.notes = self.root / "approved.md"
        self.notes.write_text("""# 练习
## 讲解
### 看清控制项
**1．滑杆改变预览。** 00:21–00:24 转动时保留参数。
若画面慢半拍就等刷新。
**2．两例之间的问题。** A03 还有疑问就接着看。
### 时间表
| A03 | 01:01–01:05 | 对照两次效果 |
## 再讲一次
第二遍有新的状态就留。只有重复没有信息就缩短。
""", encoding="utf-8")
        self.map(shots=str(self.notes))

    def map(self, **entries):
        self.cfg.write_text(json.dumps({"entries": entries}), encoding="utf-8")

    def output(self, query, source=None):
        buf = io.StringIO()
        with redirect_stdout(buf):
            lookup(self.cfg, query, source, 1)
        return buf.getvalue()

    def test_bounds_and_missing_siblings(self):
        s = self.output("拖动推杆能否即时生效")
        self.assertIn("shots L4–5", s)
        self.assertIn("慢半拍", s)
        self.assertNotIn("接着看", s)
        self.assertIn("cuts 不可用", s)

    def test_reference(self):
        s = self.output("举例如何接着回应疑问", "shots")
        self.assertIn("01:01–01:05", s)

    def test_single_word_and_empty(self):
        for query in ["预览软件多少钱", "光谱吸收峰", ""]:
            self.assertIn("未命中", self.output(query, "shots"))

    def test_new_section(self):
        with self.notes.open("a", encoding="utf-8") as out:
            out.write("## 细密纹理的层次\n两处材料纹路错开。\n")
        self.assertIn("两处材料纹路", self.output("细密纹理", "shots"))

    def test_missing_or_wrong_source(self):
        self.map(shots=str(self.root / "missing.md"), visual=str(self.cfg))
        with redirect_stdout(io.StringIO()):
            self.assertEqual(load(self.cfg, None), {})
        with self.assertRaises(ValueError):
            load(self.cfg, "voice")

    def test_no_link_traversal(self):
        self.map(shots=str(self.root / ".." / self.root.name / self.notes.name))
        with redirect_stdout(io.StringIO()):
            self.assertEqual(load(self.cfg, "shots"), {})

    def test_links_match_only_the_requested_section(self):
        ref = self.root / "visual.md"
        ref.write_text("# 视觉\n## 入口\n| 一组 · [00:21](a.md#看清控制项) 调整 |\n", encoding="utf-8")
        self.map(shots=str(self.notes), visual=str(ref))
        self.assertIn("视觉索引 visual L3", self.output("拖动推杆能否即时生效"))
        self.assertNotIn("视觉索引", self.output("拖动推杆能否即时生效", "shots"))

    def test_comparison_intent(self):
        docs = {"shots": [
            "## 展示差异", "对比两种方案的结果，局部放大，同框看清两边的变化。",
            "## 比较依据", "对比两种方案的结果，排名前要先统一样本与计量口径。",
        ]}
        def titles(q):
            return [p[3] for p in rank(docs, q)]
        self.assertEqual(titles("两组电池容量的测试口径不同，能否分出优劣")[0], "比较依据")
        self.assertEqual(titles("两组电池样本同框看不清，放大对比结果")[0], "展示差异")
        self.assertCountEqual(titles("两种方案的结果怎么对比"), ["比较依据", "展示差异"])
        self.assertEqual(titles("哪里可以买到电池"), [])

    def test_read_another_candidate(self):
        with self.notes.open("a", encoding="utf-8") as out:
            out.write("## 备用例子\n改变滑杆参数后先看预览变化。\n")
        query = "滑杆改变预览"
        matches = rank(load(self.cfg, "shots"), query)
        first = self.output(query, "shots")
        self.assertIn("按上列标题", first)
        buf = io.StringIO()
        with redirect_stdout(buf):
            lookup(self.cfg, query, "shots", 2)
        second = buf.getvalue()
        self.assertIn(matches[1][-1], second)
        self.assertNotIn(matches[0][-1], second)
        self.assertIn("关键条件未知", second)

    def test_no_mixing_same_id(self):
        with self.notes.open("a", encoding="utf-8") as out:
            out.write("## 不同片源\n| A03 | 10:00–10:04 | 另一条素材 |\n")
        self.assertNotIn("另一条素材", self.output("举例如何接着回应疑问", "shots"))


if __name__ == "__main__":
    unittest.main()
