#!/usr/bin/env python3
"""Pull coordinates out of a Google Photos Takeout — without unpacking a photo.

Takeout ships one JSON sidecar per item, `<file>.supplemental-metadata.json`,
holding `photoTakenTime` and `geoData`. That is all this project needs, so the
script reads the sidecars straight out of the zip archives and never writes an
image to disk. The output is a CSV of three columns: when, where.

    python3 photos.py ../../../takeout-*.zip
    python3 photos.py --out raw/photo-points.csv /path/to/takeout/

Identical archives (Google hands out duplicate parts) are detected by content
hash and read once. Items whose coordinates are missing or exactly 0,0 — the
sentinel Google writes when it has no location — are counted and dropped.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import json
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEFAULT_OUT = HERE / "raw" / "photo-points.csv"

# Google writes 0,0 when it has no fix. Treating it as a real place would put a
# cluster in the Gulf of Guinea.
NULL_ISLAND = (0.0, 0.0)


def archive_id(path: Path, probe_bytes: int = 8 << 20) -> str:
    """Cheap identity for a multi-GB archive: size plus a hash of its head."""
    h = hashlib.sha256()
    h.update(str(path.stat().st_size).encode())
    with path.open("rb") as fh:
        h.update(fh.read(probe_bytes))
    return h.hexdigest()


def sidecars(paths: list[Path]):
    """Yield (name, parsed json) for every metadata sidecar, zips included."""
    seen: set[str] = set()
    for path in paths:
        if path.is_dir():
            for f in sorted(path.rglob("*.json")):
                yield f.name, _load(f.read_bytes(), f.name)
            continue
        if path.suffix.lower() != ".zip":
            continue
        ident = archive_id(path)
        if ident in seen:
            print(f"  {path.name}: duplicate of an archive already read, skipped")
            continue
        seen.add(ident)
        n = 0
        with zipfile.ZipFile(path) as zf:
            for info in zf.infolist():
                if info.is_dir() or not info.filename.lower().endswith(".json"):
                    continue
                n += 1
                yield info.filename, _load(zf.read(info), info.filename)
        print(f"  {path.name}: {n} sidecars")


def _load(blob: bytes, where: str):
    try:
        return json.loads(blob.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        print(f"  ! unreadable: {where}", file=sys.stderr)
        return None


def coords(doc) -> tuple[float, float] | None:
    """geoData is the authoritative field; geoDataExif is the camera's own."""
    for key in ("geoData", "geoDataExif"):
        geo = doc.get(key) or {}
        lat, lng = geo.get("latitude"), geo.get("longitude")
        if lat is None or lng is None:
            continue
        lat, lng = float(lat), float(lng)
        if (lat, lng) == NULL_ISLAND:
            continue
        if -90 <= lat <= 90 and -180 <= lng <= 180:
            return lat, lng
    return None


def taken(doc) -> dt.datetime | None:
    stamp = (doc.get("photoTakenTime") or {}).get("timestamp")
    if not stamp:
        return None
    try:
        return dt.datetime.fromtimestamp(int(stamp), dt.timezone.utc)
    except (TypeError, ValueError, OSError):
        return None


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("sources", nargs="+", type=Path,
                    help="Takeout .zip archives, or a folder of sidecars")
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = ap.parse_args()

    missing = [p for p in args.sources if not p.exists()]
    if missing:
        for p in missing:
            print(f"  ! not found: {p}", file=sys.stderr)
        return 1

    rows: list[tuple[str, float, float]] = []
    total = no_time = no_geo = 0
    for name, doc in sidecars(args.sources):
        if not isinstance(doc, dict) or "photoTakenTime" not in doc:
            continue          # album metadata.json, print-order files, etc.
        total += 1
        when = taken(doc)
        if when is None:
            no_time += 1
            continue
        here = coords(doc)
        if here is None:
            no_geo += 1
            continue
        rows.append((when.isoformat(timespec="minutes"), round(here[0], 5), round(here[1], 5)))

    rows.sort()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["t", "lat", "lng"])
        w.writerows(rows)

    print(f"\n  items with a capture time : {total}")
    print(f"  no usable timestamp       : {no_time}")
    print(f"  no location at all        : {no_geo}")
    print(f"  coordinates written       : {len(rows)}")
    if rows:
        print(f"  span                      : {rows[0][0][:10]} -> {rows[-1][0][:10]}")
    print(f"  -> {args.out}")
    print("\n  No image or video was extracted; only these three columns were kept.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
