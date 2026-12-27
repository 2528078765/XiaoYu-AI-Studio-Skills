"""Read-only preview and captions fingerprint. Not an approval."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

def fingerprint(path):
    if not path.is_file() or not path.stat().st_size:
        raise ValueError("missing or empty input")
    before = path.stat()
    with path.open("rb") as stream:
        value = hashlib.file_digest(stream, "sha256").hexdigest()
    after = path.stat()
    if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
        raise ValueError("file changed during read")
    return value

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("preview", type=Path)
    p.add_argument("srt", type=Path)
    p.add_argument("--version", required=True)
    p.add_argument("--compare", type=Path)
    a = p.parse_args()
    if not a.version.strip() or a.srt.suffix.lower() != ".srt" or a.preview.resolve() == a.srt.resolve():
        p.error("need distinct files, SRT and a non-empty version")
    record = dict(version=a.version, preview=fingerprint(a.preview), captions=fingerprint(a.srt))
    if a.compare and record != json.loads(a.compare.read_text(encoding="utf-8-sig")):
        sys.exit("Version or file mismatch")
    print(json.dumps(record))

if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError):
        sys.exit("Check the source files and comparison record.")
