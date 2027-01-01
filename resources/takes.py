"""Local FFmpeg Skill bridge. Only trusted media, reviewed words and project-local previews."""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from fractions import Fraction

KIT = Path(__file__).resolve().parents[1]
ROOT = KIT.parent
PRIVATE = ROOT / "项目工具" / "ffmpeg-skill"
EXE = PRIVATE / "5.7.1" / "ffmpeg-skill.exe"
DIGEST = "396f585d0cc5d07b894993a13ac837026516176b560eb6207e71cd8358d00988"
TAKES = "video-editing/takes"
CHECK = KIT / "modules/xy-finish/scripts/check_media.py"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def save(path, value):
    with path.open("x", encoding="utf-8") as f:
        json.dump(value, f, ensure_ascii=False, indent=2, allow_nan=False)


def scope(path, output=False):
    path = path.resolve()
    if path.is_relative_to(PRIVATE / "验收"):
        return PRIVATE / "验收"
    rel = path.relative_to(ROOT / "视频项目").parts
    require(len(rel) >= 2, "只处理当期文件")
    if output:
        require(len(rel) >= 4 and rel[1] == "Codex管理" and
                rel[2] in ("07-剪辑工程", "09-缓存"), "输出需在当期管理区的独立子目录")
    return ROOT / "视频项目" / rel[0]


def local(work, path):
    path = Path(path).resolve(strict=True)
    require(path.is_file() and scope(path) == scope(work, True), "输入须在同一期或同一隔离测试区")
    return path


def run(args, work=None, data=None):
    env = os.environ.copy()
    if work:
        env.update(TEMP=str(work), TMP=str(work), TMPDIR=str(work))
    p = subprocess.run(args, input=data, capture_output=True, env=env, cwd=work)
    if p.returncode:
        raise ValueError((p.stderr or p.stdout).decode("utf-8", "replace")[-1200:])
    return p.stdout


def doctor():
    require(EXE.is_file() and sha(EXE) == DIGEST, "本机 5.7.1 程序缺失或摘要不符")
    require(shutil.which("ffmpeg") and shutil.which("ffprobe"), "缺 FFmpeg 或 ffprobe")
    version = run([EXE, "--version"]).decode().strip()
    names = json.loads(run([EXE, "contract", "--names", "--json"]))
    contract = json.loads(run([EXE, "contract", TAKES, "--json"]))
    require(version == "ffmpeg-skill 5.7.1" and TAKES in names["integrations"]
            and contract["name"] == TAKES, "版本或 takes 能力不符")
    return dict(version=version, takes=contract, exe=str(EXE), ffmpeg=shutil.which("ffmpeg"))


def takes(work, action, **params):
    req = json.dumps(dict(action=action, **params)).encode()
    resp = json.loads(run([EXE, TAKES, "-", "--json"], work, req))
    require(resp["status"] == "completed", "takes 未完成")
    save(work / (action + ".json"), resp["result"])
    return resp["result"]


def inspect(work, src):
    # Compare decoded presentation timestamps to the rational clock. Averages can hide VFR.
    base = ["ffprobe", "-v", "error", "-protocol_whitelist", "file"]
    streams = json.loads(run(base + ["-show_streams", "-of", "json", src], work))["streams"]
    videos = [s for s in streams if s["codec_type"] == "video" and not s["disposition"]["attached_pic"]]
    audio = [s for s in streams if s["codec_type"] == "audio"]
    require(len(audio) == 1 and len(videos) == 1,
            f"{src.name} 有 {len(videos)} 视频、{len(audio)} 音轨，先核主音与联动轨，回原生多轨处理")
    v, a = videos[0], audio[0]
    require(not any(s.get("rotation", 0) for s in v.get("side_data_list", []))
            and v.get("sample_aspect_ratio", "1:1") in ("1:1", "N/A")
            and v.get("color_transfer") not in ("smpte2084", "arib-std-b67"), "旋转、非方形像素或 HDR 回原生核对")
    fps, tick = Fraction(v["r_frame_rate"]), Fraction(v["time_base"])
    require(fps > 0 and fps * tick <= 1, "时基无效")
    pts = run(base + ["-select_streams", "V:0", "-show_entries", "frame=best_effort_timestamp",
                      "-of", "json", src], work)
    frames = json.loads(pts)["frames"]
    require(frames and all(abs(int(f["best_effort_timestamp"]) * tick - i / fps) <= tick / 2
                           for i, f in enumerate(frames)), "非零首帧、缺帧或可变帧率，回原生时间线")
    duration = len(frames) / fps
    for s in (v, a):
        start, length = Fraction(s["start_time"]), Fraction(s["duration"])
        require(abs(start) < 1 / fps and abs(start + length - duration) < 1 / fps,
                "声画首尾偏差达到一帧，回原生校准")
    return dict(frames=len(frames), fps=f"{fps.numerator}/{fps.denominator}", canvas=[v["width"], v["height"]],
                duration=float(duration), audio_start=a["start_time"], audio_duration=a["duration"],
                audio_channels=a["channels"], audio_codec=a["codec_name"])


