"""Umferðarmeðaltöl á þjóðvegum (Vegagerðin): ÁDU, SDU og VDU eftir vegköflum, 2000–.

Skrárnar eru sóttar sjálfkrafa af gagnasíðu Vegagerðarinnar (ein undirsíða á ár, ein Excel-skrá á
hverri). Notað er blaðið „Vegið, vegnúmeraröð“ (ein lína á vegkafla). Útkoman:
  - gáttir inn á Norðurland (config/road_gateways.yaml) sem landfræðieiningar gate.*
  - allir vegkaflar sem langt CSV í data/core/vegagerdin.adu_allir_kaflar.csv til frekari greiningar

ÁDU = meðalumferð á dag yfir árið; SDU = jún–sep; VDU = jan–mar og des. Gildi á köflum án
teljara eru reiknuð af Vegagerðinni út frá skynditalningum og nálægum teljurum.
"""
from __future__ import annotations

import datetime as dt
import json
import re
import time
import urllib.request
from pathlib import Path

import yaml

from ..config import CONFIG, DATA, Geo
from ..model import IngestResult, Obs, SeriesKey

LIST_URL = "https://www.vegagerdin.is/vegagerdin/gagnasafn/umferdartolur/umferdarmedaltol-a-thjodvegum"
UA = {"User-Agent": "Mozilla/5.0 (north-iceland-tourism-intelligence)"}


def _get(url: str) -> bytes:
    return urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=120).read()


def download(folder: Path) -> list[dict]:
    """Sækir skrár sem vantar; skilar skrá yfir allar skrár (manifest)."""
    folder.mkdir(parents=True, exist_ok=True)
    mpath = folder / "manifest.json"
    manifest = json.loads(mpath.read_text()) if mpath.exists() else []
    have = {m["url"] for m in manifest}
    html = _get(LIST_URL).decode("utf-8", "ignore").replace("\\/", "/")
    for sub in sorted(set(re.findall(r"gagnasafn/umferdartolur/umferdarmedaltol-a-thjodvegum/[a-z0-9-]+", html))):
        ym = re.search(r"(\d{4})$", sub)
        if not ym:  # undirsíða án ártals (t.d. skýringar) – ekki ársskrá
            continue
        year = int(ym.group(1))
        page = "https://www.vegagerdin.is/vegagerdin/" + sub
        sub_html = _get(page).decode("utf-8", "ignore").replace("\\/", "/")
        for f in sorted(set(re.findall(r"/media/[^\"\s<>\\]*\.(?:xlsx|xls)", sub_html, re.I))):
            url = "https://www.vegagerdin.is" + f
            if url in have:
                continue
            # Ný útgáfa sama árs leysir eldri af hólmi (endurskoðun)
            manifest = [m for m in manifest if m["year"] != year]
            name = f"{year}_{f.split('/')[-1]}"
            (folder / name).write_bytes(_get(url))
            manifest.append({"year": year, "url": url, "page": page, "file": name})
        time.sleep(0.4)
    mpath.write_text(json.dumps(sorted(manifest, key=lambda m: m["year"]), ensure_ascii=False, indent=1))
    return manifest


def read_year(path: Path):
    import pandas as pd
    x = pd.ExcelFile(path)
    sheet = next(s for s in x.sheet_names if re.sub(r"^r", "", s).lower().startswith("vegið, vegn"))
    df = x.parse(sheet)
    df = df.rename(columns={c: re.sub(r"^r", "", str(c)).strip() for c in df.columns})
    df["Vegnr"] = df["Vegnr"].astype(str).str.strip().str.replace(r"\.0$", "", regex=True)
    df["Kaflanr"] = df["Kaflanr"].astype(str).str.strip().str.replace(r"\.0$", "", regex=True)
    return df


def run(ds: dict, geo, source_id: str = "vegagerdin") -> IngestResult:
    folder = DATA / "inbox" / "vegagerdin" / "adu"
    warnings = []
    try:
        manifest = download(folder) if ds["ingest"].get("download", True) else json.loads((folder / "manifest.json").read_text())
    except Exception as e:  # noqa: BLE001 – vefur Vegagerðarinnar breyttur eða niðri: nota vistaðar skrár
        warnings.append(f"Niðurhal mistókst ({e}); notaðar vistaðar skrár")
        manifest = json.loads((folder / "manifest.json").read_text())
    gates = yaml.safe_load((CONFIG / "road_gateways.yaml").read_text(encoding="utf-8"))
    new_geos = [Geo(id=g["id"], level="road_section", name_is=g["name"], parent="nordurland" if g["side"] != "east_outside" else "austurland",
                    in_north=g["side"] in ("west", "east", "internal"), notes=json.dumps({"side": g["side"], "road": g["road"], "section": g["section"]}, ensure_ascii=False))
                for g in gates]
    obs, raws, long_rows = [], [], []
    for m in manifest:
        path = folder / m["file"]
        raws.append((f".{m['file']}", path.read_bytes()))
        df = read_year(path)
        y = dt.date(m["year"], 1, 1)
        for _, r in df.iterrows():
            long_rows.append([m["year"], r["Vegnr"], r["Kaflanr"], r.get("Vegheiti"), r.get("Heiti upphafspunkts"),
                              r.get("Heiti endapunkts"), r.get("Lengd"), r.get("ÁDU"), r.get("SDU"), r.get("VDU"), r.get("Eknir þ. km")])
        for g in gates:
            rows = df[(df["Vegnr"] == g["road"]) & (df["Kaflanr"] == g["section"])]
            if rows.empty:
                warnings.append(f"{m['year']}: kafli {g['road']}-{g['section']} fannst ekki")
                continue
            # Ef kafla er skipt í búta er tekið lengdarvegið meðaltal
            for measure in ("ÁDU", "SDU", "VDU"):
                vals = rows[[measure, "Lengd"]].apply(lambda s: s.astype(float), axis=0).dropna()
                v = None if vals.empty else float((vals[measure] * vals["Lengd"]).sum() / vals["Lengd"].sum())
                key = {"ÁDU": "aadt", "SDU": "sdt", "VDU": "wdt"}[measure]
                obs.append(Obs(SeriesKey.make(ds["id"], key, "vehicles_per_day"), g["id"], y, "year",
                               round(v) if v is not None else None, "measured" if v is not None else "unavailable"))
    # Allir kaflar sem langt CSV
    import csv
    out = DATA / "core" / "vegagerdin.adu_allir_kaflar.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["ar", "vegnr", "kaflanr", "vegheiti", "upphaf", "endir", "lengd_km", "adu", "sdu", "vdu", "eknir_thus_km"])
        w.writerows(long_rows)
    return IngestResult(ds["id"], raws, obs, new_geos=new_geos, warnings=warnings[:20])
