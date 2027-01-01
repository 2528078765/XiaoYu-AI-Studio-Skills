"""Local Markdown locator. Return month and line locators, never paths or excerpts."""
import argparse
from datetime import date
import json
import os
from pathlib import Path
import re
import stat
import unicodedata

KIT = Path(__file__).resolve().parents[1]
TASKS = {"topic", "draft", "edit", "review", "retro"}
LIMIT = 3
ERRORS = (OSError, ValueError, RuntimeError)


def local_file(value, suffix):
    """Check the exact path, without searching directories or following links."""
    if not isinstance(value, str) or not value or value.startswith(("//", "\\")):
        raise ValueError
    path = Path(value)
    if (not path.is_absolute() or path.suffix.lower() != suffix
            or path.is_relative_to(KIT) or ".." in path.parts
            or path.name.casefold() == "skill.md"):
        raise ValueError
    current = Path(path.anchor)
    for part in path.parts[1:]:
        if ":" in part or part.endswith((" ", ".")):
            raise ValueError
        if os.name == "nt" and (os.path.isreserved(part) if hasattr(os.path, "isreserved")
                                 else Path(part).is_reserved()):
            raise ValueError
        current /= part
        info = current.lstat()
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ValueError
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ValueError
    target = path.resolve(strict=True)
    if target.is_relative_to(KIT) or target.name.casefold() == "skill.md":
        raise ValueError
    if suffix == ".md":
        # Only probe marker metadata. A project mapping is configuration, not a source.
        for folder in target.parents:
            if folder == folder.parent:
                break
            try:
                (folder / "SKILL.md").lstat()
            except FileNotFoundError:
                continue
            raise ValueError("skill contents are not sources")
    return target


def lines(value, suffix=".md"):
    path = local_file(value, suffix)
    before = path.stat(follow_symlinks=False)
    with path.open(encoding="utf-8-sig") as stream:
        if not os.path.samestat(before, os.fstat(stream.fileno())):
            raise ValueError
        yield from stream


def normal(text):
    return "".join(unicodedata.normalize("NFKC", text).casefold().split())


MONTH = r"[0-9]{4}-(?:0[1-9]|1[0-2])"
IDENT = r"[A-Za-z0-9][A-Za-z0-9_-]{0,119}"
MONTH_ROW = re.compile(
    rf"\|\s*({MONTH})\s*\|\s*\[[^]\n]+\]\(\1/([^/\\()]+)\)\s*\|\s*<!--\s*month\s+\1\s*-->")
REFERENCE = re.compile(rf"\[({IDENT})\]\(([^()]+)#\1\)")
STAMP = re.compile(rf"({MONTH})\s*(?:<br\s*/?>|\s+)\s*([A-Za-z]+-[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*)", re.I)
QUOTE = re.compile(r"(?:「([^」]+)」|“([^”]+)”)")
COMMENTARY = re.compile(r"解读|解释|归纳|整理者|他人|对方|推测|总结|分析|旁白|建议|标题|交叉引用")
QUOTE_LABEL = re.compile(r"短引|原话|引文|原句|摘录|原文|本人说法|本人表达|我的表达")


def markdown(value, *, table=False):
    """Ignore front matter and code examples, preserving physical line numbers."""
    yaml = comment = False
    fence = None
    for number, raw in enumerate(lines(value), 1):
        text = raw.strip()
        if number == 1 and text == "---":
            yaml = True
            continue
        if yaml:
            if text in {"---", "..."}:
                yaml = False
            continue
        prefix = re.match(r"^(?:>\s*)*", text).group()
        depth = prefix.count(">")
        text = text[len(prefix):]
        if fence and depth < fence[1]:
            fence = None
        if fence:
            marker, opening_depth = fence
            if depth == opening_depth and text.startswith(marker) and not text.strip(marker[0]):
                fence = None
        elif comment:
            comment = "-->" not in text
        elif text.startswith("<!--"):
            comment = "-->" not in text
        elif opening := re.match(r"`{3,}|~{3,}", text):
            fence = (opening.group(), depth)
        elif table:
            yield number, text, depth
        else:
            yield number, text


