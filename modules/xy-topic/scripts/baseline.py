"""Compare one anonymized candidate with comparable historical plays. No I/O except stdin/stdout."""
import argparse
import json
from statistics import median
import sys

KEYS = ("platform", "author", "format", "topic", "hours")

def valid_count(n):
    return type(n) is int and n >= 0

def compare(candidate, history):
    if not isinstance(candidate, dict) or not isinstance(history, list):
        raise ValueError("candidate must be an object and history an array")
    if not all(isinstance(candidate.get(k), str) and candidate[k].strip()
               for k in (*KEYS[:-1], "id")) or not valid_count(candidate.get("hours")) or not candidate["hours"]:
        raise ValueError("need comparable metadata, id and positive whole hours")
    groups = {}
    for row in history:
        if not isinstance(row, dict) or not all(row.get(k) == candidate[k] for k in KEYS):
            continue
        key = row.get("id")
        if not isinstance(key, str) or not key.strip() or key == candidate["id"]:
            continue
        if valid_count(row.get("hours")) and valid_count(row.get("views")):
            groups.setdefault(key, set()).add(row["views"])
    values = [next(iter(g)) for g in groups.values() if len(g) == 1]
    base = median(values) if values else None
    views = candidate.get("views")
    return dict(n=len(values), conflicts=len(groups)-len(values), hours=candidate["hours"],
                median=base, views=views if valid_count(views) else None,
                lift=views/base if base and valid_count(views) else None)

if __name__ == "__main__":
    try:
        argparse.ArgumentParser(description=__doc__).parse_args()
        data = json.load(sys.stdin)
        print(json.dumps(compare(data["candidate"], data["history"]), allow_nan=False))
    except (KeyError, TypeError, ValueError, OverflowError):
        sys.exit("Invalid comparison data. Check metadata and observation window.")
