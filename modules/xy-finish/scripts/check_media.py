"""只读检查本地预览片的首条非封面视频、首条音轨及可选 UTF-8 SRT。"""
import argparse
import json
import math
from pathlib import Path
import re
import subprocess
import sys


STAMP = r"(\d{2,}):([0-5]\d):([0-5]\d),(\d{3})"
TIMING = re.compile(STAMP + r"\s*-->\s*" + STAMP)


def milliseconds(fields):
    h, m, s, ms = map(int, fields)
    return ((h * 60 + m) * 60 + s) * 1000 + ms


def check_srt(path, duration, errors):
    count = last_end = last_start = 0
    with path.open(encoding="utf-8-sig") as source:
        for line in source:
            if not line.strip():
                continue
            count += 1
            label = f"字幕块 {count} "
            if line.strip() != str(count):
                errors.append(label + "序号异常")
            match = TIMING.fullmatch(next(source, "").strip())
            if not match:
                errors.append(label + "时间码格式错误")
                break
            start = milliseconds(match.groups()[:4])
            end = milliseconds(match.groups()[4:])
            if start >= end or end > round(duration * 1000):
                errors.append(label + "时长非正或超出视频")
            if start < last_start:
                errors.append(label + "时间倒序")
            elif start < last_end:
                errors.append(label + "与前文重叠")
            last_start, last_end = start, max(end, last_end)
            has_text = False
            for body in source:
                if not body.strip():
                    break
                if TIMING.fullmatch(body.strip()):
                    errors.append(label + "疑似缺少分隔空行")
                has_text = True
            if not has_text:
                errors.append(label + "正文为空")
    if not count:
        errors.append("字幕文件为空")
    return count


def decode(path, audio, report, errors):
    cmd = ["ffmpeg", "-nostdin", "-hide_banner", "-nostats", "-xerror",
           "-progress", "pipe:1", "-protocol_whitelist", "file", "-i", str(path), "-map", "0:V:0",
           "-vf", "blackdetect=d=0.2", "-fps_mode", "passthrough"]
    if audio:
        cmd += ["-map", "0:a:0", "-af",
                "astats=measure_perchannel=none:measure_overall=Peak_level+RMS_level"]
    cmd += ["-f", "null", "-"]
    frames = 0
    rms = peak = -math.inf
    black = []
    with subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          text=True, encoding="utf-8", errors="replace") as proc:
        for line in proc.stdout:
            if re.fullmatch(r"frame=\d+", line.strip()):
                frames = int(line.split("=")[1])
            elif line.startswith(("[blackdetect", "[Parsed_blackdetect")):
                match = re.search(r"black_start:(\S+) black_end:(\S+)", line)
                if match:
                    black.append(list(map(float, match.groups())))
            elif line.startswith("[Parsed_astats"):
                if "Peak level dB:" in line:
                    peak = float(line.split()[-1])
                elif "RMS level dB:" in line:
                    rms = float(line.split()[-1])
    report["解码帧数"] = frames
    report["全程解码成功"] = proc.returncode == 0 and frames > 0
    if not report["全程解码成功"]:
        errors.append("解码失败或无视频帧")
    if black:
        report["预警"].append({"连续黑场区间秒（至少0.2秒）": black})
    if audio:
        if math.isfinite(peak) and math.isfinite(rms):
            report.update({"峰值dBFS": peak, "均方根电平dBFS": rms})
        else:
            errors.append("全静音、无音频样本或无法测量电平")


def inspect(args, report, errors):
    path = args.video.resolve()
    if not path.is_file():
        errors.append("找不到视频文件")
        return
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries",
         "format=duration:stream=codec_type,duration:stream_disposition=attached_pic",
         "-protocol_whitelist", "file", "-of", "json", str(path)], capture_output=True, check=True)
    data = json.loads(probe.stdout)
    streams = data.get("streams", [])
    video = next((s for s in streams if s["codec_type"] == "video"
                  and not s.get("disposition", {}).get("attached_pic")), None)
    audio = any(s["codec_type"] == "audio" for s in streams)
    report.update({"有视频": video is not None, "有音轨": audio})
    if not audio:
        errors.append("缺少音轨")
    if video is None:
        errors.append("缺少视频轨")
        return
    decode(path, audio, report, errors)
    duration = float(video.get("duration") or data["format"]["duration"])
    if not math.isfinite(duration) or duration <= 0:
        errors.append("视频时长无效")
        return
    report["视频时长秒"] = duration
    if args.expected_duration is not None:
        expected = args.expected_duration
        if not math.isfinite(expected) or expected <= 0:
            errors.append("预期时长必须为正数")
        elif abs(duration - expected) > 0.1 + 1e-9:
            errors.append("视频与预期时长相差超过0.1秒")
    if args.srt:
        report["已检查字幕块数"] = check_srt(args.srt, duration, errors)


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video", type=Path)
    parser.add_argument("--srt", type=Path)
    parser.add_argument("--expected-duration", type=float, help="预期视频秒数，容差0.1秒")
    errors = []
    report = {"问题": errors, "预警": [], "范围": "仅技术检查，无法判断语义、听感或授权。"}
    try:
        inspect(parser.parse_args(), report, errors)
    except UnicodeError:
        errors.append("请检查字幕是否为 UTF-8 编码")
    except OSError:
        errors.append("请检查本地文件可读性及 ffprobe、ffmpeg 是否可用")
    except (subprocess.CalledProcessError, ValueError, KeyError, TypeError):
        errors.append("媒体探测失败或无法解析检测结果")
    report["技术通过"] = not errors
    print(json.dumps(report, ensure_ascii=False, allow_nan=False))
    return int(bool(errors))


if __name__ == "__main__":
    sys.exit(main())
