"""Query a reviewed local selection. Only an explicit maintenance call writes an index."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import tempfile

from experience import check_local
from resolve import BASE, CATALOG, resolve

FIELDS = """id mediaId sha256 title type role group library use status reuseMode artworkDirect
methodOnly methodKeep redesign defaultPick seriesDefault ownerScope limit action reason rights
kind cue""".split()
OPTIONAL = "sync seconds w h alpha".split()
MEDIA = {"image": {".png", ".jpg", ".jpeg", ".webp"}, "video": {".mp4", ".mov", ".mkv", ".webm"},
         "audio": {".wav", ".mp3", ".flac", ".m4a"}}
GATES = {"footage", "motion", "audio", "sfx", "logos", "character", "seriesBackground"}
MODES = {"仅借讲解方法，原画不直用": "method", "本系列原画可直用": "direct",
         "仅作角色参考": "reference", "调整后再用": "adapt",
         "待核后再定": "pending", "不进当前精选": "discard"}
INVALID = (OSError, RuntimeError, KeyError, TypeError, ValueError, AttributeError)
FALLBACK = "未核实素材。保留原镜或按授权另做，不用近似件顶替。"


def require(ok):
    if not ok:
        raise ValueError("选片索引或范围不符")


def read_json(path):
    check_local(path)
    require(path.suffix.lower() == ".json" and not path.is_relative_to(BASE.parent)
            and not path.name.lower().startswith(".env")
            and path.is_file() and path.stat().st_size < 32_000_000)
    return json.loads(path.read_text(encoding="utf-8-sig"))


def mapped(config, key):
    require(key in GATES)
    root, leaf, _ = CATALOG[key]
    entries = config.get("entries", {})
    path = Path(entries[key]) if key in entries else Path(config["roots"][root]) / leaf
    check_local(path)
    return resolve(config, key)


def library(mapping):
    config = read_json(mapping)
    root = mapped(config, "footage")
    folder = root / "选片.local"
    scope = read_json(folder / "范围.json")
    require(root == Path(scope["anchors"]["footage"]) and isinstance(scope["items"], dict))
    return config, folder / "索引.json", scope


def category(r):
    """Formal fields only. Inconsistent flags never promote an option."""
    lane = classify(r)
    require(lane == MODES[r["reuseMode"]])
    return lane


def classify(r):
    for key in FIELDS:
        require(key in r)
    require(isinstance(r["use"], list) and all(isinstance(t, str) for t in r["use"]))
    flags = ("methodOnly", "artworkDirect", "defaultPick", "seriesDefault")
    require(all(type(r[k]) is bool for k in flags))
    require(all(isinstance(r[k], str) for k in FIELDS if k not in (*flags, "use")))
    require(r["reuseMode"] and r["rights"] and r["ownerScope"])
    status = r["status"]
    if r["methodOnly"]:
        require(status == "改后可用" and r["methodKeep"].strip() and r["redesign"].strip()
                and not r["artworkDirect"] and not r["defaultPick"] and not r["seriesDefault"])
        return "method"
    if r["artworkDirect"]:
        require(status == "直接可用" and r["role"] != "角色参考" and r["type"] not in {"动漫角色", "动漫小宇"}
                and r["kind"] != "audio" and r["id"] == r["mediaId"])
        require(not r["seriesDefault"] or (r["type"] == "背景" and r["defaultPick"]))
        return "direct"
    require(not r["defaultPick"] and not r["seriesDefault"])
    if status == "直接可用":
        require(r["role"] == "角色参考")
        return "reference"
    return {"待核": "pending", "建议舍弃": "discard", "改后可用": "adapt"}[status]


def path_tag(pair):
    return hashlib.sha256((pair["path"] + "\0" + pair["mediaPath"]).encode()).hexdigest()


def verify(config, scope, row):
    """Only exact pre-approved pairs, never follow paths supplied by a search result."""
    pair = scope["items"][row["id"]]
    require(path_tag(pair) == row["pathTag"] and pair["mediaId"] == row["mediaId"] and pair["sha256"] == row["sha256"]
            and pair["mediaSha256"] == row["mediaSha256"])
    for gate in pair["gates"]:
        require(mapped(config, gate) == Path(scope["anchors"][gate]))
    source, media = Path(pair["path"]), Path(pair["mediaPath"])
    if row["seriesDefault"]:
        require(source == mapped(config, "seriesBackground"))
    require(media.suffix.lower() in MEDIA[row["kind"]])
    require(source == media or source.suffix.lower() in {".jsx", ".tsx", ".html"})
    for path, expected in {(source, pair["sha256"]), (media, pair["mediaSha256"])}:
        check_local(path)
        require(not path.is_relative_to(BASE.parent) and path.is_file())
        digest = hashlib.sha256()
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
        require(digest.hexdigest() == expected)
    return pair


def update(mapping, reviewed):
    """Merge reviewed rows by ID. No discovery, new permissions or automatic relabelling."""
    config, index, scope = library(mapping)
    records = read_json(index) if index.exists() else {}
    batch = read_json(reviewed)
    require(isinstance(records, dict) and isinstance(batch, list) and batch)
    changed, seen = 0, set()
    for raw in batch:
        key = raw["id"]
        require(key not in seen)
        seen.add(key)
        pair = scope["items"][key]
        require(raw["path"] == pair["path"] and raw["mediaPath"] == pair["mediaPath"])
        row = {k: raw[k] for k in FIELDS + OPTIONAL if k in raw}
        row["mediaSha256"] = pair["mediaSha256"]
        row["pathTag"] = path_tag(raw)
        category(row)
        verify(config, scope, row)
        if records.get(key) != row:
            records[key] = row
            changed += 1
    if changed:
        with tempfile.NamedTemporaryFile(dir=index.parent, delete=False) as out:
            temp = Path(out.name)
        try:
            temp.write_text(json.dumps(records, ensure_ascii=False, allow_nan=False, indent=1), encoding="utf-8")
            temp.replace(index)
        finally:
            temp.unlink(missing_ok=True)
    return {"verified": len(seen), "changed": changed, "indexed": len(records)}


def grams(text):
    return {part for word in re.findall(r"[\u3400-\u9fff]+|[a-z0-9]+", text.lower())
            for part in ([word] if word.isascii() else [word[i:i+2] for i in range(len(word)-1)])
            if part not in {"一个", "观众", "画面", "需要", "可以", "怎么", "如何", "素材", "一下", "只要"}}


# Match the action in the request to the intended use, never to discarded props.
RELATIONS = {
    "多项中找目标": r"检索|寻找|寻回|翻出|翻.{0,16}找|搜寻|查找|筛[出到选]|找[到回]|找出一|"
                    r"(?:一[堆摞叠排批]|海量|多[个项张份]|[几数][十百千万]|逐[页张条]|扫过)"
                    r".{0,24}(?:找|定位|搜索|挑出|捞出|选一|选中|锁定|停在)",
    "连锁因果": r"连锁|链式|连环|接连|一环扣一环|连带|"
                r"(?:触发|引发|带动|推[倒动]|[按点推]一[下次]|一[按动点键])"
                r".{0,20}(?:后续|连[着续]|接着|一串|依次|逐[步级]|下一|联动|后面)",
    "共用总量扣减": r"^(?=.*(?:共用|共享|同一|总量|总额|一[笔份]预算))(?=.*(?:扣|开销|消耗|花费|花掉|支出|耗用))",
    "多路汇合": r"汇[入合成聚]|合并|归拢|拼[成到]|合[为到]一|收拢|归入一个",
    "并行分工": r"并行|并发|分头|各[做跑干]|同时[做跑干开进工装运]",
}


def relations(text):
    compact = re.sub(r"\s+", "", text)
    return {label for label, pattern in RELATIONS.items() if re.search(pattern, compact)}


def shared_actions(r, wanted):
    if not wanted or (r["kind"] != "video" and not r["methodOnly"]):
        return set()
    return wanted & relations(" ".join([*r["use"], r["methodKeep"]]))


def score(r, query, terms, actions):
    if query == r["id"]:
        return 10000
    # Avoid matching negative restrictions or obsolete styling as positive use cases.
    main = " ".join([r["title"], r["type"], *r["use"], r["methodKeep"]]).lower()
    if r["artworkDirect"] and r["limit"].startswith("限"):
        main += " " + re.split("[。，]", r["limit"])[0]
    # Eligibility follows the reviewed item flags, independent of the creator's palette.
    ids = set(re.findall(r"\b[a-z]+\d+\b", query, flags=re.ASCII))
    if ids and not ids.intersection(grams(main)):
        return 0
    detail = r["redesign"] if r["methodOnly"] else r["action"]
    hits = terms & grams(main)
    if not hits and not actions:
        return 0
    support = terms & grams(detail + " " + r["reason"])
    # A stray bigram is weak evidence in a sentence. Short lookup terms still work.
    if not actions and not ids and len(hits | support) < min(3, 1 + len(terms) // 5):
        return 0
    return (30 * len(actions) + 20 * (query in main) + 5 * len(hits) + 2 * len(support)
            + len(terms & grams(r["title"])) + int(r["defaultPick"]))


def search(config, index, scope, question, mode, kind, read):
    records = read_json(index)
    query = question.strip().lower()
    terms = grams(query)
    wanted = relations(query)
    if not kind:
        kind = next((k for k in ("音效", "配乐", "标志", "动漫角色", "动漫小宇") if k in query), None)
    ranked = []
    for key, row in records.items():
        require(key == row["id"])
        lane = category(row)
        if kind and row["type"] != kind:
            continue
        if mode and mode != lane:
            continue
        if not mode and (lane in ("pending", "discard") or lane == "direct" and not row["defaultPick"]):
            continue
        actions = shared_actions(row, wanted)
        value = score(row, query, terms, actions)
        if value:
            ranked.append((value, lane, row, actions))
    result, skipped = [], 0
    ranked.sort(key=lambda item: -item[0])
    for value, lane, row, actions in ranked[:3]:
        if value * 2 < ranked[0][0]:
            break
        try:
            pair = verify(config, scope, row)
        except INVALID:
            skipped += 1
            continue
        keys = """id title group type role use status reuseMode methodOnly artworkDirect methodKeep
                  redesign defaultPick seriesDefault ownerScope action limit rights kind sync""".split()
        item = {k: row[k] for k in keys if k in row and row[k] != ""}
        item["mode"] = lane
        if actions:
            item["actionMatch"] = sorted(actions)
            item["matchScope"] = "仅作动作类比。原件分级不代表本镜可照搬，具体对象、操作和结果须看本期实物。"
        if read == len(result) + 1:
            item.update({k: row[k] for k in OPTIONAL + ["reason", "cue", "library"] if k in row})
            item.update({k: pair[k] for k in ("path", "mediaPath", "sha256", "mediaSha256")})
        result.append(item)
    state = "candidate" if result else ("unverified" if skipped else "no_match")
    response = {"state": state, "items": result,
                "note": "仅核原件与预览媒体哈希。未看听、未核使用权，不代表本人认可或已经采用。" if result else FALLBACK}
    if result and mode in ("pending", "discard"):
        response["state"] = "review_only"
        response["note"] = "仅供核查，不推荐、不采用。" + response["note"]
    if skipped:
        response["unverified"] = skipped
        response["warning"] = "有命中项未入范围、映射缺失或文件已变，已跳过。"
    if read and read > len(result):
        response["read"] = "指定项不可用"
    return response


def lookup(mapping, question, mode=None, kind=None, read=None):
    try:
        return search(*library(mapping), question, mode, kind, read)
    except INVALID:
        return {"state": "unavailable", "items": [], "note": "映射、范围或索引不可用。" + FALLBACK}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="仅维护已批准的本地选片索引，查询用 pull.py assets")
    parser.add_argument("--map", type=Path, required=True)
    parser.add_argument("--update", type=Path, required=True)
    args = parser.parse_args()
    try:
        print(update(args.map, args.update))
    except INVALID:
        parser.error("未写入。请核对本地映射、逐件范围、正式字段和原件指纹。")
