# SPDX-License-Identifier: MIT
"""Standard-library CSV catalogue. No network, renderer or installation required."""
import argparse
import csv
import html
import json
import re
import stat
from collections import Counter
from pathlib import Path
from urllib.parse import quote

FIELDS = "id,collection,title,category,path,credit,license".split(",")
RESEARCH = "范围,作品,作品ID,编号,标题,汇总分类,分段".split(",")
DEVICE = re.compile(r"(?:con|prn|aux|nul|com[0-9¹²³]|lpt[0-9¹²³])", re.I)


def local(root, rel, suffixes):
    """root is selected by the operator. Never infer it from a catalogue."""
    parts = rel.split("/")
    path = root
    for part in parts:
        if (not re.fullmatch(r"[\w. -]+", part) or part != part.strip()
                or part.endswith(".") or DEVICE.fullmatch(part.split(".")[0].rstrip())):
            raise ValueError("仅接受安全的相对路径，用 / 分隔")
        path = path / part
        info = path.lstat()
        if (stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0)
                & stat.FILE_ATTRIBUTE_REPARSE_POINT):
            raise ValueError("不允许符号链接或重解析点")
    if not path.resolve(strict=True).is_relative_to(root):
        raise ValueError("路径越界")
    if (path.suffix.lower() not in suffixes or not stat.S_ISREG(info.st_mode)
            or not info.st_size):
        raise ValueError("格式错误、空文件或非常规文件")
    return path


def load(root, manifest="catalog.csv", research=False):
    root = Path(root).resolve(strict=True)
    records, ids, paths = [], set(), set()
    with local(root, manifest, {".csv"}).open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream, strict=True)
        fields = reader.fieldnames or []
        required = RESEARCH if research else FIELDS
        if (len(fields) != len(set(fields)) or not set(required) <= set(fields)
                or (not research and fields != FIELDS)):
            raise ValueError("请检查表头、字段顺序或清单模式")
        for row in reader:
            try:
                if None in row or None in row.values() or any(
                        not row[k].strip() or not row[k].isprintable() for k in required):
                    raise ValueError("缺字段、多余字段、空值或控制字符")
                if research:
                    work = row["作品ID"].lstrip("'")
                    row = dict(id=work + "-" + row["编号"],
                               collection=row["范围"] + "/" + row["作品"],
                               title=row["标题"], category=row["汇总分类"],
                               path=row["分段"], credit="见自备清单", license="仅作本地研究")
                key = row["id"].casefold()
                path = local(root, row["path"], {".mp4", ".webm"})
                identity = path.stat()
                inode = (identity.st_dev, identity.st_ino)
                if key in ids or inode in paths:
                    raise ValueError("编号或文件重复")
                ids.add(key)
                paths.add(inode)
                records.append(row)
            except (ValueError, OSError) as exc:
                raise ValueError(f"清单第 {reader.line_num} 行，{exc}") from exc
    return records


def select(rows, group="", category="", query="", scope=""):
    return [r for r in rows if (not group or r["collection"] == group)
            and (not scope or r["collection"].split("/", 1)[0] == scope)
            and (not category or r["category"] == category)
            and query.casefold() in " ".join(r[k] for k in FIELDS[:4]).casefold()]


def render(rows):
    if not rows:
        raise ValueError("没有可预览的文件")
    cards = []
    for r in rows:
        label = " · ".join(r[k] for k in ("collection", "category", "id", "title"))
        credit = r["credit"] + " / " + r["license"]
        cards.append(f'<li><button data-file="{quote(r["path"])}">{html.escape(label)}</button>'
                     f' <small>{html.escape(credit)}</small></li>')
    return """<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; media-src file: 'self'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; base-uri 'none'">
<title>本地选片</title>
<style>body{font:16px/1.6 sans-serif;max-width:58rem;margin:auto;padding:1rem}
video{display:block;width:100%;height:47vh;background:#14151b}button,input{font:inherit}
li{padding:.4em 0}small{color:#555}button[aria-current=true]{background:#cef4db}
button{text-align:left}input{max-width:55%}</style>
<h1>本地选片</h1><video controls playsinline></video>
<p><button id="normal">恢复原速 1×</button> <input type="search" aria-label="筛选" placeholder="合集、分类、编号或标题"> <output></output></p>
<ol>""" + "\n".join(cards) + """</ol>
<script>
const video = document.querySelector('video'), input = document.querySelector('input');
const items = [...document.querySelectorAll('li')];
function filter(){
  const q = input.value.toLowerCase().trim();
  for(const li of items) li.hidden = !li.textContent.toLowerCase().includes(q);
  document.querySelector('output').value = items.filter(li=>!li.hidden).length+' 条';
}
input.oninput = filter;
filter();
document.querySelector('#normal').onclick = ()=>video.playbackRate = 1;
for(const li of items) li.querySelector('button').onclick = function(){
  for(const item of items) item.firstChild.removeAttribute('aria-current');
  this.setAttribute('aria-current','true');
  video.src = this.dataset.file;
  video.defaultPlaybackRate = video.playbackRate = 1;
  video.play().catch(()=>document.querySelector('output').value='无法播放，请检查格式或使用原生控件');
};
</script></html>"""


