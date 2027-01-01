"""Only synthetic, local fixtures. Never load the host's project mapping."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import personal


def month_row(month):
    return f"| {month} | [按主题、来源与日期查原话]({month}/nav.md) | <!-- month {month} -->\n"


def record_row(day, record, topic="周末爬山改坐公交"):
    return f"| {topic} | {day} | 甲 | 转变 | [{record}](../{day[:7]}/{day}.md#{record}) | — |\n"


TABLE = "| 年月与编号 | 本人短引 | 整理者解释 |\n| --- | :--- | ---: |\n"


def quote(text, code="S-ABCDEF", comment="整理者解释"):
    return f"| 2025-04<br>{code} | 「〔略〕{text}〔略〕」 | {comment} |\n"


def save(path, text):
    path.write_text(text, encoding="utf-8")


class LocatorTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.index = self.root / "index.md"
        self.page = self.root / "examples.md"
        self.map = self.root / "sample.json"
        self.day = "2025-03-12"
        self.record = "xy-01234567890123456789"
        self.daily = self.root / self.day[:7] / (self.day + ".md")
        self.daily.parent.mkdir()
        self.nav = self.daily.parent / "nav.md"
        self.mapping()
        save(self.index, "# 索引\n" + month_row(self.day[:7]))
        save(self.nav, "# 月表\n" + record_row(self.day, self.record))
        save(self.daily, f'# 演示\n<a id="{self.record}"></a>\n09:30 合成正文\n')
        save(self.page, "---\ntitle: 公交\ntags: [公交]\n---\n## 公交\n" +
             TABLE + quote("我选择坐公交") + "参见公交\n")

    def mapping(self, **overrides):
        fields = dict(statements=str(self.index), navigation=self.nav.name, situations=str(self.page))
        save(self.map, json.dumps({"personal": {**fields, **overrides}}))

    def ask(self, *terms, **opts):
        return personal.query(str(self.map), owner_direct=True, task="topic", terms=terms, **opts)

    def verify(self):
        return self.ask(day=self.day, record=self.record)

    def test_cli_and_exact_position(self):
        for flags, result in [
            (["--term", "公交"], self.ask("公交")),
            (["--day", self.day, "--record", self.record], self.verify()),
        ]:
            text = subprocess.check_output([sys.executable, "-B", "-X", "utf8", personal.__file__,
                "--map", "../sample.json", "--owner-direct", "--task", "topic", *flags],
                cwd=self.daily.parent, encoding="utf-8")
            self.assertEqual(json.loads(text), result)
            for hidden in ["公交", "甲", self.record, str(self.root), "S-ABCDEF", self.day]:
                self.assertNotIn(hidden, text)
        result = self.ask("公交")
        self.assertEqual(result["navigation"]["months"], ["2025-03"])
        self.assertEqual(result["navigation"]["lines"], [2])
        self.assertEqual(result["situations"]["lines"], [8])
        self.assertEqual(self.verify()["day"]["lines"], [2])
        self.assertEqual(self.ask(self.day)["navigation"]["lines"], [2])

    def test_multiple_months_and_targeted_reads(self):
        months = ["2025-01", "2025-03", "2025-04", "2025-05"]
        save(self.index, "".join(map(month_row, months)))
        for m in months:
            (self.root / m).mkdir(exist_ok=True)
            save(self.root/m/"nav.md", "\n"*int(m[-1]) + record_row(m+"-12", self.record))
        with patch.object(personal, "lines", wraps=personal.lines) as calls:
            got = self.ask("公交", source="statements")["navigation"]
            self.assertEqual(got["months"], ["2025-05", "2025-04", "2025-03"])
            self.assertEqual(got["lines"], [6, 5, 4])
            self.assertTrue(got["more"])
            self.assertTrue(all(Path(c.args[0]).name in {"index.md","nav.md","sample.json"}
                                for c in calls.call_args_list))
            calls.reset_mock()
            self.assertEqual(self.ask("公交", month="2025-01")["navigation"]["lines"], [2])
            self.assertEqual([Path(c.args[0]) for c in calls.call_args_list],
                             [self.map, self.index, self.root/"2025-01/nav.md"])
            calls.reset_mock()
            self.assertEqual(self.verify()["day"]["lines"], [2])
            self.assertEqual([Path(c.args[0]) for c in calls.call_args_list],
                             [self.map, self.index, self.nav, self.daily])

    def test_month_and_link_boundaries(self):
        good = month_row("2025-03")
        for text in [good.replace("2025-03/nav", "../2025-03/nav"),
                     good.replace("2025-03/nav", "2025-04/nav"),
                     good.replace("nav.md", "other.md"), good.replace("03 -->", "04 -->"),
                     month_row("2025-13"), month_row("0000-03"), "~~~\n"+good+"~~~\n"]:
            save(self.index, text)
            with patch.object(personal, "lines", wraps=personal.lines) as calls:
                self.assertEqual(self.verify()["day"]["status"], "unverified")
                self.assertEqual([Path(c.args[0]) for c in calls.call_args_list], [self.map, self.index])
        save(self.index, good)
        self.mapping(navigation="../other.md")
        self.assertNotIn("day", self.verify())
        self.mapping(situations=str(self.root/"fake"/".."/self.page.name))
        self.assertEqual(self.ask("公交")["situations"]["status"], "unavailable")

    def test_same_row_exact_anchor_and_no_cross_record_match(self):
        row = record_row(self.day, self.record)
        for bad in [row.replace(self.day, "2025-03-11", 1),
                    row.replace("#xy-", "#zz-"), row.replace("[xy-", "[zz-"),
                    row.replace(".md#", ".md#other-"), row.replace("../", "../../"),
                    row.replace(".md#", ".md%23"), row.replace("../2025-03", "../2025-09"),
                    row.replace(".md#", "7.md#"), row.replace("](", "]\n("),
                    row.replace(self.record, self.record+"1"),
                    row.replace(self.record, "other") + record_row("2025-03-13", self.record)]:
            save(self.nav, bad)
            with patch.object(personal, "lines", wraps=personal.lines) as calls:
                self.assertEqual(self.verify()["day"]["status"], "unverified", bad)
                self.assertNotIn(self.daily, [Path(c.args[0]) for c in calls.call_args_list])
        for day, code in [("../2025-03-12", self.record), (self.day, "../bad"), ("2025-02-30", "a")]:
            self.assertEqual(self.ask(day=day, record=code)["status"], "invalid")

    def test_updates_and_duplicate_anchor(self):
        save(self.daily, f"参见 [{self.record}](elsewhere.md)\n^{self.record}x\n")
        self.assertEqual(self.verify()["day"]["status"], "no_match")
        save(self.daily, f"合成原段 ^{self.record}\n")
        self.assertEqual(self.verify()["day"]["lines"], [1])
        save(self.daily, f"^{self.record}\n^{self.record}\n")
        self.assertEqual(self.verify()["day"]["status"], "unverified")
        save(self.nav, record_row(self.day, self.record, "合成更正"))
        self.assertEqual(self.ask("公交")["navigation"]["status"], "no_match")
        self.assertEqual(self.ask("更正")["navigation"]["lines"], [1])

    def test_quoted_body_only(self):
        for term in ["整理者解释", "S-ABCDEF", "2025-04", "〔略〕"]:
            self.assertEqual(self.ask(term)["situations"]["status"], "no_match")
        self.assertEqual(self.ask("整理者解释")["situations"], {"status": "no_match", "context_only": True})
        self.assertEqual(self.ask("未收录词")["situations"], {"status": "no_match"})
        save(self.page, "---\n"+quote("公交") + "---\n# 公交\n" +
             TABLE + quote("改骑单车", comment="引文解读公交") + "[公交](priv.md)\n" +
             quote("公交").replace("2025-04","2025-14") + quote("公交", "无编号") +
             "| 2025-04<br>X-AB1234 | 公交 | 「公交」 |\n" +
             "~~~\n"+quote("公交")+"~~~\n")
        with patch.object(personal, "lines", wraps=personal.lines) as calls:
            self.assertEqual(self.ask("公交", source="situations")["situations"], {"status":"no_match","context_only":True})
            self.assertEqual([Path(c.args[0]) for c in calls.call_args_list], [self.map, self.page])

    def test_table_columns_and_folding(self):
        save(self.page, "<details>\n<summary>公交</summary>\n\n"
             "> | 话题 | 年月与编号 | 整理者解释 | 本人短引 | 情境 |\n"
             "> | --- | --- | --- | --- | --- |\n"
             "> | 交通 | 2025-03<br />B-AB1234 | 「不命中」 | 「公交优先」 | 下雨 |\n"
             "> | 公交 | 2025-03<BR/>XZ-765432 | 公交 | 「坐地铁」 | 公交 |\n"
             "</details>\n\n" + TABLE + quote("我改乘公交", "P-12AB34"))
        self.assertEqual(self.ask("公交")["situations"]["lines"], [6, 12])
        self.assertEqual(self.ask("不命中")["situations"]["status"], "no_match")

    def test_dedup_and_bounded(self):
        save(self.page, TABLE + quote("公交优先")*4 + quote("改坐公交", "K-123ABC"))
        self.assertEqual(self.ask("公交")["situations"]["lines"], [3, 7])
        save(self.page, TABLE + "".join(quote(f"公交{i}", f"Y-ABC00{i}") for i in range(6)))
        self.assertEqual(self.ask("公交")["situations"], {"status":"candidate","lines":[3,4,5],"more":True})

    def test_invalid_row_does_not_replace_header(self):
        header = ("| 话题 | 年月与编号 | 整理者解释 | 本人短引 | 情境 |\n"
                  "| --- | --- | --- | --- | --- |\n")
        valid = "| 经历 | 2025-12<br>AB-12CD34 | 「解读词」 | 「正文词」 | 现场 |\n"
        for bad in ["| 待辨 | 无标注 | 解释 | 「待辨内容」 | |\n",
                    valid.replace("AB-12CD34", "无效编号"), valid.replace("经历", "未署名"),
                    "| 未知 | 本人短引 | 解读 | 他人原话 | |\n"]:
            save(self.page, header + bad + valid)
            self.assertEqual(self.ask("正文词")["situations"]["lines"], [4])
            self.assertEqual(self.ask("解读词")["situations"]["status"], "no_match")
            self.assertEqual(self.ask("待辨内容")["situations"]["status"], "no_match")

    def test_explicit_speaker_and_adjacent_tables(self):
        save(self.page, "| 署名 | 年月 | 原话 |\n|---|---|---|\n"
             "| | 2025-04<br>A-123 | 「越界词」 |\n"
             "| 他人 | 2025-04<br>B-123 | 「越界词」 |\n"
             "| 本人 | 2025-04<br>C-123 | 「正确词」 |\n"
             "| 年月 | 解释 | 本人短引 |\n|---|---|---|\n"
             "| 2025-05<br>D-123 | 「越界词」 | 「正确词」 |\n")
        self.assertEqual(self.ask("正确词")["situations"]["lines"], [5, 8])
        self.assertEqual(self.ask("越界词")["situations"]["status"], "no_match")

    def test_no_column_guess_or_header_leak(self):
        body = quote("不得采信")
        for prefix in ["", TABLE.splitlines(True)[0], "| 年月 | 解释 | 观点 |\n|---|---|---|\n",
                       TABLE + "正文\n", TABLE + "\n", TABLE + "> ",
                       TABLE + "</details>\n<details>\n", TABLE + "<!-- 注释 -->\n",
                       TABLE + "~~~\n~~~\n", TABLE + "````\n```\n",
                       TABLE.replace("| --- | :--- | ---: |", "| --- | --- |"),
                       quote("本人短引") + "|---|---|---|\n",
                       TABLE.replace("本人短引", "他人原话"), TABLE.replace("本人短引", "未署名原话")]:
            with self.subTest(prefix=prefix):
                save(self.page, prefix + body)
                self.assertEqual(self.ask("不得采信")["situations"]["status"], "no_match")
        block = "".join("> " + line for line in TABLE.splitlines(True))
        save(self.page, block + "> " + quote("折叠可用") + body)
        self.assertEqual(self.ask("折叠可用")["situations"]["lines"], [3])
        self.assertEqual(self.ask("不得采信")["situations"]["status"], "no_match")

    def test_skill_boundaries_are_source_only(self):
        project = self.root / "creator"
        (project / ".agents").mkdir(parents=True)
        save(project/"SKILL.md", "synthetic marker")
        self.map = project/".agents"/"mapping.json"
        self.mapping()
        self.assertEqual(self.ask("公交")["situations"]["status"], "candidate")
        nested = project / "examples" / "deep"
        nested.mkdir(parents=True)
        for folder in [project, nested]:
            forbidden = folder / "data.md"
            save(forbidden, TABLE + quote("公交"))
            self.mapping(situations=str(forbidden))
            with patch.object(Path, "open", autospec=True, side_effect=Path.open) as opened:
                data = self.ask("公交")
            self.assertEqual(data["situations"]["status"], "unavailable")
            self.assertEqual(data["navigation"]["status"], "candidate")
            self.assertEqual({call.args[0] for call in opened.call_args_list},
                             {self.map, self.index, self.nav})
        self.mapping(statements=str(nested/"data.md"))
        data = self.ask("公交")
        self.assertEqual(data["statements"]["status"], "unavailable")
        self.assertEqual(data["situations"]["status"], "candidate")
        self.mapping()
        save(self.nav.parent/"SKILL.md", "synthetic marker")
        self.assertEqual(self.ask("公交")["navigation"]["status"], "unavailable")
        self.assertEqual(self.verify()["day"]["status"], "unverified")
        self.assertEqual(self.ask("公交")["situations"]["status"], "candidate")

    def test_alias_and_later_month(self):
        save(self.nav, record_row(self.day, self.record).replace("—", "别称测试"))
        self.assertEqual(self.ask("别称测试")["navigation"]["lines"], [1])
        m = self.root / "2025-05"
        m.mkdir()
        save(m/"nav.md", record_row("2025-05-01", "next", "新增题词"))
        self.assertEqual(self.ask("新增题词")["navigation"]["status"], "no_match")
        save(self.index, month_row("2025-03") + month_row("2025-05"))
        self.assertEqual(self.ask("新增题词")["navigation"]["months"], ["2025-05"])
        self.assertEqual(self.ask("新增题词", month="2025-03")["navigation"]["status"], "no_match")
        self.assertEqual(self.ask("新增题词", month="../2025-05")["status"], "invalid")

    def test_non_evidence_cells(self):
        save(self.page, "<!--\n" + quote("公交") + "-->\n" +
             "| 年月 | 他人原话 | 整理者解释 |\n| --- | --- | --- |\n" + quote("公交") + "\n" +
             "| 年月 | 本人短引 | 解读 |\n| --- | --- | --- |\n" + quote("地铁", comment="「公交」"))
        self.assertEqual(self.ask("公交")["situations"]["status"], "no_match")
        self.assertEqual(self.ask("地铁")["situations"]["status"], "candidate")

    def test_independent_and_missing(self):
        save(self.index, month_row("2025-04") + month_row("2025-03"))
        self.assertTrue(self.ask("公交")["navigation"]["partial"])
        self.page.unlink()
        self.assertEqual(self.ask("公交")["navigation"]["lines"], [2])
        self.assertEqual(self.ask("公交")["situations"]["status"], "unavailable")
        self.index.unlink()
        self.assertEqual({r["status"] for r in self.ask("公交").values()}, {"unavailable"})
        save(self.page, TABLE + quote("我改坐公交"))
        self.assertEqual(self.ask("公交")["situations"]["lines"], [3])
        save(self.map, "{}")
        self.assertEqual({r["status"] for r in self.ask("公交").values()}, {"unavailable"})

    def test_denied_before_access(self):
        with patch.object(personal, "lines", side_effect=AssertionError("unexpected read")):
            for opts in [{}, {"task":"topic"}, {"owner_direct":True, "task":"edit", "restricted":True},
                         *[{"owner_direct":True, "task":x} for x in ("group","delegate","prompt","chat","publish")]]:
                self.assertEqual(personal.query(str(self.map), terms=["灯色"], **opts)["status"], "blocked")
            self.assertEqual(self.ask()["status"], "invalid")

    def test_links_on_disk(self):
        linked = self.root / "alias.md"
        os.link(self.page, linked)
        self.mapping(situations=str(linked))
        self.assertEqual(self.ask("公交")["situations"]["status"], "unavailable")
        target = self.root / "other"
        self.daily.parent.rename(target)
        if os.name == "nt":
            subprocess.run(["powershell.exe","-NoProfile","-NonInteractive","-Command",
                "New-Item -ItemType Junction -Path 2025-03 -Target (Get-Item -LiteralPath other).FullName -ErrorAction Stop | Out-Null"],
                cwd=self.root, check=True, creationflags=subprocess.CREATE_NO_WINDOW)
        else:
            self.daily.parent.symlink_to(target, target_is_directory=True)
        self.assertEqual(self.verify()["navigation"]["status"], "unavailable")
        self.assertEqual(self.verify()["day"]["status"], "unverified")


if __name__ == "__main__":
    unittest.main()
