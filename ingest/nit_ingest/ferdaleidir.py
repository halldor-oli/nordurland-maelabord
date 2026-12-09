"""Umferð á ferðaleiðum: Norðurstrandarleið og Demantshringurinn.

Leiðirnar eru skilgreindar sem vegkaflar í config/ferdaleidir.yaml. Fyrir hverja leið er reiknað:
  - ársmeðalumferð (ÁDU), sumar (SDU) og vetur (VDU) eftir köflum og árum, 2010– (ÁDU-töflur Vegagerðarinnar)
  - lengdarvegið meðaltal og eknir km á leiðinni, með og án Hringvegskafla
  - keðjuvísitala (2019 = 100) sem ber aðeins saman sömu kafla milli ára og sleppir „stökkum“
    (≥25% á einu ári utan faraldursára, grunnur ≥ 200) sem stafa yfirleitt af nýrri talningu
  - hvaða fastir umferðarteljarar liggja á leiðinni og hve stór hluti hennar er mældur beint
  - dagsumferð á þessum teljurum úr 10 mínútna gögnum Vegagerðarinnar (frá 16. mars 2026), geymd
    í data/inbox/vegagerdin/ferdaleidir_dagar.csv svo sagan safnist upp og hægt verði að bera saman
    mánuði milli ára.

Úttak: web/data/ferdaleidir.json.
"""
from __future__ import annotations

import csv
import datetime as dt
import hashlib
import io
import json
import math
import re
import time
import urllib.request
from collections import defaultdict
from pathlib import Path

import yaml

from .config import CONFIG, DATA

UA = {"User-Agent": "Mozilla/5.0 (north-iceland-tourism-intelligence)"}
WFS_SECTIONS = ("https://gagnaveita.vegagerdin.is/geoserver/wfs?service=WFS&version=2.0.0&request=GetFeature"
                "&typeNames=gis:test_umferd&outputFormat=application/json")
WFS_STATIONS = ("https://gagnaveita.vegagerdin.is/geoserver/gis/ows?service=WFS&version=1.0.0&request=GetFeature"
                "&typeName=gis:umferdvika_2021_1&outputFormat=application/json")
WFS_10MIN = ("https://gagnaveita.vegagerdin.is/geoserver/gis/ows?service=WFS&version=2.0.0&request=GetFeature"
             "&typeNames=gis:umf_talningar_stefnugreint&outputFormat=csv"
             "&propertyName=IDSTEFNA,DAGS,UMFERD&CQL_FILTER=IDSTOD={sid}")
INBOX = DATA / "inbox" / "vegagerdin"
GEOM_CACHE = INBOX / "ferdaleidir_rumfraedi.json"
STATION_CACHE = INBOX / "ferdaleidir_stodvar.json"
DAYS_CSV = INBOX / "ferdaleidir_dagar.csv"
ADU_CSV = DATA / "core" / "vegagerdin.adu_allir_kaflar.csv"
FIRST_YEAR = 2010
BASE_YEAR = 2019
COVID = range(2020, 2023)


def _get(url: str, timeout: int = 300) -> bytes:
    return urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout).read()


def norm(k: str) -> str:
    k = str(k).strip()
    return k.zfill(2) if k.isdigit() else k


def expand(spec: str) -> list[tuple[str, str]]:
    """'711:0-7' -> [('711','00'),...]; '1:k6-m1' er ekki leyft (bil verða að vera innan sama bókstafs)."""
    road, rng = spec.split(":")
    if "-" not in rng:
        return [(road, norm(rng))]
    a, b = rng.split("-")
    pa, na = re.match(r"([a-z]*)(\d+)", a).groups()
    pb, nb = re.match(r"([a-z]*)(\d+)", b).groups()
    if pa != pb:
        raise ValueError(f"Bil yfir bókstafamörk: {spec}")
    return [(road, norm(f"{pa}{i}")) for i in range(int(na), int(nb) + 1)]


def load_routes() -> dict:
    cfg = yaml.safe_load((CONFIG / "ferdaleidir.yaml").read_text(encoding="utf-8"))
    for r in cfg["routes"]:
        for grp, role in (("legs", "main"), ("links", "link")):
            for leg in r.get(grp, []):
                leg["role"] = role
                leg["keys"] = [k for s in leg["sections"] for k in expand(s)]
    return cfg