def timecode(ms):
    minutes, tail = divmod(ms, 60000)
    return f"{minutes:02}:{tail//1000:02}.{tail%1000:03}"


def read_index():
    """Read only the inert JSON block. Never execute the page or follow links."""
    page = Path(__file__).with_name("index.html").read_text(encoding="utf-8")
    marker = '<script id="records" type="application/json">'
    if page.count(marker) != 1:
        raise ValueError("缺少唯一索引数据")
    data = json.loads(page.split(marker)[1].split("</script>", 1)[0])
    groups = data["groups"]
    rows, works, ids = [], set(), set()
    for rank, w in enumerate(data["works"], 1):
        work, url, scope = w["id"], w["url"], w["scope"]
        if (not re.fullmatch("[0-9]{19}", work) or work in works
                or url != "https://www.douyin.com/video/" + work or scope not in ("十作", "番外")):
            raise ValueError("来源或范围不合法")
        works.add(work)
        previous = 0
        for no, begin, end, duration, group, tag in w["clips"]:
            key = work + "-" + no
            if (not re.fullmatch("[A-Z0-9]{1,4}", no) or key in ids
                    or not all(type(x) is int for x in (begin, end, duration, group))
                    or not previous <= begin < end or not 0 <= group < len(groups)
                    or duration <= 0 or abs(end - begin - duration) > 1
                    or not re.fullmatch("[一-龥]{2,6}", tag)):
                raise ValueError("编号、分类、标签或时码不合法")
            ids.add(key)
            previous = end
            rows.append(dict(id=key, collection=f"{scope}/{rank:02}", title=tag,
                             category=groups[group], start=timecode(begin), end=timecode(end),
                             duration=f"{duration/1000:.3f}s", url=url))
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("index", "check", "list", "build"))
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parent)
    parser.add_argument("--manifest", default="catalog.csv")
    parser.add_argument("--research", action="store_true", help="只读兼容本地研究清单")
    for opt in ("group", "category", "query", "scope"):
        parser.add_argument("--" + opt, default="")
    args = parser.parse_args()
    try:
        if args.action == "index":
            if args.research or args.manifest != "catalog.csv" or args.root != Path(__file__).resolve().parent:
                raise ValueError("index 仅读取随附的研究索引")
            rows = read_index()
            hits = select(rows, args.group, args.category, "", args.scope)
            hits = [r for r in hits if all(t in " ".join(r.values()).casefold()
                                           for t in args.query.casefold().split())]
            print(f"研究索引 {len(rows)} 条，匹配 {len(hits)} 条", dict(Counter(r["category"] for r in hits)))
            for r in hits:
                print(" | ".join(r.values()))
            return
        if args.research and args.action == "build":
            raise ValueError("研究清单只读，请使用自备选片页")
        root = args.root.resolve(strict=True)
        rows = load(root, args.manifest, args.research)
        hits = select(rows, args.group, args.category, args.query, args.scope)
        print(f"清单 {len(rows)} 条，选中 {len(hits)} 条", dict(Counter(r["category"] for r in hits)))
        if args.action == "list":
            for r in hits:
                print(" | ".join(r[k] for k in FIELDS))
        if args.action == "build":
            page = render(hits)
            with (root / "preview.html").open("x", encoding="utf-8") as out:
                out.write(page)
            print("已在所选库根目录新建 preview.html")
    except (ValueError, OSError, csv.Error, TypeError, KeyError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
