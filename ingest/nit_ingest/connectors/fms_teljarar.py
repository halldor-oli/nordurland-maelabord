"""Talning gesta á áfangastöðum – Ferðamálastofa (Mælaborð ferðaþjónustunnar).

Gögnin eru aðeins birt í Power BI-mælaborði. Þau eru sótt með CSV-hnappi síðunnar sjálfrar
(ritið „Talinn fjöldi eftir mánuði“, flipinn Samanburður, allir staðir, allir mánuðir, eitt ár í
senn) og vistuð í data/manual/ferdamalastofa/teljarar/<ár>.csv. Skráin `arstolur.csv` (ritið
„Talinn fjöldi eftir ári“) er notuð til að sannreyna að mánaðarsummur passi við ársheildir.

Mánuður sem ekki birtist í skrá er óþekktur (ekki 0). Nýjasti mánuður yfirstandandi árs er
merktur bráðabirgða, því talning mánaðarins getur verið ófullgerð.
"""
from __future__ import annotations

import csv
import datetime as dt
import io
from pathlib import Path

from ..config import DATA, Geo
from ..model import MONTHS_IS, IngestResult, Obs, SeriesKey

FOLDER = DATA / "manual" / "ferdamalastofa" / "teljarar"

# Norðlenskir staðir -> sveitarfélag. Aðrir staðir eru teknir með til samanburðar (in_north=False).
NORTH = {
    "Glaumbær": "mun.skagafjordur",
    "Hrútey": "mun.hunabyggd",
    "Hvítserkur": "mun.hunathing_vestra",
    "Kálfshamarsvík": "mun.hunabyggd",
    "Þrístapar": "mun.hunabyggd",
    "Aldeyjarfoss": "mun.thingeyjarsveit",
    "Dimmuborgir": "mun.thingeyjarsveit",
    "Goðafoss - austan megin": "mun.thingeyjarsveit",
    "Goðafoss - vestan megin": "mun.thingeyjarsveit",
    "Dettifoss - vestan megin": "mun.nordurthing",
    "Dettifoss austan megin": "mun.nordurthing",
    "Heimskautsgerði": "mun.nordurthing",
}
TR = str.maketrans("áðéíóúýþæöÁÐÉÍÓÚÝÞÆÖ", "adeiouytaoADEIOUYTAO")


def site_id(name: str) -> str:
    s = name.translate(TR).lower()
    return "fms." + "".join(c if c.isalnum() else "_" for c in s).strip("_").replace("__", "_")


def _read(path: Path) -> list[dict]:
    text = path.read_bytes().decode("utf-8-sig")
    return list(csv.DictReader(io.StringIO(text), delimiter=";"))


def run(ds: dict, geo, source_id: str = "ferdamalastofa") -> IngestResult:
    files = sorted(p for p in FOLDER.glob("20[0-9][0-9].csv"))
    obs, raws, warnings, geos = [], [], [], {}
    monthly_sum: dict[tuple[str, int], float] = {}
    latest = None
    key = SeriesKey.make(ds["id"], "site_visits", "persons")
    for f in files:
        year = int(f.stem)
        raws.append((f".{f.stem}.csv", f.read_bytes()))
        for r in _read(f):
            name, mname, v = r["Staðsetning"].strip(), r["Mánuður"].strip().lower(), r["Talinn fjöldi"].strip()
            if mname not in MONTHS_IS or v == "":
                continue
            p = dt.date(year, MONTHS_IS.index(mname) + 1, 1)
            gid = site_id(name)
            if gid not in geos:
                mun = NORTH.get(name)
                geos[gid] = Geo(id=gid, level="site", name_is=name, parent=mun or "is", in_north=bool(mun),
                                notes='{"source": "Ferðamálastofa – Mælaborð ferðaþjónustunnar"}')
            obs.append(Obs(key, gid, p, "month", float(v), "measured"))
            monthly_sum[(name, year)] = monthly_sum.get((name, year), 0) + float(v)
            latest = max(latest or p, p)
    # bráðabirgðamerking nýjasta mánaðar
    if latest and latest.year == dt.date.today().year:
        obs = [Obs(o.series, o.geo_id, o.period, o.grain, o.value, "provisional") if o.period == latest else o
               for o in obs]
    # sannprófun gegn ársheildum
    arpath = FOLDER / "arstolur.csv"
    if arpath.exists():
        raws.append((".arstolur.csv", arpath.read_bytes()))
        bad = 0
        for r in _read(arpath):
            k = (r["Staðsetning"].strip(), int(r["Ár"]))
            if k in monthly_sum and abs(monthly_sum[k] - float(r["Talinn fjöldi"])) > 1:
                bad += 1
                warnings.append(f"{k[0]} {k[1]}: mánaðarsumma {monthly_sum[k]:.0f} ≠ ársheild {r['Talinn fjöldi']}")
        if not bad:
            warnings.append(f"Mánaðarsummur passa við ársheildir ({len(monthly_sum)} staður-ár)")
    return IngestResult(ds["id"], raws, obs, new_geos=list(geos.values()), warnings=warnings)
