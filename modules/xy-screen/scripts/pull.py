"""离线参考片工作台。机器只生成定位候选，观察由实际看片的执行者填写。"""
import argparse
import base64
import hashlib
import json
import math
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from urllib.parse import urlsplit

HERE = Path(__file__).resolve().parent
FIELDS = "动作 口播 运镜 转场 声音 参数 推断 问题 借用 不用".split()
VERSION = 2
FORMATS = "mov,matroska,webm,avi"


def require(test, why):
    if not test:
        raise ValueError(why)


def pack(obj):
    return json.dumps(obj, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def read(p):
    return json.loads(p.read_text(encoding="utf-8-sig"))


def stamp(t):
    m, s = divmod(round(t * 1000), 60000)
    return f"{m:02}:{s // 1000:02}.{s % 1000:03}"


def public(url):
    u = urlsplit(url)
    require(u.scheme == "https" and u.hostname and "." in u.hostname and not u.username
            and not u.password and not u.fragment and not u.query and not re.search(r"[\s\\|]", url)
            and u.path.strip("/"), "请提供不含鉴权参数的 HTTPS 公开作品页")
    return url


def command(*cmd):
    p = subprocess.run(cmd, capture_output=True, timeout=900)
    require(p.returncode == 0, f"{cmd[0]} 读取失败，请核本地原片、编码、解码区间和磁盘空间")
    return p.stdout


def probe(p):
    require(p.is_file() and p.stat().st_size, "原件缺失或为空")
    meta = json.loads(command("ffprobe", "-v", "error", "-protocol_whitelist", "file",
                              "-format_whitelist", FORMATS, "-show_streams", "-show_format", "-of", "json", str(p)))
    ss = meta["streams"]
    stream = next((s for s in ss if s["codec_type"] == "video" and not s["disposition"]["attached_pic"]), None)
    require(stream and stream.get("width") and stream.get("height"), "缺真实视频轨")
    duration = float(stream.get("duration") or meta["format"]["duration"])
    require(0 < duration < math.inf, "无有效时长")
    return duration, any(s["codec_type"] == "audio" for s in ss)


def proxy(p, target, start, end):
    command("ffmpeg", "-nostdin", "-v", "error", "-xerror", "-n", "-protocol_whitelist", "file",
            "-format_whitelist", FORMATS, "-ss", str(start), "-i", str(p), "-t", str(end-start), "-map", "0:V:0", "-map", "0:a:0?",
            "-map_metadata", "-1", "-map_chapters", "-1", "-vf",
            "scale=960:960:force_original_aspect_ratio=decrease:force_divisible_by=2:flags=lanczos,setsar=1",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "22", "-pix_fmt", "yuv420p",
            "-fps_mode", "vfr", "-c:a", "aac", "-af", "aresample=async=1:first_pts=0",
            "-movflags", "+faststart", str(target))
    d, sound = probe(target)
    require(abs(d - (end-start)) < .18, "选段未完整解码，核对视频时轴")
    return sound


def scan(p, lo, hi, sound):
    import cv2
    import numpy as np
    peaks = []
    if sound:
        pcm = command("ffmpeg", "-v", "error", "-xerror", "-i", str(p), "-vn", "-ac", "1",
                      "-ar", "8000", "-f", "s16le", "-")
        samples = np.frombuffer(pcm, "<i2").astype("int32")
        require(samples.size, "音轨无法解码")
        peaks = np.abs(np.pad(samples, (0, -len(samples) % 80))).reshape(-1, 80).max(axis=1)
        peaks = np.rint(100*peaks/max(1, peaks.max())).astype(int).tolist()[:math.ceil((hi-lo)*100)]
    cap = cv2.VideoCapture(str(p))
    prev, t0, change = None, -1, []
    while cap.grab():
        t = cap.get(cv2.CAP_PROP_POS_MSEC)/1000
        if t-t0 < .075:
            continue
        ok, frame = cap.retrieve()
        require(ok, "抽帧失败")
        frame = cv2.resize(frame, (64, 36), interpolation=cv2.INTER_AREA)
        if prev is not None:
            change.append((float(cv2.absdiff(prev, frame).mean()), round(t+lo, 3)))
        prev, t0 = frame, t
    cap.release()
    require(prev is not None, "没有可读画面")
    # Adaptive threshold and non-maximum suppression. No implied shot count.
    med = float(np.median([v for v,t in change])) if change else 0
    cuts = [lo, hi]
    for v,t in sorted(change, reverse=True):
        if v < max(15, med*3):
            break
        if min(abs(t-u) for u in cuts) >= .45:
            cuts.append(t)
    cuts.sort()
    segments = []
    for a,b in zip(cuts,cuts[1:]):
        score = max((v for v,t in change if a<t<b),default=0)
        step = 1 if score>14 else 3
        keys = [round(float(x),3) for x in np.arange(a,b,step)]
        segments.append(dict(起=a,止=b,关键点=keys, **dict.fromkeys(FIELDS, "")))
    return peaks, segments


def validate(notes, base):
    require(type(notes) is dict and type(notes.get("片段")) is list, "请提供真实观察记录")
    require(notes["片源"] == base, "片源、范围或版本有变化，请核对来源")
    lo, hi = base["起"], base["止"]
    require(notes["看片"] in ("看听", "仅看") and (base["音轨"] or notes["看片"] == "仅看"),
            "核实际看片方式，无音轨只能仅看")
    require(notes["片段"], "片段为空")
    for row in notes["片段"]:
        a,b = row["起"],row["止"]
        require(type(a) in (int,float) and type(b) in (int,float) and lo <= a < b <= hi
                and type(row["关键点"]) is list and row["关键点"]
                and all(type(k) in (int,float) and a <= k < b for k in row["关键点"]), "核片段顺序、边界及关键点")
        lo = b
        for k in FIELDS:
            s = row[k]
            require(isinstance(s,str) and len(s.strip()) >= 2 and not re.fullmatch(
                r"[-—.。?？\s]+|待[填补核定].*|暂无|未知|无|TODO.*|未看片.*|示例|占位.*",s.strip(),re.I),
                "请实填或明确证据边界：" + k)
        require(len(set(row[k].strip() for k in FIELDS)) >= 4 and
                len(re.sub(r"[\W_]", "", row["动作"])) >= 4, "缺少可定位动作，不能重复填占位内容")
        if notes["看片"] == "仅看":
            require(row["声音"] in ("未听", "无音轨") and row["口播"] in ("未听", "无音轨"),
                    "仅看不能填听感或口播，标未听或无音轨")
    return notes

def artifact(root):
    state = read(root/"定位.json")
    for f,h in state["摘要"].items():
        require(f in ("预览.mp4","观察草稿.json","候选.html") and sha(root/f)==h,
                "旧产物损坏或手改，请保留原件后另指定输出目录")
    require(set(state["摘要"]) == {"预览.mp4","观察草稿.json","候选.html"}, "旧产物缺文件")
    return state


def render(data, folder, embed):
    html = (HERE.parent/"assets"/"拉片.html").read_text(encoding="utf8")
    require(all(tag in html for tag in ("<video ", "<canvas ", "@MEDIA@", "@DATA@", "function tick()")),
            "拉片页面模板不完整")
    src = "预览.mp4"
    if embed:
        p = folder/src
        require(p.stat().st_size <= 64*1024**2, "独立页过大，缩小区间或使用同目录播放")
        src = "data:video/mp4;base64,"+base64.b64encode(p.read_bytes()).decode()
    return html.replace("@MEDIA@",src).replace("@DATA@",pack(data).replace("<",r"\u003c"))


def prepare(a, p, origin, name):
    require(p.suffix.lower() in {".mp4",".m4v",".mov",".mkv",".webm",".avi"}, "只读本地视频容器")
    duration, sound = probe(p)
    lo,hi = a.start, a.end if a.end is not None else round(duration,3)
    require(0 <= lo < hi <= duration+.001 and hi-lo <= 1800, "区间越界或超过单段30分钟，请按需分段")
    base = dict(版本=VERSION, 来源=origin or name, 作者=name if origin else "", SHA256=sha(p),
                起=lo, 止=hi, 音轨=sound)
    folder = a.out/hashlib.sha256(pack(base).encode()).hexdigest()[:20]
    if not folder.exists() and not getattr(a,"separate",False):
        # Only consider our own records within the designated output root.
        for sub in a.out.iterdir():
            if not re.fullmatch("[a-f0-9]{20}",sub.name) or sub.resolve()!=sub.absolute():
                continue
            for prior in sub.glob("实看-*.json"):
                try:
                    old = read(prior)["观察"]["片源"]
                    if not all(old[k]==base[k] for k in ("来源","SHA256","版本")):
                        continue
                    previous = verify(prior)
                    cursor = lo
                    for row in previous["片段"]:
                        if row["起"] <= cursor < row["止"]:
                            cursor = row["止"]
                    if cursor >= hi and (not sound or previous["看片"]=="看听"):
                        print("实看已覆盖所问范围，限原授权内复用；需独立选段用 --separate",prior)
                        return
                except (KeyError, ValueError, OSError, TypeError):
                    continue
    if folder.exists():
        state = artifact(folder)
        require(state["片源"]==base,"原片不同")
        print("复用",folder)
        for prior in folder.glob("实看-*.json"):
            try:
                verify(prior)
                print("已有实看，先查适用问题及范围",prior)
            except (KeyError, ValueError, OSError, TypeError):
                print("原分析需复核",prior)
        return
    with tempfile.TemporaryDirectory(dir=a.out) as td:
        tmp = Path(td)/"work"
        tmp.mkdir()
        video = tmp/"预览.mp4"
        require(proxy(p,video,lo,hi)==sound, "音轨缺失，不能冒充原声")
        peaks, rows = scan(video,lo,hi,sound)
        notes = dict(片源=base,看片="机器候选",片段=rows)
        (tmp/"观察草稿.json").write_text(json.dumps(notes,ensure_ascii=False,indent=2),encoding="utf8")
        data = dict(**notes,波形=peaks)
        (tmp/"候选.html").write_text(render(data,tmp,False),encoding="utf8")
        state = dict(片源=base,波形=peaks,摘要={f.name:sha(f) for f in tmp.iterdir()})
        (tmp/"定位.json").write_text(pack(state),encoding="utf8")
        tmp.rename(folder)
    print("机器候选，尚未看片", folder, len(rows),"段",pack(base))


def verify(path):
    state = artifact(path.parent)
    data = read(path)
    require(type(data) is dict and "观察" in data and path.with_suffix(".html").stat().st_size > 0,
            "实看记录缺失或页面为空")
    validate(data["观察"],state["片源"])
    stem = "实看-"+hashlib.sha256(pack([data["观察"],data["独立"]]).encode()).hexdigest()[:16]
    require(path.stem == stem and sha(path.with_suffix(".html")) == data["页面摘要"],
            "实看记录与页面不一致")
    return data["观察"]


def finish(a):
    state = artifact(a.folder)
    notes = validate(read(a.notes),state["片源"])
    require(not (a.embed_owned and notes["片源"]["作者"]), "第三方仅限内部临时分析，不打包")
    stem = "实看-"+hashlib.sha256(pack([notes,a.embed_owned]).encode()).hexdigest()[:16]
    f = a.folder/(stem+".json")
    page = f.with_suffix(".html")
    if f.exists():
        verify(f)
        print("复用",page)
    else:
        html = render(dict(**notes,波形=state["波形"]),a.folder,a.embed_owned)
        with page.open("x",encoding="utf8") as out:
            out.write(html)
        with f.open("x",encoding="utf8") as out:
            out.write(pack(dict(观察=notes,独立=a.embed_owned,页面摘要=sha(page))))
        verify(f)
        print(page)
    print(f)


def export(notes, index):
    base = notes["片源"]
    url = public(base["来源"])
    require(1 <= index <= len(notes["片段"]), "段号超出范围")
    row = notes["片段"][index-1]
    loc = stamp(row["起"])+"–"+stamp(row["止"])
    item = dict(来源=url,定位=loc,指纹=base["SHA256"],看片=notes["看片"],
                **{k:row[k].strip() for k in ("问题","动作","参数","借用","不用")})
    require(not re.search(r"[\r\n|]|://",item["动作"]) and len(re.sub(r"[\W_]","",item["动作"]))>=4,
            "摘录需具体单行观察")
    print(f"同题实看 {url} | {loc} | {item['动作']}")
    print("拉片取用 "+pack(item))


def terms(q):
    return {x for word in re.findall(r"[\u3400-\u9fff]+|[a-z0-9]+",q.lower())
            for x in ([word] if word.isascii() else [word[i:i+2] for i in range(len(word)-1)])}


def find(q, research, cases):
    sources = []
    if research:
        require(research.is_file() and research.suffix.lower()==".md", "请指定本地研究文档")
        text = research.read_text(encoding="utf-8-sig")
        for line in text.splitlines():
            if line.startswith("拉片取用 "):
                x = json.loads(line[5:])
                sources.append((x["问题"],line,str(research)))
            elif line.startswith("同题实看 "):
                sources.append(("",line,str(research)))
    if cases and cases.is_file():
        for part in re.split(r"(?m)^#{2,3} ",cases.read_text(encoding="utf-8-sig"))[1:]:
            title,_,body = part.partition("\n")
            if body.strip():
                sources.append((title,body.strip(),str(cases)+"#"+title))
    else:
        print("未提供可读案例，仅查指定研究",file=sys.stderr)
    tokens = terms(q)
    ranked = []
    for title,body,path in sources:
        score = len(tokens & terms(title))*4+len(tokens & terms(body))
        if score:
            ranked.append((score,title,body,path))
    if not ranked:
        print("未命中，换观众问题或按当期证据判断")
    for _,title,body,path in sorted(ranked,key=lambda x:-x[0])[:2]:
        print(path,title,body,sep="\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="action",required=True)
    p = subs.add_parser("prepare")
    p.add_argument("source")
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--origin")
    p.add_argument("--author", help="公开来源的作者名或研究代号，勿填隐私信息")
    p.add_argument("--separate",action="store_true",help="需要单独选段，跳过宽范围旧报告")
    p.add_argument("--start",type=float,default=0.0)
    p.add_argument("--end",type=float)
    f = subs.add_parser("finish")
    f.add_argument("folder",type=Path)
    f.add_argument("notes",type=Path)
    f.add_argument("--embed-owned",action="store_true")
    e = subs.add_parser("export")
    e.add_argument("record",type=Path)
    e.add_argument("--segment",required=True,type=int)
    g = subs.add_parser("find")
    g.add_argument("question")
    g.add_argument("--research",type=Path)
    g.add_argument("--cases",type=Path)
    g.add_argument("--map",type=Path,help="只查映射中获准的经验资料")
    g.add_argument("--source",choices=("shots","visual","cuts"))
    g.add_argument("--read",type=int,choices=(1,2,3),help="读指定候选的原段")
    m = subs.add_parser("assets", help="只查本机已盘点的素材，不查经验或个人来源")
    m.add_argument("question", help="动作、场景和注视对象，或精确素材 ID")
    m.add_argument("--map", type=Path, required=True)
    m.add_argument("--mode", choices=("direct","adapt","method","reference","pending","discard"))
    m.add_argument("--type", help="按盘点类型精确限定")
    m.add_argument("--read", type=int, choices=(1,2,3), help="展开对应原件及可看听媒体的位置")
    a = parser.parse_args()
    if a.action=="assets":
        sys.path.insert(0, str(HERE.parents[2] / "resources"))
        from materials import lookup
        print(pack(lookup(a.map, a.question, a.mode, a.type, a.read)))
    elif a.action=="prepare":
        require("://" not in a.source, "仅支持已获准的本地视频")
        p = Path(a.source).resolve(strict=True)
        require(not a.out.resolve().is_relative_to(HERE.parents[2]), "分析输出须在套件之外")
        a.out.mkdir(exist_ok=True, parents=True)
        prepare(a,p,public(a.origin) if a.origin else "",(a.author or "未核作者") if a.origin else p.name)
    elif a.action=="finish":
        require(not a.folder.resolve().is_relative_to(HERE.parents[2]), "观察记录须在套件之外")
        finish(a)
    elif a.action=="export":
        export(verify(a.record),a.segment)
    else:
        if a.map:
            require(not (a.research or a.cases), "映射查询不混用单独文件")
            sys.path.insert(0, str(HERE.parents[2] / "resources"))
            from experience import lookup
            try:
                lookup(a.map, a.question, a.source, a.read)
            except (OSError, RuntimeError, ValueError) as exc:
                message = str(exc) if type(exc) is ValueError else "映射不可读，请核对本机配置"
                print("经验检索未完成，" + message + "。不以缺项推断不存在案例。", file=sys.stderr)
                sys.exit(2)
        else:
            require(not (a.source or a.read), "请提供 --map")
            find(a.question,a.research,a.cases)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf8")
    sys.stderr.reconfigure(encoding="utf8")
    try:
        main()
    except Exception as exc:
        print("未完成：",str(exc) if type(exc) is ValueError else type(exc).__name__+
              "，核原片可访问性、依赖、文件结构及权限。受限即停，不据文案推断音画。",file=sys.stderr)
        sys.exit(2)
