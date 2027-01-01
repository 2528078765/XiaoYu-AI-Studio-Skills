"""Synthetic end-to-end test only. Writes a new folder under the project's private tool."""
from array import array
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from takes import PRIVATE, read, save, sha, require

TEST = PRIVATE / "验收"


def call(*args, fail=None):
    cmd = [sys.executable, "-B", "-X", "utf8", Path(__file__).with_name("takes.py"), *args]
    p = subprocess.run(cmd, capture_output=True, encoding="utf-8")
    if fail:
        require(p.returncode and fail in p.stderr, p.stdout + p.stderr)
        return
    require(not p.returncode, p.stderr)
    return json.loads(p.stdout)


def ff(*args):
    return subprocess.check_output(["ffmpeg", "-nostdin", "-v", "error", "-n", *args])


def images(media):
    data = ff("-i", media, "-vf", "crop=16:16:16:16,scale=1:1", "-pix_fmt", "rgb24",
              "-f", "rawvideo", "-")
    return ["RGB"[max(range(3), key=lambda j: data[i+j])] for i in range(0, len(data), 3)]


def frequencies(media):
    pcm = array("h", ff("-i", media, "-ac", "1", "-ar", "48000", "-f", "s16le", "-"))
    def hz(t):
        i = round(48000*t)
        return 5 * sum(a < 0 <= b for a, b in zip(pcm[i:i+9600], pcm[i+1:i+9601]))
    return [hz(t) for t in (0.1, 1.36, 1.64, 3.32)]


def main():
    TEST.mkdir(parents=True, exist_ok=True)
    root = Path(tempfile.mkdtemp(dir=TEST, prefix="双遍与手剪-"))
    print(root, flush=True)
    manifest = {}
    for key, color, freq in [("A", "red", 400), ("B", "0x2060ff", 800)]:
        src = root / (key + ".mp4")
        ff("-f", "lavfi", "-i", f"color={color}:s=640x360:r=25:d=4", "-f", "lavfi",
           "-i", f"sine=f={freq}:d=4:r=48000", "-c:v", "libx264", "-c:a", "aac", src)
        words = [{"text": t, "start": a, "end": b} for t, a, b in
                 [("这里", 0.2, 0.52), ("开始", 0.56, 1.2),
                  ("口误" if key == "A" else "继续", 2.24, 2.64), ("完成", 2.72, 3.44)]]
        save(src.with_suffix(".json"), dict(words=words))
        manifest[key] = dict(file=src.name, words=src.stem + ".json")
    save(root / "sources.json", manifest)
    save(root / "keep.json", [dict(source="A", start=0, end=1.6, reason="保留第一遍开场及气口"),
                              dict(source="B", start=2, end=4, reason="避开口误和重复开场")])
    original = {k: sha(root / entry["file"]) for k, entry in manifest.items()}
    prep = call("prepare", root / "sources.json", root / "rough")
    require(prep["alternatives"][0]["phrase"] == "这里开始", "没有重复候选")
    plan = call("plan", prep["work"], root / "keep.json")
    table = read(Path(plan["timing"]))
    require([r["frames"] for r in table["ranges"]] == [40, 50], "剪点偏移")
    require([w["text"] for w in table["words"]] == ["这里", "开始", "继续", "完成"], "选遍异常")
    require(abs(table["words"][2]["start"] - 1.84) < 1e-6, "未按剪后时间定位")
    srt = Path(plan["srt"]).read_text(encoding="utf-8-sig")
    require("00:00:01,840" in srt and "口误" not in srt and srt.count("这里开始") == 1, srt)
    call("preview", plan["work"], "--approved-plan", "stale", fail="版次不符")
    receipt = Path(plan["work"]) / "render-request.json"
    require(not receipt.exists(), "旧计划不得启动渲染")
    rough = call("preview", plan["work"], "--plan-id", plan["plan_id"])
    require(read(receipt) == {"plan_id": plan["plan_id"], "quality": "preview"}, "预览回执异常")
    call("preview", plan["work"], "--plan-id", plan["plan_id"], fail="render-request.json")
    require(all(sha(root / manifest[k]["file"]) == h for k, h in original.items()), "原片被改动")
    preview = Path(rough["output"])
    require(images(preview) == ["R"]*40 + ["B"]*50, "红蓝剪点错误")
    hz = frequencies(preview)
    require(all(abs(x-y) <= 5 for x, y in zip(hz, (400, 400, 800, 800))), str(hz))
    print("rough", preview, hz, flush=True)
    # Pass the reviewed rough timeline directly to timing verification, without a lock file.
    rough_digest = sha(preview)
    aligned = call("finish", preview, root / "rough-timing", "--srt", plan["srt"])
    require(aligned["clock"]["frames"] == plan["frames"] and sha(preview) == rough_digest
            and aligned["check"]["已检查字幕块数"] == 2, "粗剪接续对时异常")
    # Flattened file only. No reference to the source EDL or the original timeline.
    hand = root / "手剪.mp4"
    hand.write_bytes(preview.read_bytes())
    digest = sha(hand)
    words = root / "手剪.json"
    save(words, dict(words=[dict(text=w["text"], start=w["start"], end=w["end"]) for w in table["words"]]))
    layer = root / "marker.png"
    ff("-f", "lavfi", "-i", "color=black@0:s=640x360,format=rgba,drawbox=x=8:y=8:w=56:h=56:"
       "color=lime:t=fill:replace=1", "-frames:v", "1", layer)
    result = call("finish", hand, root / "finish", "--words", words, "--layer", layer, "--word", "2")
    outputs = images(result["preview"])
    require(outputs == ["R"]*40 + ["B"]*6 + ["G"]*10 + ["B"]*34, str(outputs))
    require(result["audio_copy_verified"] and sha(hand) == digest, "手剪或原声有变")
    motion = root / "motion.mov"
    ff("-f", "lavfi", "-i", "color=black@0:s=640x360:r=25,format=rgba,"
       "drawbox=x=8:y=8:w=56:h=56:color=lime:t=fill:replace=1:enable='lt(n,5)',"
       "drawbox=x=8:y=8:w=56:h=56:color=red:t=fill:replace=1:enable='gte(n,5)'",
       "-frames:v", "12", "-c:v", "qtrle", "-pix_fmt", "argb", motion)
    animated = call("finish", hand, root / "animated", "--words", words, "--layer", motion, "--word", "2")
    require(images(animated["preview"]) == ["R"]*40 + ["B"]*6 + ["G"]*5 + ["R"]*7 + ["B"]*32,
            "动效首帧、变化或接回错位")
    call("plan", root / "finish", root / "keep.json", fail="不能重剪")
    no_words = call("finish", hand, root / "plain", "--srt", plan["srt"])
    require(no_words["timing"] is None and no_words["check"]["已检查字幕块数"] == 2, "无词时码必须降级")
    multi = root / "多音轨.mp4"
    ff("-i", hand, "-map", "0:v", "-map", "0:a", "-map", "0:a", "-c", "copy", multi)
    call("finish", multi, root / "multi", fail="2 音轨")
    evidence = dict(animated=animated, rough=rough, plan=plan, finish=result, hz=hz, verified_color_frames="R40 B6 G10 B34",
                    no_words_srt=no_words, rough_timing=aligned, originals_unchanged=True,
                    blocked=["two audio tracks", "stale plan", "duplicate preview", "recut handoff"])
    save(root / "result.json", evidence)
    print("PASS", root / "result.json")


if __name__ == "__main__":
    main()
