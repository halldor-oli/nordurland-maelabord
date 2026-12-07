"""Mánaðarskýrslur Vegagerðarinnar um umferð á 16 lykilteljurum á Hringvegi (PDF).

Úr hverri skýrslu eru teknar tvær töflur:
  1. „Tafla 1“: meðalumferð á dag eftir mánuðum og talningarstöðum (síðustu ~6 ár) + ÁDU (nálgað)
  2. „Vísitala meðalumferðar eftir landssvæðum“ (2005 = 100) fyrir Suðurland, höfuðborgarsvæðið,
     Vesturland, Norðurland og Austurland
Skýrslur eru lagðar í data/inbox/vegagerdin/ (hringvegur-*.pdf). Nýrri skýrsla ræður þegar sama
gildi birtist í fleiri en einni (Vegagerðin endurskoðar eldri mánuði). Yfirstandandi ár er
„grófrýnt“ og merkt bráðabirgða.
"""
from __future__ import annotations

import datetime as dt
import re
from pathlib import Path

import pdfplumber

from ..config import DATA, Geo
from ..model import MONTHS_IS, IngestResult, Obs, SeriesKey

STATIONS = {
    "1-b1": ("Mýrdalssandur", "sudurland"), "1-c2": ("Vestan Hvolsvallar", "sudurland"), "1-d8": ("Hellisheiði", "sudurland"),
    "1-e2": ("Geitháls", "hofudborg"), "1-f3": ("Við Úlfarsfell", "hofudborg"),
    "1-f8": ("Hvalfjarðargöng", "vesturland"), "1-g4": ("Við Hafnarfjall", "vesturland"),
    "1-j1": ("Holtavörðuheiði", "nv"), "1-k7": ("Við Gljúfurá", "nv"),
    "1-p2": ("Öxnadalur", "ne"), "1-p6": ("Kræklingahlíð", "ne"), "1-q9": ("Mývatnsheiði", "ne"),
    "1-r3": ("Mývatnsöræfi", "ne"), "1-r4": ("Mývatnsöræfi", "ne"),
    "1-s4": ("Möðrudalsöræfi", "austurland"), "1-t6": ("Fagridalur", "austurland"), "1-x2": ("Við Hvalnes í Lóni", "austurland"),
}
REGIONS = {"Suðurland": "sudurland", "Höfuðborgarsvæðið": "hofudborg", "Vesturland": "vesturland",
           "Norðurland": "nordurland", "Austurland": "austurland"}
MONTHS = [m.capitalize() for m in MONTHS_IS]


def _num(s):
    s = (s or "").strip()
    if not s or "%" in s:
        return None
    try:
        return float(s.replace(".", "").replace(",", "."))
    except ValueError:
        return None


def station_geo_id(code: str) -> str:
    return "lyk." + ("1-r3" if code == "1-r4" else code)   # sama stöð, kaflanúmer breyttist


def parse(path: Path):
    monthly, adu, index = {}, {}, {}
    codes, report_year, report_month = None, None, None
    with pdfplumber.open(path) as pdf:
        for page in pdf.pages:
            if report_month is None:
                mm = re.search(r"lykilteljara í (\w+)", page.extract_text() or "")
                if mm and mm.group(1).capitalize() in MONTHS:
                    report_month = MONTHS.index(mm.group(1).capitalize()) + 1
            for tb in page.extract_tables():
                year, pct = None, False
                header_years = None
                for r in tb:
                    if not r:
                        continue
                    c0 = (r[0] or "").replace("\n", "|")
                    # Vísitala eftir landssvæðum
                    if r[0] is None and len(r) > 5 and all(re.fullmatch(r"\d{4}", (x or "")) for x in r[1:6]):
                        header_years = [int(x) if x and re.fullmatch(r"\d{4}", x) else None for x in r[1:]]
                        continue
                    if header_years and r[0] in REGIONS:
                        for y, v in zip(header_years, r[1:]):
                            if y and _num(v) is not None:
                                index[(REGIONS[r[0]], y)] = float(v.replace(",", "."))
                        continue
                    if r[0] and "Vegnr" in r[0]:
                        codes = r[2:]
                        continue
                    if "siM" in c0 or "mismun" in c0.lower():
                        pct, year = True, None
                        continue
                    m = re.search(r"(20\d\d)", c0[::-1].replace("|", ""))
                    if m:
                        year, pct = int(m.group(1)), False
                        report_year = max(report_year or 0, year)
                    if pct or year is None or codes is None:
                        continue
                    if r[1] in MONTHS:
                        for code, v in zip(codes, r[2:]):
                            if code and code in STATIONS and _num(v) is not None:
                                monthly[(code, year, MONTHS.index(r[1]) + 1)] = _num(v)
                    elif c0.startswith("ÁDU"):
                        for code, v in zip(codes, r[2:]):
                            if code and code in STATIONS and _num(v) is not None:
                                adu[(code, year)] = _num(v)
    if report_month is None:
        fm = re.search(r"_(\d{2})\.pdf$", path.name)
        report_month = int(fm.group(1)) if fm else None
    if report_year and report_month:
        # Mánuðir eftir skýrslumánuð í yfirstandandi ári eru námundaðar áætlanir Vegagerðarinnar – ekki mælingar
        monthly = {k: v for k, v in monthly.items() if not (k[1] == report_year and k[2] > report_month)}
    return report_year, monthly, adu, index


