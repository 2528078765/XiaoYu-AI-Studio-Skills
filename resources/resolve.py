"""Resolve explicitly selected local read-only inputs. Never loads their contents."""
import argparse
import json
from pathlib import Path
import sys

BASE = Path(__file__).resolve().parent
CATALOG = json.loads((BASE / "catalog.json").read_text(encoding="utf-8"))

def checked_source(path, within=None):
    home = Path.home()
    if path == path.parent or path == home or path.name.casefold() == "skill.md":
        raise ValueError("outside source boundary")
    target = path.resolve(strict=True)
    home = home.resolve()
    if (target == target.parent or target == home or target.is_relative_to(BASE.parent)
            or target.name.casefold() == "skill.md"
            or (within is not None and not target.is_relative_to(within))):
        raise ValueError("outside source boundary")
    # Probe one known marker per ancestor. Never list a directory.
    folder = target if target.is_dir() else target.parent
    while folder != folder.parent and not home.is_relative_to(folder):
        if (folder / "SKILL.md").is_file():
            raise ValueError("skill contents are not sources")
        folder = folder.parent
    return target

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
    root = checked_source(root)
    item = root if key in overrides or leaf == "." else checked_source(root / leaf, root)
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
