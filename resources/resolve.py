"""Resolve explicitly selected local read-only inputs. Never loads their contents."""
import argparse
import json
from pathlib import Path
import sys

BASE = Path(__file__).resolve().parent
CATALOG = json.loads((BASE / "catalog.json").read_text(encoding="utf-8"))

def resolve(mapping, key):
    folder, leaf, kind = CATALOG[key]
    roots = mapping.get("roots", {})
    overrides = mapping.get("entries", {})
    value = overrides.get(key, roots.get(folder))
    if not isinstance(value, str) or not value.strip():
        raise ValueError("not configured")
    root = Path(value)
    if not root.is_absolute() or str(root).startswith(("//", "\\\\")):
        raise ValueError("use a local absolute path")
    root = root.resolve(strict=True)
    item = root if key in overrides else (root / leaf).resolve(strict=True)
    if not item.is_relative_to(root) or item.is_relative_to(BASE.parent):
        raise ValueError("outside source boundary")
    if kind == "file" and not item.is_file() or kind == "dir" and not item.is_dir():
        raise ValueError("wrong source type")
    return item

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--map", type=Path, required=True)
    p.add_argument("--check", action="store_true", help="omit private paths")
    p.add_argument("keys", nargs="+", choices=sorted(CATALOG))
    args = p.parse_args()
    config = args.map.resolve(strict=True)
    if config.is_relative_to(BASE.parent):
        p.error("keep personal mappings outside the kit")
    data = json.loads(config.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict) or not all(isinstance(data.get(k, {}),dict) for k in ("roots","entries")):
        p.error("expected roots and/or entries objects")
    missing = False
    for key in args.keys:
        try:
            target = resolve(data, key)
        except (ValueError, OSError, RuntimeError):
            print(key, "unavailable", file=sys.stderr)
            missing = True
        else:
            print(key, "ok" if args.check else target)
    return int(missing)

if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, RuntimeError):
        sys.exit("Invalid or unreadable mapping")
