# Where I actually go

A year of my own location history, cleaned, classified against OpenStreetMap and
mapped. Published at `/projects/places/`.

## Layout

```
projects/places/
├── index.qmd           the page
├── map.js              Leaflet: heat / points / journey, filters, charts
├── places.json         the only data file that ships (generated)
├── photos.py           Google Photos Takeout  ->  raw/photo-points.csv
├── ingest.py           everything  ->  places.json
├── notebooks/
│   ├── 01-heatmap.ipynb      the heat map, step by step, with folium
│   └── 02-journey-gif.ipynb  the animated trail, frame by frame
├── types.csv           hand corrections, name -> kind
├── exclude.txt         place names never to publish
├── redact.csv          lat,lng,radius_km circles never to publish
├── .osm-cache.json     cached Overpass / Nominatim answers (generated)
└── raw/                YOUR EXPORTS — gitignored, never committed
```

## Refreshing the data

**1. Location history.** On the phone: Google Maps → your picture → *Your
Timeline* → ⋯ → *Export Timeline data*. Put the file in `raw/`. Takeout no
longer returns this; since 2024 it lives on the device.

**2. Photographs.** [takeout.google.com](https://takeout.google.com) → Google
Photos. The archives can stay wherever they downloaded to:

```sh
python3 photos.py ~/Downloads/takeout-*.zip
```

This reads the JSON sidecars straight out of the zips and writes
`raw/photo-points.csv` — a timestamp and two coordinates per item. **No image is
ever unpacked**, and duplicate archive parts are detected by content hash.

**3. Build.**

```sh
python3 ingest.py --classify --stats
```

`--classify` asks Overpass what each coordinate is and Nominatim which city it
is in. Answers are cached, so later runs are free; drop the flag to rebuild from
cache alone. `--stats` prints the breakdown by type and family.

**4. Render.** `quarto render` from the repository root. The notebooks are
excluded from the render on purpose (see `project.render` in `_quarto.yml`) —
they are source to read, not pages, and they need data that is gitignored.

## Privacy rules these scripts enforce

- `raw/` is gitignored. Exports never reach the repository.
- Anything Google labels **Home** or **Work** is dropped while parsing.
- Every circle in `redact.csv` is cut before `places.json` is written.
- Every name in `exclude.txt` is dropped.
- No street address is ever published. A place with no name is described by what
  it is — *"Park in Providencia"* — never by where it is.
- `places.json` is the only data file in `_quarto.yml`'s `resources`. Nothing
  else from this folder is served.

Re-check after any change to the pipeline:

```sh
python3 - <<'PY'
import csv, json, math
d = json.load(open("places.json"))
zones = list(csv.DictReader(open("redact.csv")))
def km(a, b):
    la1, lo1, la2, lo2 = map(math.radians, (*a, *b))
    h = math.sin((la2-la1)/2)**2 + math.cos(la1)*math.cos(la2)*math.sin((lo2-lo1)/2)**2
    return 2 * 6371 * math.asin(math.sqrt(h))
pts = [(p["lat"], p["lng"]) for p in d["places"]] + \
      [(s["lat"], s["lng"]) for s in d["track"]]
bad = [p for p in pts for z in zones
       if km(p, (float(z["lat"]), float(z["lng"]))) <= float(z["radius_km"])]
print("points inside a redaction circle:", len(bad))
print("fields published:", sorted(d["places"][0]))
PY
```

## Notebooks

Both run from this folder's own data, so they need `raw/` populated. They need
`folium`, `pandas`, `matplotlib`, `Pillow` and `ffmpeg` on the path.

```sh
pip install folium pandas matplotlib pillow
jupyter lab notebooks/
```

Their output goes to `notebooks/out/`, which is gitignored.