def check_words(path, duration):
    data = read(path)
    rows = data["words"]
    require(isinstance(rows, list) and rows, "缺已核逐词时间")
    last = 0
    for row in rows:
        require(isinstance(row["text"], str) and row["text"].strip()
                and last <= row["start"] < row["end"] <= duration + 0.000001,
                "逐词时间倒序、重叠、越界或正文为空")
        last = row["end"]


def prepare(work, manifest, hand=False):
    sources, words, clocks = {}, {}, {}
    for key, entry in manifest.items():
        require(re.fullmatch("[A-Za-z][A-Za-z0-9_-]{0,31}", key), "素材代号不合法")
        src = local(work, entry["file"])
        clocks[key] = inspect(work, src)
        sources[key] = str(src)
        if entry.get("words"):
            path = local(work, entry["words"])
            check_words(path, clocks[key]["duration"])
            words[key] = str(path)
    require(sources, "需明确列举素材")
    save(work / "clocks.json", clocks)
    result = takes(work, "prepare", sources=sources, transcripts=words,
                   suggest=not hand and len(words) == len(sources))
    save(work / "mode.json", "finish" if hand else "rough")
    return dict(work=str(work), packed=result["packed"], candidates=result["edl"],
                alternatives=result["alternatives"], warnings=result["warnings"],
                missing_words=sorted(set(sources) - set(words)))


def make_plan(base, work, ranges, hand=False):
    prep = read(base / "prepare.json")
    src_edl = local(base, prep["edl"])
    edl = read(src_edl)
    clocks = read(base / "clocks.json")
    clock = next(iter(clocks.values()))
    require(all((c["fps"], c["canvas"]) == (clock["fps"], clock["canvas"])
                for c in clocks.values()), "混合帧率或画幅需原生套底")
    for k, path in edl["sources"].items():
        require(sha(local(work, path)) == edl["fingerprints"][k], "源文件已有变化")
    require(isinstance(ranges, list) and ranges, "需明确保留段与原因")
    for r in ranges:
        require(set(r) == {"source", "start", "end", "reason"} and r["reason"].strip()
                and 0 <= r["start"] < r["end"] <= clocks[r["source"]]["duration"] + 1e-6,
                "请核保留范围、来源与理由")
    transcripts = {}
    for k, name in edl.get("transcripts", {}).items():
        path = local(work, src_edl.parent / name)
        transcripts[k] = str(path)
    # Whitelist fields: never execute arbitrary EDL options, workers or supplied renderer code.
    cut = dict(version=1, audio_track=0, sources=edl["sources"], fingerprints=edl["fingerprints"],
               transcripts=transcripts, ranges=ranges, fps=clock["fps"], canvas=clock["canvas"])
    edl_path = work / "selection.json"
    save(edl_path, cut)
    plan = takes(work, "plan", edl=str(edl_path))
    require(Fraction(plan["fps"]) == Fraction(clock["fps"]) and plan["canvas"] == clock["canvas"],
            "计划画幅或帧率不符")
    if hand:
        r, = plan["ranges"]
        require(plan["frames"] == clock["frames"] and r["start"] == 0 and r["output_start"] == 0
                and abs(r["end"] - clock["duration"]) < 1e-5, "手剪输入的全长映射发生变化，停用计划")
    export = takes(work, "export", edl=str(edl_path))
    timing = read(local(work, export["timing"]))
    fps = Fraction(timing["fps"])
    require(timing["frames"] == plan["frames"] and fps == Fraction(plan["fps"])
            and timing["ranges"] == plan["ranges"], "输出时间表与计划不符")
    for w in timing["words"]:
        for t, n in [("start", "first_frame"), ("end", "end_frame")]:
            require(w[n] == math.ceil(Fraction(str(w[t])) * fps - Fraction(1, 10**8))
                    and 0 <= w[n] <= timing["frames"], "词时码与视频帧边界不符")
    summary = dict(work=str(work), frames=plan["frames"], fps=plan["fps"], ranges=plan["ranges"],
                   timing=export["timing"], srt=export.get("srt"), words=len(timing["words"]),
                   missing_words=[r["source"] for r in plan["ranges"] if not r["word_timing_available"]])
    if not hand:
        summary["plan_id"] = plan_id(work)
    return summary