# ---------- rúmfræði ----------
def _wanted(cfg) -> set:
    return {k for r in cfg["routes"] for grp in ("legs", "links") for leg in r.get(grp, []) for k in leg["keys"]}


def geometry(cfg) -> dict:
    want = _wanted(cfg)
    sig = hashlib.sha1(json.dumps(sorted(want)).encode()).hexdigest()[:12]
    if GEOM_CACHE.exists():
        cached = json.loads(GEOM_CACHE.read_text(encoding="utf-8"))
        fresh = time.time() - GEOM_CACHE.stat().st_mtime < 90 * 86400
        if cached.get("sig") == sig and fresh:
            return cached
    try:
        from pyproj import Transformer
        from shapely.geometry import MultiLineString
        tr = Transformer.from_crs(3057, 4326, always_xy=True)
        raw = json.loads(_get(WFS_SECTIONS))
        parts: dict = defaultdict(list)
        names = {}
        for f in raw["features"]:
            p = f["properties"]
            key = (str(p["VEGNR"]), norm(p["KAFLANR"]))
            if key not in want:
                continue
            xs, ys = zip(*[(c[0], c[1]) for c in f["geometry"]["coordinates"]])
            lo, la = tr.transform(xs, ys)
            parts[key].append(list(zip(lo, la)))
            names[key] = p.get("VEGHEITI")
        out = {}
        for key, ps in parts.items():
            m = MultiLineString(ps)
            simp = m.simplify(0.0006, preserve_topology=False)
            geoms = [simp] if simp.geom_type == "LineString" else list(simp.geoms)
            c = m.interpolate(0.5, normalized=True)
            out[f"{key[0]}-{key[1]}"] = {"n": names[key], "c": [round(c.x, 4), round(c.y, 4)],
                                         "g": [[[round(x, 4), round(y, 4)] for x, y in g.coords] for g in geoms if len(g.coords) > 1]}
        res = {"sig": sig, "fetched": time.strftime("%Y-%m-%d"), "source": WFS_SECTIONS, "sections": out}
        GEOM_CACHE.parent.mkdir(parents=True, exist_ok=True)
        GEOM_CACHE.write_text(json.dumps(res, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        return res
    except Exception as e:  # noqa: BLE001
        if GEOM_CACHE.exists():
            print(f"  ! ferðaleiðir: rúmfræði mistókst ({e}); nota afrit")
            return json.loads(GEOM_CACHE.read_text(encoding="utf-8"))
        raise


# ---------- mælistöðvar ----------
def stations() -> list[dict]:
    try:
        from pyproj import Transformer
        tr = Transformer.from_crs(3057, 4326, always_xy=True)
        fc = json.loads(_get(WFS_STATIONS, 120))
        by: dict = {}
        for f in fc["features"]:
            p = f["properties"]
            sid = int(p["IDSTOD"])
            x, y = f["geometry"]["coordinates"]
            lo, la = tr.transform(x, y)
            s = by.setdefault(sid, {"id": sid, "name": p["NAFN"], "lon": round(lo, 5), "lat": round(la, 5), "days": {}})
            for i in range(1, 8):
                d, v = p.get(f"DAGS_DAGUR{i}"), p.get(f"UMF_DAGUR{i}")
                if d and v is not None:
                    s["days"][d[:10]] = s["days"].get(d[:10], 0) + v
        out = list(by.values())
        STATION_CACHE.write_text(json.dumps({"fetched": time.strftime("%Y-%m-%d"), "stations": out}, ensure_ascii=False), encoding="utf-8")
        return out
    except Exception as e:  # noqa: BLE001
        if STATION_CACHE.exists():
            print(f"  ! ferðaleiðir: mælistöðvar mistókust ({e}); nota afrit")
            return json.loads(STATION_CACHE.read_text(encoding="utf-8"))["stations"]
        return []


def _xy(lon, lat):
    return lon * math.cos(math.radians(65.6)) * 111320.0, lat * 110574.0


def _dist_to_lines(pt, lines) -> float:
    px, py = _xy(*pt)
    best = 1e12
    for g in lines:
        q = [_xy(*c) for c in g]
        for (ax, ay), (bx, by) in zip(q, q[1:]):
            dx, dy = bx - ax, by - ay
            L2 = dx * dx + dy * dy
            t = 0 if L2 == 0 else max(0, min(1, ((px - ax) * dx + (py - ay) * dy) / L2))
            best = min(best, math.hypot(px - ax - t * dx, py - ay - t * dy))
    return best


# ---------- dagsumferð úr 10 mín gögnum ----------
def update_days(sids: list[int]) -> dict:
    """Sækir 10 mín gögn fyrir stöðvarnar, leggur saman í daga og sameinar við vistaða sögu."""
    old: dict = {}
    if DAYS_CSV.exists():
        with DAYS_CSV.open(encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                old[(int(r["stod"]), r["dagur"])] = (int(r["umferd"]), int(r["bil"]), int(r["bil_full"]))
    new = dict(old)
    for sid in sids:
        try:
            raw = _get(WFS_10MIN.format(sid=sid), 180).decode("utf-8")
        except Exception as e:  # noqa: BLE001
            print(f"  ! ferðaleiðir: 10 mín gögn stöðvar {sid} mistókust ({e})")
            continue
        rows = [r for r in csv.DictReader(io.StringIO(raw)) if r.get("DAGS")]
        if not rows:
            continue
        stamps = sorted({r["DAGS"][:19] for r in rows})
        ts = [dt.datetime.fromisoformat(x) for x in stamps[:500]]
        # Bil milli mælinga er 10 eða 15 mín eftir gerð stöðvar; tímastimpill merkir lok bilsins
        step = min((b - a for a, b in zip(ts, ts[1:]) if b > a), default=dt.timedelta(minutes=10))
        dirs = {r["IDSTEFNA"] for r in rows}
        agg: dict = defaultdict(lambda: [0, 0])
        for r in rows:
            t = dt.datetime.fromisoformat(r["DAGS"][:19]) - step
            a = agg[t.date().isoformat()]
            if r["UMFERD"] not in ("", None):
                a[0] += int(float(r["UMFERD"]))
                a[1] += 1
        full = int(86400 / step.total_seconds()) * max(1, len(dirs))
        for d, (v, n) in agg.items():
            new[(sid, d)] = (v, n, full)
        time.sleep(0.2)
    today = dt.date.today().isoformat()
    with DAYS_CSV.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["stod", "dagur", "umferd", "bil", "bil_full"])
        for (sid, d), (v, n, f) in sorted(new.items()):
            if d < today:  # aðeins heilir dagar
                w.writerow([sid, d, v, n, f])
    return {k: v for k, v in new.items() if k[1] < today}


def monthly(days: dict, sid: int) -> dict:
    """Meðalumferð á dag eftir mánuðum; aðeins dagar með ≥ 95% gilda. Mánuður birtur ef ≥ 20 heilir dagar."""
    by: dict = defaultdict(list)
    for (s, d), (v, n, f) in days.items():
        if s == sid and n >= 0.95 * f:
            by[d[:7]].append(v)
    out = {m: {"v": round(sum(vs) / len(vs)), "n": len(vs)} for m, vs in sorted(by.items()) if len(vs) >= 20}
    ms = list(out)
    for i, m in enumerate(ms):
        # Bilun eða lokun: 0, eða undir 40% af báðum nágrannamánuðum (árstíðasveifla er aldrei svo skörp milli mánaða)
        nb = [out[ms[j]]["v"] for j in (i - 1, i + 1) if 0 <= j < len(ms)]
        if out[m]["v"] == 0 or (len(nb) == 2 and all(out[m]["v"] < 0.4 * x for x in nb)):
            out[m]["q"] = "suspect"
    # Sumarmánuðir lægri en 60% af maí eða september sömu stöðvar benda til bilunar (annars staðar er sumarið hæst)
    for y in {m[:4] for m in ms}:
        ref = [out[f"{y}-{mm}"]["v"] for mm in ("05", "09") if f"{y}-{mm}" in out]
        for mm in ("06", "07", "08"):
            k = f"{y}-{mm}"
            if k in out and ref and out[k]["v"] < 0.6 * min(ref):
                out[k]["q"] = "suspect"
    return out


# ---------- samantekt ----------
def build(out_dir: Path) -> Path | None:
    if not ADU_CSV.exists():
        print("  ! ferðaleiðir: ÁDU-tafla fannst ekki – keyrið vegagerdin.adu fyrst")
        return None
    cfg = load_routes()
    geo = geometry(cfg)["sections"]
    hist: dict = defaultdict(dict)
    meta: dict = {}
    with ADU_CSV.open(encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            y = int(r["ar"])
            if y < FIRST_YEAR or r["adu"] in ("", None):
                continue
            key = (r["vegnr"], norm(r["kaflanr"]))
            f = lambda x: None if x in ("", None) else round(float(x))  # noqa: E731
            hist[key][y] = [f(r["adu"]), f(r["sdu"]), f(r["vdu"]), float(r["lengd_km"] or 0)]
            meta[key] = (r["vegheiti"], r["upphaf"], r["endir"], float(r["lengd_km"] or 0))
    years = sorted({y for h in hist.values() for y in h})
    last = years[-1]
    sts = stations()
    maxd = cfg.get("station_max_dist_m", 250)

    routes_out, all_sids = [], set()
    for r in cfg["routes"]:
        secs, missing = [], []
        for leg in r.get("legs", []) + r.get("links", []):
            for key in leg["keys"]:
                if key not in meta or last not in hist[key]:
                    missing.append(f"{key[0]}-{key[1]}")
                    continue
                g = geo.get(f"{key[0]}-{key[1]}")
                n, u, e, l = meta[key]
                secs.append({"v": key[0], "k": key[1], "n": n, "u": u, "e": e, "l": round(hist[key][last][3] or l, 2),
                             "leg": leg["id"], "role": leg["role"], "ring": key[0] == "1",
                             "c": g["c"] if g else None, "g": g["g"] if g else [],
                             "a": {str(y): hist[key][y][:3] for y in years if y in hist[key]}})
        # mælistöðvar á leiðinni
        st_out = []
        skip = set(cfg.get("exclude_stations", {}) or {})
        for s in sts:
            if s["id"] in skip:
                continue
            best = None
            for sec in secs:
                if not sec["g"]:
                    continue
                d = _dist_to_lines((s["lon"], s["lat"]), sec["g"])
                if d <= maxd and (best is None or d < best[0]):
                    best = (d, sec)
            if best:
                sec = best[1]
                sec.setdefault("st", []).append(s["id"])
                st_out.append({"id": s["id"], "name": s["name"], "lon": s["lon"], "lat": s["lat"], "dist": round(best[0]),
                               "v": sec["v"], "k": sec["k"], "leg": sec["leg"], "role": sec["role"], "ring": sec["ring"],
                               "last7": dict(sorted(s["days"].items()))})
                all_sids.add(s["id"])
        places = (cfg.get("stadir") or {}).get(r["id"], {})
        routes_out.append({"places": places.get("listi", []), "route_page": places.get("leidarsida"),
                           "id": r["id"], "name": r["name"], "en": r.get("en"), "color": r.get("color"), "desc": r.get("desc"),
                           "opened": r.get("opened"),
                           "legs": [{"id": l["id"], "name": l["name"], "role": l["role"]} for l in r.get("legs", []) + r.get("links", [])],
                           "sections": secs, "stations": st_out, "missing": missing})
        if missing:
            print(f"  ! ferðaleiðir: {r['name']}: kaflar fundust ekki {last}: {', '.join(missing)}")

    days = update_days(sorted(all_sids)) if all_sids else {}
    for ro in routes_out:
        for s in ro["stations"]:
            s["monthly"] = monthly(days, s["id"])
            full = sorted((d, v) for (sid, d), (v, n, f) in days.items() if sid == s["id"] and n >= 0.95 * f)
            s["days_from"] = full[0][0] if full else None
        ro["series"] = {scope: _series(ro["sections"], years, scope) for scope in ("all", "noring")}
        ro["legs_series"] = {l["id"]: _series([s for s in ro["sections"] if s["leg"] == l["id"]], years, "all", ("main", "link")) for l in ro["legs"]}
        main = [s for s in ro["sections"] if s["role"] == "main"]
        L = sum(s["l"] for s in main)
        Lst = sum(s["l"] for s in main if s.get("st"))
        Lnr = sum(s["l"] for s in main if not s["ring"])
        Lnr_st = sum(s["l"] for s in main if s.get("st") and not s["ring"])
        ro["quality"] = {"length_km": round(L, 1), "length_counter_km": round(Lst, 1),
                         "share_counter": round(Lst / L, 3) if L else None,
                         "length_noring_km": round(Lnr, 1),
                         "share_counter_noring": round(Lnr_st / Lnr, 3) if Lnr else None,
                         "n_sections": len(main), "n_sections_counter": sum(1 for s in main if s.get("st")),
                         "n_stations": len({s["id"] for s in ro["stations"] if s["role"] == "main"})}

    tf = DATA / "manual" / "google_trends" / "leidir.yaml"
    trends = json.loads(json.dumps(yaml.safe_load(tf.read_text(encoding="utf-8")), default=str)) if tf.exists() else None
    res = {"trends": trends, "generated": dt.datetime.now().strftime("%Y-%m-%d %H:%M"), "years": years, "last_year": last,
           "base_year": BASE_YEAR, "geometry_fetched": geometry(cfg).get("fetched"), "routes": routes_out,
           "sources": {"adu": "https://www.vegagerdin.is/vegagerdin/gagnasafn/umferdartolur/umferdarmedaltol-a-thjodvegum",
                       "wfs": "https://gagnaveita.vegagerdin.is/geoserver/"}}
    path = out_dir / "ferdaleidir.json"
    path.write_text(json.dumps(res, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"Skrifaði {path} ({path.stat().st_size // 1024} KB)")
    return path


def _jump(a0, a1) -> bool:
    return a0 is not None and a1 is not None and a0 >= 200 and abs(a1 / a0 - 1) > 0.25


def _series(secs: list, years: list, scope: str, roles=("main",)) -> dict:
    """Lengdarvegin meðaltöl og keðjuvísitala (sjálfgefið aðeins role=main)."""
    S = [s for s in secs if s["role"] in roles and (scope == "all" or not s["ring"])]
    L = sum(s["l"] for s in S)
    out = {}
    for y in years:
        have = [s for s in S if str(y) in s["a"] and s["a"][str(y)][0] is not None]
        ly = sum(s["l"] for s in have)
        if not ly:
            continue
        row = {"cov": round(ly / L, 3) if L else None}
        for i, m in enumerate(("aadt", "sdt", "wdt")):
            hv = [s for s in have if s["a"][str(y)][i] is not None]
            lm = sum(s["l"] for s in hv)
            row[m] = round(sum(s["a"][str(y)][i] * s["l"] for s in hv) / lm) if lm else None
        row["vkm"] = round(sum(s["a"][str(y)][0] * s["l"] for s in have) * 365 / 1e6, 2)  # milljón ekinna km á ári
        out[str(y)] = row
    # keðjuvísitala: sömu kaflar í báðum árum, stökk utan faraldursára undanskilin
    for i, m in enumerate(("aadt", "sdt", "wdt")):
        idx = {years[0]: 1.0}
        for y0, y1 in zip(years, years[1:]):
            num = den = 0.0
            for s in S:
                a0 = s["a"].get(str(y0), [None] * 3)[i]
                a1 = s["a"].get(str(y1), [None] * 3)[i]
                if a0 is None or a1 is None:
                    continue
                if y1 not in COVID and y0 not in COVID and _jump(a0, a1):
                    continue
                num += a1 * s["l"]
                den += a0 * s["l"]
            idx[y1] = idx[y0] * (num / den) if den else idx[y0]
        base = idx.get(BASE_YEAR) or 1
        for y in years:
            if str(y) in out:
                out[str(y)][f"idx_{m}"] = round(idx[y] / base * 100, 1)
    return out