def cells(text):
    if not text.startswith("|"):
        return []
    return [part.strip() for part in re.split(r"(?<!\\)\|", text[1:].removesuffix("|"))]


def result(numbers):
    if not numbers:
        return {"status": "no_match"}
    return {"status": "candidate", "lines": numbers[:LIMIT], "more": len(numbers) > LIMIT}


UNATTRIBUTED = re.compile(r"无署名|未署名|未标注|无标注|待辨|归属不明|作者未核")
SPEAKER = re.compile(r"^(?:署名|作者|说话人|归属|发言人)$")


def situations(value, words):
    found, seen = [], set()
    context_only = False
    previous, headers, cols = [], [], []
    last, level = 0, 0
    for number, text, depth in markdown(value, table=True):
        # Gaps include hidden comments and fenced code. Quoting creates a new block.
        if number != last + 1 or depth != level:
            previous, headers, cols = [], [], []
        last, level = number, depth
        row = cells(text)
        if not row:
            if re.match(r"^#{1,6}\s|^<summary>", text, re.I) and any(w in normal(text) for w in words):
                context_only = True
            previous, headers, cols = [], [], []
            continue
        if all(re.fullmatch(r":?-+:?", col) for col in row):
            # Only the adjacent header/separator pair can establish column roles.
            headers = previous if len(previous) == len(row) else []
            if any(STAMP.fullmatch(col.strip("*` ")) or QUOTE.fullmatch(col) for col in headers):
                headers = []
            cols = [i for i, title in enumerate(headers)
                    if QUOTE_LABEL.search(title) and not COMMENTARY.search(title)
                    and not UNATTRIBUTED.search(title)]
            previous = []
            continue
        previous = row
        if not cols or len(row) != len(headers):
            continue
        stamps = [(i, m) for i, col in enumerate(row)
                  if (m := STAMP.fullmatch(col.strip("*` ")))]
        if len(stamps) != 1:
            continue
        pos, stamp = stamps[0]
        if pos in cols or stamp[1].startswith("0000"):
            continue
        if any(UNATTRIBUTED.search(col) or
               (SPEAKER.fullmatch(headers[i]) and col not in {"本人", "我", "小宇"})
               for i, col in enumerate(row) if i not in cols):
            continue
        if any(w in normal(col) for j, col in enumerate(row) if j != pos and j not in cols
               and "[" not in col for w in words):
            context_only = True
        for i in cols:
            match = QUOTE.fullmatch(row[i].strip("*` "))
            if not match:
                continue
            quote = normal(match[1] or match[2]).replace("〔略〕", "\n")
            key = (stamp[1], stamp[2], quote)
            if key not in seen and any(word in quote for word in words):
                found.append(number)
                seen.add(key)
                if len(found) > LIMIT:
                    return result(found)
                break
    if context_only and not found:
        return {"status": "no_match", "context_only": True}
    return result(found)


def reference(row, month):
    """A date cell, link label, relative target and anchor must all agree."""
    if len(row) < 5 or row[1][:7] != month:
        return None
    day = row[1]
    try:
        if date.fromisoformat(day).isoformat() != day:
            return None
    except ValueError:
        return None
    link = REFERENCE.fullmatch(row[4])
    if not link or link[2] != f"../{month}/{day}.md":
        return None
    return day, link[1]


def day_anchor(value, record):
    token = re.escape(record)
    anchor = re.compile(
        rf"""<a\s+(?:id|name)\s*=\s*["']{token}["']\s*>\s*</a>"""
        rf"|(?:^|\s)(?:\^{token}|\{{#{token}\}})\s*$|^#{{1,6}}\s+{token}(?:\s|$)")
    positions = [n for n, line in markdown(value) if anchor.search(line)]
    if len(positions) > 1:
        return {"status": "unverified"}
    return result(positions)