def plan_id(work):
    files = [work / f for f in ("selection.json", "plan.json", "export.json")]
    cut = read(files[0])
    export = read(files[2])
    for key, path in cut["sources"].items():
        require(sha(local(work, path)) == cut["fingerprints"][key], "源片变更，请重新核对")
    files += [local(work, p) for p in [*cut["transcripts"].values(), export["timing"], export.get("srt")] if p]
    return hashlib.sha256("".join(map(sha, files)).encode()).hexdigest()


def verify(work, media, clock, srt):
    actual = inspect(work, media)
    require(actual["frames"] == clock["frames"] and Fraction(actual["fps"]) == Fraction(clock["fps"])
            and actual["canvas"] == clock["canvas"], "预览帧数、帧率或画幅变化")
    args = [sys.executable, "-B", "-X", "utf8", CHECK, media, "--expected-duration", str(clock["duration"])]
    if srt:
        args += ["--srt", local(work, srt)]
    report = json.loads(run(args, work))
    require(report["技术通过"] and report["解码帧数"] == actual["frames"], "全长技术检查未通过")
    save(work / "check.json", dict(clock=actual, media=str(media), sha256=sha(media), report=report))
    return report


def audio_hash(work, media):
    return run(["ffmpeg", "-nostdin", "-v", "error", "-protocol_whitelist", "file", "-i", media,
                "-map", "0:a:0", "-c:a", "copy", "-f", "hash", "-hash", "sha256", "-"], work).strip()


def overlay(work, media, clock, timing, index, layer):
    require(index is not None and 0 <= index < len(timing["words"]), "需有效剪后词序号，从 0 数起")
    word = timing["words"][index]
    start, end = word["first_frame"], word["end_frame"]
    require(end > start, "该词不足一帧，需另核动作范围")
    fps = Fraction(clock["fps"])
    # Start a silent, pre-rendered full-canvas plate at the verified word. Leave the base clock alone.
    probe, = json.loads(run(["ffprobe", "-v", "error", "-protocol_whitelist", "file", "-show_streams",
                             "-count_frames", "-of", "json", layer], work))["streams"]
    require([probe["width"], probe["height"]] == clock["canvas"], "插镜画布不匹配")
    args = []
    if layer.suffix.lower() == ".png" and probe["codec_name"] == "png":
        args = ["-framerate", str(fps)]
        graph = "[1:v:0]null[plate];"
    else:
        require(layer.suffix.lower() == ".mov" and probe["codec_name"] == "qtrle"
                and probe["pix_fmt"] == "argb" and Fraction(probe["avg_frame_rate"]) == fps
                and Fraction(probe["r_frame_rate"]) == fps, "动效需同帧率、无声、带透明通道的 qtrle MOV")
        end = start + int(probe["nb_read_frames"])
        require(start < end <= clock["frames"], "动效越过片尾或无帧")
        graph = f"[1:v:0]settb={fps.denominator}/{fps.numerator},setpts=N+{start}[plate];"
    out = work / "layer-preview.mp4"
    graph += f"[0:V:0][plate]overlay=enable='between(n,{start},{end-1})':eof_action=repeat[v]"
    run(["ffmpeg", "-nostdin", "-n", "-v", "error", "-xerror", "-protocol_whitelist", "file", "-i", media,
         "-protocol_whitelist", "file", *args, "-i", layer, "-filter_complex", graph,
         "-map", "[v]", "-map", "0:a:0", "-c:a", "copy", "-c:v", "libx264", "-preset", "veryfast",
         "-fps_mode", "passthrough", out], work)
    require(audio_hash(work, media) == audio_hash(work, out), "原声码流变化，停用此预览")
    return out, [start, end]


