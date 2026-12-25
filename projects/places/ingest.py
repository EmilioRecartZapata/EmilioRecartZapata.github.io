#!/usr/bin/env python3
"""
Turn Google location exports into places.json for the Places project page.

Reads whatever it finds in raw/ and writes places.json:

    raw/Timeline.json       Timeline export made on the phone  (the good one)
    raw/Takeout/...         Google Takeout folder (Reviews, Saved Places)
    raw/*.zip               the same, still zipped
    raw/Records.json        legacy Takeout location history

Usage:
    python3 ingest.py                  # read raw/, write places.json
    python3 ingest.py --stats          # also print a summary
    python3 ingest.py --classify       # ask OpenStreetMap what each place is
                                       # (Overpass for the POI, Nominatim for the city)

Privacy: visits Google marks Home or Work, names in exclude.txt, and anything
inside a circle in redact.csv are dropped before writing. No street addresses
reach places.json — only a place name, a city and a type.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import math
import re
import sys
import time
import urllib.parse
import urllib.request
import zipfile
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
RAW = HERE / "raw"
OUT = HERE / "places.json"
TYPES_CSV = HERE / "types.csv"
EXCLUDE_TXT = HERE / "exclude.txt"
REDACT_CSV = HERE / "redact.csv"
CACHE = HERE / ".osm-cache.json"
PHOTO_CSV = RAW / "photo-points.csv"

UA = "places-map/1.0 (personal static site build script)"

# ── Taxonomy ──────────────────────────────────────────────────────────────
GROUPS = {
    "restaurant": "Food & drink", "cafe": "Food & drink", "bar": "Food & drink",
    "bakery": "Food & drink",
    "theatre": "Culture", "museum": "Culture", "cinema": "Culture",
    "gallery": "Culture", "library": "Culture", "music": "Culture",
    "park": "Outdoors", "beach": "Outdoors", "trail": "Outdoors",
    "viewpoint": "Outdoors", "sport": "Outdoors",
    "plaza": "Civic", "monument": "Civic", "government": "Civic",
    "university": "Academic", "lab": "Academic", "school": "Academic",
    "airport": "Travel", "station": "Travel", "hotel": "Travel",
    "shop": "Everyday", "market": "Everyday", "gym": "Everyday",
    "clinic": "Everyday", "bank": "Everyday", "fuel": "Everyday",
    "other": "Unclassified",
}

# OSM tag value -> our kind. Checked in this key order, so a cafe inside a
# shopping centre resolves to "cafe" rather than "market".
OSM_KEYS = ("amenity", "leisure", "tourism", "historic", "natural", "shop",
            "aeroway", "railway", "public_transport", "office", "building")

OSM_TO_KIND = {
    # amenity
    "restaurant": "restaurant", "fast_food": "restaurant", "food_court": "restaurant",
    "ice_cream": "cafe", "cafe": "cafe", "bar": "bar", "pub": "bar",
    "biergarten": "bar", "nightclub": "music", "theatre": "theatre",
    "cinema": "cinema", "library": "library", "arts_centre": "gallery",
    "university": "university", "college": "university", "school": "school",
    "kindergarten": "school", "research_institute": "lab",
    "hospital": "clinic", "clinic": "clinic", "doctors": "clinic",
    "dentist": "clinic", "pharmacy": "clinic", "veterinary": "clinic",
    "bank": "bank", "atm": "bank", "bureau_de_change": "bank",
    "marketplace": "market", "fuel": "fuel", "charging_station": "fuel",
    "place_of_worship": "monument", "townhall": "government",
    "courthouse": "government", "police": "government", "post_office": "government",
    "embassy": "government", "community_centre": "civic", "bus_station": "station",
    "ferry_terminal": "station", "parking": "other",
    # leisure
    "park": "park", "garden": "park", "nature_reserve": "park",
    "dog_park": "park", "playground": "park", "fitness_centre": "gym",
    "sports_centre": "sport", "stadium": "sport", "pitch": "sport",
    "swimming_pool": "sport", "sports_hall": "sport", "track": "sport",
    "marina": "other",
    # tourism
    "museum": "museum", "gallery": "gallery", "artwork": "gallery",
    "attraction": "monument", "theme_park": "park", "zoo": "park",
    "viewpoint": "viewpoint", "hotel": "hotel", "hostel": "hotel",
    "guest_house": "hotel", "apartment": "hotel", "motel": "hotel",
    "picnic_site": "park",
    # historic
    "monument": "monument", "memorial": "monument", "castle": "monument",
    "ruins": "monument", "archaeological_site": "monument",
    # natural
    "beach": "beach", "peak": "viewpoint", "wood": "trail", "water": "outdoors",
    # aeroway / railway / public transport
    "aerodrome": "airport", "terminal": "airport", "station": "station",
    "halt": "station", "tram_stop": "station", "subway_entrance": "station",
    "stop_position": "station", "platform": "station",
    # shop (anything not listed falls back to "shop")
    "supermarket": "market", "convenience": "shop", "bakery": "bakery",
    "mall": "market", "department_store": "market", "greengrocer": "market",
    "butcher": "market", "books": "shop", "clothes": "shop",
}

# Name heuristics, used when there is a name but no OSM match. First match wins.
NAME_RULES: list[tuple[str, str]] = [
    (r"\b(aeropuerto|airport|preembarque)\b", "airport"),
    (r"\b(estaci[oó]n|station|metro|subte|terminal de buses)\b", "station"),
    (r"\b(teatro|theatre|theater|[oó]pera)\b", "theatre"),
    (r"\b(museo|museum)\b", "museum"),
    (r"\b(cine|cinema|cinepolis|hoyts)\b", "cinema"),
    (r"\b(biblioteca|library)\b", "library"),
    (r"\b(parque|park|jard[ií]n bot[aá]nico|reserva)\b", "park"),
    (r"\b(playa|beach|caleta)\b", "beach"),
    (r"\b(sendero|trail|cerro|volc[aá]n|mirador|cable car|telef[eé]rico)\b", "viewpoint"),
    (r"\b(plaza|square|alameda)\b", "plaza"),
    (r"\b(monumento|memorial|palacio|catedral|iglesia)\b", "monument"),
    (r"\b(universidad|university|facultad|campus)\b", "university"),
    (r"\b(laboratorio|laboratory|instituto|conicet|ifibyne)\b", "lab"),
    (r"\b(bar|restobar|cervecer[ií]a|brewery|pub|taproom|cantina)\b", "bar"),
    (r"\b(caf[eé]|cafe|coffee|tostadur[ií]a)\b", "cafe"),
    (r"\b(panader[ií]a|bakery|pasteler[ií]a)\b", "bakery"),
    (r"\b(restaurant|restaur[aá]|pizza|pizzer[ií]a|empanada|sushi|parrilla|cocina|delicias)\b", "restaurant"),
    (r"\b(hotel|hostal|hostel|caba[ñn]a)\b", "hotel"),
    (r"\b(mall|mercado|market|feria|supermercado|jumbo|l[ií]der)\b", "market"),
    (r"\b(gimnasio|gym|piscina|cancha|estadio)\b", "gym"),
    (r"\b(cl[ií]nica|hospital|consulta|centro m[eé]dico|farmacia)\b", "clinic"),
]

PRIVATE_SEMANTIC = {"home", "work", "type_home", "type_work"}

# Longest stay credited to one place. See finish().
CAP_HOURS = 8.0

# Sources that record where the phone physically was. Reviews and saved places
# are opinions about a place, not evidence of being there, so they never feed
# the time series or the trail.
TRACKED = ("timeline", "photo")
SOURCE_RANK = {"review": 0, "saved": 1, "photo": 2, "timeline": 3}

# Photos taken at one place inside this window are one visit, not many: a burst
# of fourteen shots of the same plate is a single sitting.
PHOTO_GAP_H = 2.0

# A photo says "I was here at 21:06", not "I stayed 40 minutes". The dwell of a
# photo session is the span from its first shot to its last, which understates
# a long sit and is honest about what the data can support.


# ── Small helpers ─────────────────────────────────────────────────────────
def norm_name(s) -> str:
    return re.sub(r"\s+", " ", str(s or "").strip())


def classify_name(name: str) -> str:
    hay = name.lower()
    for pattern, kind in NAME_RULES:
        if re.search(pattern, hay):
            return kind
    return "other"


def parse_latlng(value):
    """'geo:-33.4,-70.6', '-33.4°, -70.6°', {'latitudeE7':..}, [lng, lat]."""
    if value is None:
        return None
    if isinstance(value, str):
        nums = re.findall(r"-?\d+\.?\d*", value)
        if len(nums) >= 2:
            return float(nums[0]), float(nums[1])
        return None
    if isinstance(value, dict):
        if "latitudeE7" in value:
            return value["latitudeE7"] / 1e7, value["longitudeE7"] / 1e7
        if "latitude" in value:
            return float(value["latitude"]), float(value["longitude"])
        if "latLng" in value:
            return parse_latlng(value["latLng"])
        if "lat" in value:
            return float(value["lat"]), float(value["lon" if "lon" in value else "lng"])
    if isinstance(value, (list, tuple)) and len(value) >= 2:
        return float(value[1]), float(value[0])  # GeoJSON is lng, lat
    return None


def valid(lat, lng) -> bool:
    return (lat is not None and -90 <= lat <= 90 and -180 <= lng <= 180
            and not (abs(lat) < 1e-6 and abs(lng) < 1e-6))


def haversine_km(a, b) -> float:
    lat1, lng1, lat2, lng2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = (math.sin((lat2 - lat1) / 2) ** 2
         + math.cos(lat1) * math.cos(lat2) * math.sin((lng2 - lng1) / 2) ** 2)
    return 2 * 6371 * math.asin(math.sqrt(h))


def parse_time(s):
    if not s:
        return None
    try:
        return dt.datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except ValueError:
        return None


# ── Readers ───────────────────────────────────────────────────────────────
def read_geojson_places(path: Path, source: str) -> list[dict]:
    """Reviews.json / Saved Places.json — these do carry a name."""
    out = []
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        print(f"  ! {path.name}: {exc}", file=sys.stderr)
        return out
    for feat in doc.get("features", []):
        props = feat.get("properties", {}) or {}
        loc = props.get("location", {}) or {}
        name = norm_name(loc.get("name") or props.get("name"))
        coords = parse_latlng(feat.get("geometry", {}).get("coordinates"))
        if not name or not coords or not valid(*coords):
            continue
        # The date on a review is the day it was written, which can be months
        # after the visit and is sometimes years before the tracking starts.
        # Carrying it as a timestamp would stretch the window over empty air, so
        # these rows contribute a name and a coordinate and nothing else.
        out.append({
            "name": name, "lat": coords[0], "lng": coords[1],
            "country": loc.get("country_code") or "",
            "times": [], "stays": [],
            "minutes": 0.0, "source": source, "place_id": "",
        })
    return out


def _segments(doc):
    if isinstance(doc, list):
        return doc
    if isinstance(doc, dict):
        for key in ("semanticSegments", "timelineObjects", "locations"):
            if key in doc:
                return doc[key]
    return []


def read_timeline(path: Path) -> list[dict]:
    """Phone Timeline export, Android semanticSegments, or legacy formats."""
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        print(f"  ! {path.name}: {exc}", file=sys.stderr)
        return []

    out, skipped_private = [], 0
    for seg in _segments(doc):
        if not isinstance(seg, dict):
            continue
        visit, legacy = seg.get("visit"), seg.get("placeVisit")

        if visit:
            cand = visit.get("topCandidate", {}) or {}
            semantic = str(cand.get("semanticType") or "").lower()
            coords = parse_latlng(cand.get("placeLocation"))
            name = norm_name(cand.get("name"))
            # Google has shipped both spellings.
            place_id = cand.get("placeID") or cand.get("placeId") or ""
            start, end = parse_time(seg.get("startTime")), parse_time(seg.get("endTime"))
        elif legacy:
            loc = legacy.get("location", {}) or {}
            semantic = str(loc.get("semanticType") or legacy.get("placeVisitType") or "").lower()
            coords = parse_latlng(loc)
            name = norm_name(loc.get("name"))
            place_id = loc.get("placeId") or ""
            dur = legacy.get("duration", {}) or {}
            start, end = parse_time(dur.get("startTimestamp")), parse_time(dur.get("endTimestamp"))
        else:
            continue

        if not coords or not valid(*coords):
            continue
        if semantic.replace(" ", "_") in PRIVATE_SEMANTIC:
            skipped_private += 1
            continue

        minutes = (end - start).total_seconds() / 60 if (start and end) else 0.0
        out.append({
            "name": name, "lat": coords[0], "lng": coords[1], "country": "",
            "times": [start] if start else [], "stays": [max(0.0, minutes)],
            "minutes": max(0.0, minutes),
            "source": "timeline", "place_id": place_id,
        })

    if skipped_private:
        print(f"  {path.name}: {len(out)} visit(s); {skipped_private} marked Home/Work were dropped")
    return out


def read_photo_points(path: Path = PHOTO_CSV) -> list[dict]:
    """Coordinates harvested from a Google Photos Takeout by photos.py.

    Three columns in, one row per place out. Points are bucketed to ~110 m and
    each bucket's timestamps are split into sessions at PHOTO_GAP_H, so the
    visit count means visits rather than shutter presses.
    """
    if not path.exists():
        return []
    stamps: dict[tuple[float, float], list[dt.datetime]] = {}
    skipped = 0
    with path.open(encoding="utf-8") as fh:
        for rec in csv.DictReader(fh):
            when = parse_time(rec.get("t"))
            try:
                lat, lng = float(rec["lat"]), float(rec["lng"])
            except (KeyError, TypeError, ValueError):
                skipped += 1
                continue
            if when is None or not valid(lat, lng):
                skipped += 1
                continue
            stamps.setdefault((round(lat, 3), round(lng, 3)), []).append(when)

    rows = []
    sessions = 0
    for (lat, lng), times in stamps.items():
        times.sort()
        runs: list[list[dt.datetime]] = [[times[0]]]
        for prev, cur in zip(times, times[1:]):
            if (cur - prev).total_seconds() > PHOTO_GAP_H * 3600:
                runs.append([cur])
            else:
                runs[-1].append(cur)
        sessions += len(runs)
        starts = [run[0] for run in runs]
        stays = [(run[-1] - run[0]).total_seconds() / 60 for run in runs]
        rows.append({
            "name": "", "lat": lat, "lng": lng, "country": "",
            "times": starts, "stays": stays, "minutes": sum(stays),
            "source": "photo", "place_id": "", "photos": len(times),
        })
    note = f", {skipped} unusable row(s)" if skipped else ""
    print(f"  {path.name}: {sum(len(v) for v in stamps.values())} photo(s) "
          f"-> {sessions} session(s) at {len(rows)} spot(s){note}")
    return rows


def unzip_raw() -> None:
    for z in sorted(RAW.glob("*.zip")):
        target = RAW / z.stem
        if target.exists():
            continue
        # A Google Photos export is gigabytes of images this project does not
        # want. photos.py reads its sidecars out of the zip instead.
        if z.stat().st_size > 100 << 20:
            print(f"  skipping {z.name} ({z.stat().st_size >> 20} MB) — run photos.py on it")
            continue
        print(f"  unzipping {z.name}")
        target.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(z) as zf:
            zf.extractall(target)


def collect() -> list[dict]:
    rows: list[dict] = []
    if not RAW.exists():
        print(f"  ! {RAW} does not exist", file=sys.stderr)
        return rows
    unzip_raw()
    for path in sorted(RAW.rglob("*.json")):
        stem, parent = path.name.lower(), path.parent.name.lower()
        if stem == "reviews.json":
            rows += read_geojson_places(path, "review")
        elif stem == "saved places.json":
            rows += read_geojson_places(path, "saved")
        elif stem == "labeled places.json":
            pass  # home/work only
        elif (stem in {"timeline.json", "location-history.json", "records.json"}
              or "semantic location history" in str(path).lower()
              or (parent.startswith("20") and re.match(r"^\d{4}_[a-z]+\.json$", stem))):
            rows += read_timeline(path)
    rows += read_photo_points()
    return rows


# ── Merge & filter ────────────────────────────────────────────────────────
def load_overrides() -> dict[str, str]:
    if not TYPES_CSV.exists():
        return {}
    out = {}
    with TYPES_CSV.open(encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            if row.get("name"):
                out[row["name"].strip().lower()] = (row.get("kind") or "other").strip()
    return out


def load_exclusions() -> set[str]:
    if not EXCLUDE_TXT.exists():
        return set()
    return {ln.strip().lower() for ln in EXCLUDE_TXT.read_text(encoding="utf-8").splitlines()
            if ln.strip() and not ln.startswith("#")}


def load_redactions() -> list[tuple[float, float, float]]:
    if not REDACT_CSV.exists():
        return []
    out = []
    with REDACT_CSV.open(encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            try:
                out.append((float(row["lat"]), float(row["lng"]), float(row["radius_km"])))
            except (KeyError, TypeError, ValueError):
                continue
    return out


def merge(rows: list[dict]) -> list[dict]:
    """One entry per real-world place. Google's placeID when there is one,
    otherwise a ~110 m coordinate bucket."""
    buckets: dict = {}
    for row in rows:
        key = row.get("place_id") or (round(row["lat"], 3), round(row["lng"], 3))
        cur = buckets.get(key)
        if cur is None:
            buckets[key] = dict(row)
            continue
        cur["times"] += row["times"]
        cur["stays"] += row.get("stays", [])
        cur["minutes"] += row["minutes"]
        if SOURCE_RANK.get(row["source"], 0) > SOURCE_RANK.get(cur["source"], 0):
            cur["source"] = row["source"]
        cur["photos"] = cur.get("photos", 0) + row.get("photos", 0)
        if not cur.get("name") and row.get("name"):
            cur["name"] = row["name"]
        if not cur.get("country") and row.get("country"):
            cur["country"] = row["country"]
    return list(buckets.values())


def finish(rows: list[dict]) -> list[dict]:
    overrides, excluded, redactions = load_overrides(), load_exclusions(), load_redactions()
    out, dropped = [], 0
    for row in rows:
        key = (row.get("name") or "").strip().lower()
        if key and key in excluded:
            dropped += 1
            continue
        if any(haversine_km((row["lat"], row["lng"]), (lat, lng)) <= rad
               for lat, lng, rad in redactions):
            dropped += 1
            continue
        times = sorted(t for t in row["times"] if t)
        row["kind"] = (overrides.get(key) or row.get("kind")
                       or (classify_name(row["name"]) if row.get("name") else "other"))
        row["group"] = GROUPS.get(row["kind"], "Unclassified")
        stays = row.get("stays", [])
        row["visits"] = max(1, len(times))
        # A single stay is capped at CAP_HOURS: Google closes a visit only when
        # it next detects movement, so a phone left still overnight charges the
        # whole night to the nearest POI. Uncapped totals are not a measurement.
        row["hours"] = round(sum(min(m, CAP_HOURS * 60) for m in stays) / 60, 1)
        row["long"] = sum(1 for m in stays if m > CAP_HOURS * 60)
        row["first"] = times[0].date().isoformat() if times else ""
        row["last"] = times[-1].date().isoformat() if times else ""
        row["_times"] = times
        row["lat"], row["lng"] = round(row["lat"], 5), round(row["lng"], 5)
        out.append(row)
    if dropped:
        print(f"  {dropped} place(s) withheld by exclude.txt / redact.csv")
    out.sort(key=lambda r: (-r["visits"], -r["hours"]))
    return out


# ── OpenStreetMap lookup ──────────────────────────────────────────────────
def _cache_load() -> dict:
    if CACHE.exists():
        try:
            return json.loads(CACHE.read_text(encoding="utf-8"))
        except ValueError:
            pass
    return {}


def _cache_key(row) -> str:
    return f"{row['lat']:.5f},{row['lng']:.5f}"


def _post(url: str, data: str, timeout: int = 180):
    req = urllib.request.Request(url, data=data.encode("utf-8"),
                                 headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _get(url: str, timeout: int = 30):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def kind_from_tags(tags: dict) -> str | None:
    for key in OSM_KEYS:
        val = tags.get(key)
        if not val:
            continue
        if key == "shop":
            return OSM_TO_KIND.get(val, "shop")
        kind = OSM_TO_KIND.get(val)
        if kind:
            return kind
    return None


def lookup_pois(rows: list[dict], radius_m: int = 80, chunk: int = 20) -> None:
    """One Overpass call per chunk of places; results matched to the nearest
    point afterwards, because Overpass does not say which `around` matched."""
    cache = _cache_load()
    todo = [r for r in rows if _cache_key(r) not in cache]
    print(f"  Overpass: {len(todo)} place(s) to look up, {len(rows) - len(todo)} cached")

    for i in range(0, len(todo), chunk):
        batch = todo[i:i + chunk]
        clauses = "".join(
            f'nwr(around:{radius_m},{r["lat"]},{r["lng"]})["{k}"];'
            for r in batch for k in ("amenity", "leisure", "tourism", "historic", "shop", "aeroway")
        )
        query = f"[out:json][timeout:180];({clauses});out center tags;"
        try:
            doc = _post("https://overpass-api.de/api/interpreter", "data=" + urllib.parse.quote(query))
        except Exception as exc:  # noqa: BLE001
            print(f"    ! batch {i // chunk + 1}: {exc}", file=sys.stderr)
            time.sleep(8)
            continue

        elements = []
        for el in doc.get("elements", []):
            lat = el.get("lat") or (el.get("center") or {}).get("lat")
            lon = el.get("lon") or (el.get("center") or {}).get("lon")
            if lat is None:
                continue
            elements.append((float(lat), float(lon), el.get("tags", {}) or {}))

        for row in batch:
            here = (row["lat"], row["lng"])
            near = sorted(
                ((haversine_km(here, (lat, lon)) * 1000, tags) for lat, lon, tags in elements),
                key=lambda t: t[0],
            )
            best = None
            for dist, tags in near:
                if dist > radius_m:
                    break
                kind = kind_from_tags(tags)
                if not kind:
                    continue
                named = bool(tags.get("name"))
                # Prefer a named POI, then the closest one.
                score = (0 if named else 1, dist)
                if best is None or score < best[0]:
                    best = (score, kind, norm_name(tags.get("name")))
            cache[_cache_key(row)] = {"kind": best[1], "name": best[2]} if best else {}

        CACHE.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
        print(f"    batch {i // chunk + 1}/{math.ceil(len(todo) / chunk)} done")
        time.sleep(4)

    for row in rows:
        hit = cache.get(_cache_key(row)) or {}
        if hit.get("kind") and row["kind"] == "other":
            row["kind"] = hit["kind"]
            row["group"] = GROUPS.get(hit["kind"], "Unclassified")
        if hit.get("name") and not row.get("name"):
            row["name"] = hit["name"]


def lookup_cities(rows: list[dict], cluster_km: float = 12.0) -> None:
    """One Nominatim call per cluster of places, not per place."""
    clusters: list[list[dict]] = []
    for row in rows:
        for cl in clusters:
            if haversine_km((row["lat"], row["lng"]), (cl[0]["lat"], cl[0]["lng"])) <= cluster_km:
                cl.append(row)
                break
        else:
            clusters.append([row])

    print(f"  Nominatim: {len(clusters)} cluster(s) to name")
    for cl in clusters:
        head = cl[0]
        params = urllib.parse.urlencode({
            "format": "jsonv2", "lat": head["lat"], "lon": head["lng"],
            "zoom": 12, "addressdetails": 1,
        })
        try:
            doc = _get(f"https://nominatim.openstreetmap.org/reverse?{params}")
        except Exception as exc:  # noqa: BLE001
            print(f"    ! {exc}", file=sys.stderr)
            time.sleep(1.2)
            continue
        addr = doc.get("address", {}) or {}
        city = (addr.get("city") or addr.get("town") or addr.get("village")
                or addr.get("municipality") or addr.get("county") or "")
        country = (addr.get("country_code") or "").upper()
        for row in cl:
            row["city"] = row.get("city") or city
            row["country"] = row.get("country") or country
        time.sleep(1.2)


# ── Derived series ────────────────────────────────────────────────────────
def rhythm(rows: list[dict]) -> list[dict]:
    """Visits by weekday x hour — the 'when do I go out' panel."""
    grid = Counter()
    for row in rows:
        if row.get("source") not in TRACKED:
            continue
        for t in row["_times"]:
            grid[(t.weekday(), t.hour)] += 1
    return [{"dow": d, "hour": h, "n": n} for (d, h), n in sorted(grid.items())]


def track(rows: list[dict]) -> list[dict]:
    """Every tracked visit in the order it happened, for the animated trail."""
    steps = []
    for row in rows:
        if row.get("source") not in TRACKED:
            continue
        for t in row["_times"]:
            steps.append({
                "t": t.isoformat(timespec="minutes"),
                "lat": row["lat"], "lng": row["lng"],
                "kind": row["kind"], "name": row.get("name", ""),
                "city": row.get("city", ""),
            })
    steps.sort(key=lambda s: s["t"])
    return steps


def monthly(rows: list[dict]) -> list[dict]:
    months = Counter()
    for row in rows:
        if row.get("source") not in TRACKED:
            continue
        for t in row["_times"]:
            months[t.strftime("%Y-%m")] += 1
    return [{"month": m, "n": n} for m, n in sorted(months.items())]


# ── Main ──────────────────────────────────────────────────────────────────
def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--stats", action="store_true")
    ap.add_argument("--classify", action="store_true",
                    help="ask OpenStreetMap for the POI type and the city")
    args = ap.parse_args()

    print(f"reading {RAW}")
    rows = finish(merge(collect()))
    if not rows:
        print("nothing to write", file=sys.stderr)
        return 1

    if args.classify:
        lookup_pois(rows)
        lookup_cities(rows)

    # Anything still nameless is shown by what it is, never by an address.
    for row in rows:
        if not row.get("name"):
            row["name"] = ""
        row.setdefault("city", "")

    tracked = sorted(t for r in rows if r.get("source") in TRACKED for t in r["_times"])
    payload = {
        "generated": dt.date.today().isoformat(),
        "window": {
            "from": tracked[0].date().isoformat() if tracked else "",
            "to": tracked[-1].date().isoformat() if tracked else "",
        },
        "cap_hours": CAP_HOURS,
        "capped_visits": sum(r.get("long", 0) for r in rows),
        "tracked_places": sum(1 for r in rows if r.get("source") in TRACKED),
        "sources": {s: sum(1 for r in rows if r.get("source") == s)
                    for s in ("timeline", "photo", "review", "saved")},
        "photos": sum(r.get("photos", 0) for r in rows),
        "count": len(rows),
        "visits": sum(r["visits"] for r in rows),
        "hours": round(sum(r["hours"] for r in rows), 1),
        "groups": sorted({r["group"] for r in rows}),
        "rhythm": rhythm(rows),
        "track": track(rows),
        "monthly": monthly(rows),
        "places": [
            {k: v for k, v in r.items()
             if k in ("name", "lat", "lng", "kind", "group", "city", "country",
                      "visits", "hours", "first", "last", "source", "photos")}
            for r in rows
        ],
    }
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"wrote places.json — {len(rows)} place(s), {payload['visits']} visit(s)")

    if args.stats:
        print("\nby group")
        for g, n in Counter(r["group"] for r in rows).most_common():
            print(f"  {g:<14} {n}")
        print("\nby kind")
        for k, n in Counter(r["kind"] for r in rows).most_common():
            print(f"  {k:<14} {n}")
        unknown = [r for r in rows if r["kind"] == "other"]
        print(f"\nunclassified: {len(unknown)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