def statements(entries, words, day, record, month):
    index = local_file(entries.get("statements"), ".md")
    nav = entries.get("navigation")
    if (not isinstance(nav, str) or not nav.endswith(".md") or Path(nav).name != nav
            or any(c in nav for c in "/\\:")):
        raise ValueError
    months = {}
    for n, line in markdown(str(index)):
        match = MONTH_ROW.fullmatch(line)
        if match and match[2] == nav and not match[1].startswith("0000"):
            months.setdefault(match[1], n)
    wanted = day[:7] if day else month
    selected = [m for m in sorted(months, reverse=True) if not wanted or m == wanted]
    locations, seen = [], set()
    missing = 0
    for m in selected:
        # Construct paths exclusively from the configured basename and a validated month.
        try:
            for n, line in markdown(str(index.parent / m / nav)):
                row = cells(line)
                ref = reference(row, m)
                if not ref or ref in seen:
                    continue
                if day:
                    if ref != (day, record):
                        continue
                elif not any(word in normal(col) for col in row[:4] + row[5:]
                             if "[" not in col for word in words):
                    continue
                seen.add(ref)
                locations.append((m, n))
                if day or len(locations) > LIMIT:
                    break
        except ERRORS:
            missing += 1
        if len(locations) > LIMIT:
            break
    nav_hits = result([n for _, n in locations])
    if locations:
        nav_hits["months"] = [m for m, _ in locations[:LIMIT]]
    if missing:
        nav_hits["partial"] = True
        if not locations and missing == len(selected):
            nav_hits["status"] = "unavailable"
    if not months:
        nav_hits["status"] = "unavailable"
    matched_months = list(dict.fromkeys(m for m, _ in locations))
    response = {"index": result([months[m] for m in matched_months]), "navigation": nav_hits}
    if day:
        response["day"] = {"status": "unverified"}
        if locations:
            try:
                response["day"] = day_anchor(str(index.parent / wanted / (day + ".md")), record)
            except ERRORS:
                response["day"] = {"status": "unavailable"}
    return response


def locate(entries, source, terms, day=None, record=None, month=None):
    response = {}
    if source in {"both", "situations"} and not day and not month:
        try:
            response["situations"] = situations(entries.get("situations"), terms)
        except ERRORS:
            response["situations"] = {"status": "unavailable"}
    if source in {"both", "statements"}:
        try:
            response.update(statements(entries, terms, day, record, month))
        except ERRORS:
            response["statements"] = {"status": "unavailable"}
    return response


def query(mapping, *, owner_direct=False, task=None, restricted=False,
          source="both", terms=(), day=None, record=None, month=None):
    # Caller must verify session identity and permissions before invoking.
    if owner_direct is not True or restricted or task not in TASKS:
        return {"status": "blocked"}
    words = {normal(t) for t in terms if t.strip()}
    if (source not in {"both", "statements", "situations"}
            or bool(day) != bool(record) or bool(words) == bool(day)
            or (day and (source == "situations" or not normal(record)))
            or (month is not None and (day or source == "situations" or not re.fullmatch(MONTH, month)
                                       or month.startswith("0000")))
            or len(words) > 4 or any(len(w) > 80 for w in words)):
        return {"status": "invalid"}
    if day:
        try:
            if date.fromisoformat(day).isoformat() != day or not re.fullmatch(IDENT, record):
                return {"status": "invalid"}
        except ValueError:
            return {"status": "invalid"}
    try:
        cfg = json.loads("".join(lines(os.path.abspath(mapping), ".json")))
        entries = cfg.get("personal") if isinstance(cfg, dict) else None
        return locate(entries if isinstance(entries, dict) else {}, source, words, day, record, month)
    except ERRORS:
        return {"status": "unavailable"}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--map", dest="mapping", required=True)
    parser.add_argument("--owner-direct", action="store_true")
    parser.add_argument("--restricted", action="store_true")
    parser.add_argument("--task")
    parser.add_argument("--source", default="both")
    parser.add_argument("--term", dest="terms", action="append", default=[])
    parser.add_argument("--month")
    parser.add_argument("--day")
    parser.add_argument("--record")
    print(json.dumps(query(**vars(parser.parse_args())), ensure_ascii=False))
