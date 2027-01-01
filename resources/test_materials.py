"""Isolated synthetic data. No library, private mapping, or production timeline."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from materials import lookup, update


def write(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class LocalSelection(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.cfg = self.root / "map.json"
        self.folder = self.root / "选片.local"
        self.folder.mkdir()
        self.scope = self.folder / "范围.json"
        self.index = self.folder / "索引.json"
        self.delta = self.root / "review.json"
        self.source = self.root / "shape.jsx"
        self.source.write_bytes(b"throw 'do not run'")
        self.preview = self.root / "sample.png"
        self.preview.write_bytes(b"sample")
        self.anchors = {"footage": str(self.root)}
        write(self.cfg, {"roots": self.anchors})
        self.row = dict(id="shape", mediaId="sample", title="多边形分组", group="几何",
                        type="图解", role="源工程", library="测试", use=["拆开分组"],
                        path=str(self.source), mediaPath=str(self.preview), sha256=digest(self.source),
                        kind="image", status="改后可用", reuseMode="仅借讲解方法，原画不直用",
                        methodOnly=True, methodKeep="按边数分组", redesign="换本题图形",
                        artworkDirect=False, defaultPick=False, seriesDefault=False,
                        ownerScope="无逐件确认", rights="仅供测试", limit="不可直接用",
                        action="重制", reason="可看清分组", cue="", visual={"status":"直接可用"})
        self.pairs = {}
        self.add(self.row)

    def add(self, row):
        pair = {k: row[k] for k in ("path", "mediaPath", "mediaId", "sha256")}
        pair.update(gates=[], mediaSha256=digest(Path(row["mediaPath"])))
        self.pairs[row["id"]] = pair
        self.save_scope()
        write(self.delta, [row])
        return update(self.cfg, self.delta)

    def save_scope(self):
        write(self.scope, dict(anchors=self.anchors, items=self.pairs))

    def test_method_only_and_no_implicit_write(self):
        before = digest(self.index)
        r = lookup(self.cfg, "按边数分组")
        self.assertEqual(r["items"][0]["mode"], "method")
        self.assertNotIn("path", r["items"][0])
        self.assertNotIn("visual", self.index.read_text(encoding="utf-8"))
        self.assertEqual(lookup(self.cfg, "分组", "direct")["items"], [])
        self.assertEqual(lookup(self.cfg, "无关事物")["state"], "no_match")
        self.assertEqual(digest(self.index), before)

    def test_missing_config_and_scope(self):
        write(self.cfg, {})
        self.assertEqual(lookup(self.cfg, "分组")["state"], "unavailable")
        write(self.cfg, {"roots": self.anchors})
        self.pairs["shape"]["gates"] = ["motion"]
        self.save_scope()
        self.assertEqual(lookup(self.cfg, "分组")["state"], "unverified")
        self.pairs.clear()
        self.save_scope()
        self.assertEqual(lookup(self.cfg, "分组")["state"], "unverified")
        self.index.unlink()
        self.assertEqual(lookup(self.cfg, "分组")["state"], "unavailable")

    def test_action_over_shared_noun(self):
        # Only the approved purpose and retained action can supply an analogy.
        self.add(dict(self.row, title="剪报出现", use=["剪报生成"], methodKeep="由暗到亮",
                      redesign="撤掉检索框"))
        self.add(dict(self.row, id="target", title="显微镜", use=["检索定位"],
                      methodKeep="其余对象退后"))
        out = lookup(self.cfg, "从一叠剪报里挑出其中一张")
        self.assertEqual([i["id"] for i in out["items"]], ["target"])
        self.assertIn("动作类比", out["items"][0]["matchScope"])
        self.assertTrue(out["items"][0]["methodOnly"])
        self.assertFalse(lookup(self.cfg, "未知地貌")["items"])

    def test_parallel_and_causal_are_distinct(self):
        self.add(dict(self.row, use=["并行分工"], methodKeep="两路同时开始"))
        self.add(dict(self.row, id="relay", use=["连锁反应"], methodKeep="前一项带动下一项"))
        for query, expected in [("各组分头施工", "shape"), ("起风引发一串变化", "relay")]:
            self.assertEqual([i["id"] for i in lookup(self.cfg, query)["items"]], [expected])

    def test_source_preview_and_redirect(self):
        for file in [self.source, self.preview]:
            old = file.read_bytes()
            file.write_bytes(b"X" * len(old))
            self.assertEqual(lookup(self.cfg, "分组", read=1)["state"], "unverified")
            file.write_bytes(old)
        alt = self.root / "other.png"
        alt.write_bytes(self.preview.read_bytes())
        self.pairs["shape"]["mediaPath"] = str(alt)
        self.save_scope()
        self.assertEqual(lookup(self.cfg, "分组")["state"], "unverified")

    def test_delta_and_rejection(self):
        self.assertEqual(update(self.cfg, self.delta)["changed"], 0)
        before = digest(self.index)
        for patch in [dict(methodKeep=""), dict(id="unlisted"), dict(defaultPick=True),
                      dict(path="elsewhere"), dict(reuseMode="本系列原画可直用")]:
            write(self.delta, [dict(self.row, **patch)])
            with self.assertRaises((ValueError, KeyError)):
                update(self.cfg, self.delta)
            self.assertEqual(digest(self.index), before)
        for mode, status, label in [("pending", "待核", "待核后再定"), ("discard", "建议舍弃", "不进当前精选")]:
            self.add(dict(self.row, methodOnly=False, methodKeep="", redesign="", status=status, reuseMode=label))
            self.assertFalse(lookup(self.cfg, "分组")["items"])
            self.assertEqual(lookup(self.cfg, "分组", mode)["state"], "review_only")

    @unittest.skipUnless(shutil.which("ffmpeg"), "needs local FFmpeg")
    def test_mock_adoption_same_version_only(self):
        # Separate mock handoff, versioned output and removal. Pixel checks only, no listening claim.
        def ff(*args):
            return subprocess.check_output(["ffmpeg", "-v", "error", "-nostdin", *map(str, args)])

        def frame(path, at):
            return ff("-ss", at, "-i", path, "-frames:v", 1, "-pix_fmt", "rgb24",
                      "-f", "rawvideo", "pipe:1")

        clip = self.root / "spot.mkv"
        ff("-f", "lavfi", "-i", "color=red:s=32x32:r=10:d=1", "-c:v", "ffv1", clip)
        direct = dict(self.row, id="spot", mediaId="spot", kind="video", title="红色落点",
                      path=str(clip), mediaPath=str(clip), sha256=digest(clip),
                      status="直接可用", reuseMode="本系列原画可直用", role="独立素材",
                      artworkDirect=True, methodOnly=False, methodKeep="", redesign="",
                      use=["强调落点"], action="停住", limit="测试", reason="标示位置", defaultPick=True)
        self.assertEqual(self.add(direct)["indexed"], 2)
        hit = lookup(self.cfg, "强调落点", read=1)["items"][0]
        self.assertEqual(hit["mode"], "direct")
        handoff = [f'搜到 {hit["id"]}']
        red = frame(hit["mediaPath"], 0)
        self.assertGreater(red[0], 240)
        handoff.append("模拟选用，红色标出落点")
        self.assertNotIn("进片", str(handoff))
        v1, v2 = self.root / "v1.mkv", self.root / "v2.mkv"
        base = ["-f", "lavfi", "-i", "color=black:s=32x32:r=10:d=3"]
        ff(*base, "-i", hit["path"], "-filter_complex",
           "[1:v]setpts=PTS+1/TB[mark];[0:v][mark]overlay=eof_action=pass", "-c:v", "ffv1", v1)
        ff(*base, "-c:v", "ffv1", v2)
        self.assertEqual([frame(v1, t) == red for t in (.5, 1.5, 2.5)], [False, True, False])
        handoff.append("模拟进片 v1 1.5 秒抽帧相同")
        self.assertNotEqual(frame(v2, 1.5), red)
        handoff.append("v2 撤回，保留原镜")
        self.assertNotIn("进片 v2", str(handoff))
        self.assertEqual(digest(clip), hit["sha256"])


if __name__ == "__main__":
    unittest.main()