LIST_URL = "https://www.vegagerdin.is/vegagerdin/gagnasafn/umferdartolur/tolfraedi-umferdar"


def download(folder: Path) -> None:
    """Ein síða á ári („16 lykilteljarar á Hringvegi YYYY“); PDF-skráin fær nýtt heiti í hverjum
    mánuði, svo lykillinn er árið og nýrri skrá leysir eldri af hólmi."""
    from ..webfetch import page_links, sync
    items = []
    for sub in page_links(LIST_URL, r"gagnasafn/umferdartolur/tolfraedi-umferdar/16-lykilteljarar-a-hringvegi-\d{4}"):
        year = sub[-4:]
        pdfs = page_links("https://www.vegagerdin.is/vegagerdin/" + sub, r"/media/[^\"'<>\s]*hringvegur[^\"'<>\s]*\.pdf")
        if pdfs:
            items.append((year, "https://www.vegagerdin.is" + pdfs[-1], f"hringvegur-{year}_" + pdfs[-1].rsplit("/", 1)[-1]))
    sync(folder, items)


def run(ds: dict, geo, source_id: str = "vegagerdin") -> IngestResult:
    folder = DATA / "inbox" / "vegagerdin"
    best: dict = {}
    raws, warnings = [], []
    if ds["ingest"].get("download", True):
        try:
            download(folder / "hringvegur")
        except Exception as e:  # noqa: BLE001
            warnings.append(f"Niðurhal mistókst: {e}")
    files = sorted(folder.rglob("hring*.pdf"))
    for f in files:
        try:
            ry, monthly, adu, index = parse(f)
        except Exception as e:  # noqa: BLE001
            warnings.append(f"{f.name}: {e}")
            continue
        if not monthly:
            warnings.append(f"{f.name}: engin mánaðartafla fannst")
            continue
        raws.append((f".{f.stem}.pdf", f.read_bytes()))
        for (code, y, mth), v in monthly.items():
            k = ("vehicles", station_geo_id(code), dt.date(y, mth, 1), "month")
            if k not in best or best[k][0] <= ry:
                best[k] = (ry, v, y == ry)
        for (code, y), v in adu.items():
            if y == ry:
                continue   # ÁDU yfirstandandi árs er reiknað af hluta árs – ekki sambærilegt
            k = ("aadt_approx", station_geo_id(code), dt.date(y, 1, 1), "year")
            if k not in best or best[k][0] <= ry:
                best[k] = (ry, v, y == ry)
        for (region, y), v in index.items():
            k = ("traffic_index_2005", region, dt.date(y, 1, 1), "year")
            if k not in best or best[k][0] <= ry:
                best[k] = (ry, v, y == ry)  # vísitala skýrsluársins nær aðeins til þessa → bráðabirgða
    units = {"vehicles": "vehicles_per_day", "aadt_approx": "vehicles_per_day", "traffic_index_2005": "index"}
    obs = [Obs(SeriesKey.make(ds["id"], m, units[m]), g, p, grain, v, "provisional" if prov else "measured")
           for (m, g, p, grain), (_, v, prov) in best.items()]
    new_geos = []
    for code, (name, region) in STATIONS.items():
        gid = station_geo_id(code)
        if gid not in {g.id for g in new_geos}:
            new_geos.append(Geo(id=gid, level="station", name_is=f"{name} ({code.replace('1-r4', '1-r3')})", parent=region,
                                in_north=region in ("nv", "ne"), notes='{"lykilteljari": true}'))
    return IngestResult(ds["id"], raws, obs, new_geos=new_geos, warnings=warnings)