def finish(work, args):
    media = local(work, args.media)
    summary = prepare(work, {"H": dict(file=media, words=args.words)}, hand=True)
    summary.pop("candidates")
    clock = read(work / "clocks.json")["H"]
    out, srt = media, args.srt
    if args.words:
        summary.update(make_plan(work, work, [dict(source="H", start=0, end=clock["duration"],
                                                 reason="保留交付全片")], hand=True))
        srt = srt or summary["srt"]
        if args.layer:
            out, summary["layer_frames"] = overlay(work, media, clock, read(Path(summary["timing"])),
                                                    args.word, local(work, args.layer))
            summary.update(preview=str(out), audio_copy_verified=True)
    else:
        require(not args.layer, "没有已核剪后词表，不能按词落镜")
        summary.update(timing=None, words=0)
    if args.layer:
        save(work / "layer.json", dict(layer=str(args.layer.resolve()), sha256=sha(args.layer),
                                      word=args.word, frames=summary["layer_frames"]))
    summary.update(clock=clock, checked_srt=str(srt) if srt else None,
                   check=verify(work, out, clock, srt))
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("doctor")
    prep = sub.add_parser("prepare")
    prep.add_argument("manifest", type=Path)
    prep.add_argument("out", type=Path)
    plan = sub.add_parser("plan")
    plan.add_argument("prepared", type=Path)
    plan.add_argument("selection", type=Path)
    preview = sub.add_parser("preview")
    preview.add_argument("plan", type=Path)
    preview.add_argument("--plan-id", "--approved-plan", dest="plan_id", required=True,
                         help="reviewed plan digest for an in-scope local rough preview, not a user sign-off")
    hand = sub.add_parser("finish")
    hand.add_argument("media", type=Path)
    hand.add_argument("out", type=Path)
    hand.add_argument("--words", type=Path)
    hand.add_argument("--srt", type=Path)
    hand.add_argument("--layer", type=Path)
    hand.add_argument("--word", type=int)
    args = parser.parse_args()
    info = doctor()
    if args.cmd == "doctor":
        return info
    if args.cmd in ("prepare", "finish"):
        work = args.out.resolve()
        scope(work, True)
        work.mkdir(parents=True, exist_ok=False)
        if args.cmd == "finish":
            require((args.word is None) == (args.layer is None), "--word 和 --layer 必须配对")
            return finish(work, args)
        manifest = local(work, args.manifest)
        data = read(manifest)
        for entry in data.values():
            for field in ("file", "words"):
                if entry.get(field):
                    entry[field] = manifest.parent / entry[field]
        return prepare(work, data)
    if args.cmd == "plan":
        base = args.prepared.resolve(strict=True)
        scope(base, True)
        require(read(base / "mode.json") == "rough", "手剪交付不能重剪")
        work = Path(tempfile.mkdtemp(prefix="plan-", dir=base))
        return make_plan(base, work, read(local(work, args.selection)))
    work = args.plan.resolve(strict=True)
    scope(work, True)
    require(read(work.parent / "mode.json") == "rough" and work.name.startswith("plan-")
            and args.plan_id == plan_id(work), "非粗剪计划或版次不符")
    # Reserve this revision once. An interrupted render requires checking the existing receipt.
    save(work / "render-request.json", {"plan_id": args.plan_id, "quality": "preview"})
    # The local rough-cut brief covers preview rendering only. This flag never locks a cut.
    result = takes(work, "render", edl=str(work / "selection.json"), approved=True,
                   quality="preview", inspect=True)
    report = verify(work, local(work, result["output"]), read(work / "plan.json"),
                    read(work / "export.json").get("srt"))
    return dict(output=result["output"], evidence=result["evidence"], cuts=result["cuts"],
                review=result["review"], check=report)


if __name__ == "__main__":
    try:
        print(json.dumps(main(), ensure_ascii=False, allow_nan=False, indent=2))
    except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError, ArithmeticError) as e:
        sys.exit(f"停在本地检查，勿沿用未验产物。请核实后重做该步或回原生路径。{e}")
