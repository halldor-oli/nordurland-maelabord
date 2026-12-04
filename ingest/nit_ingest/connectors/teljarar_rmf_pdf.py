"""Talningar á áfangastöðum úr skýrslu „Dreifing ferðamanna um landið – Talningar ferðamanna á
áfangastöðum út árið 2017“ (Rögnvaldur Ólafsson og Gyða Þórhallsdóttir, gefin út af Markaðsstofu
Norðurlands, northiceland.is).

Viðaukinn hefur eina opnu á hvern stað með „10. tafla. Gestir á mánuði“ (dálkur á ár). Tölur eru
lesnar eftir lárétti stöðu orða svo tómir reitir (mánuðir án talningar) hliðri ekki gildum.
'Kvörðuð gögn' = bifreiðatalning umreiknuð í gesti með kvörðun; 'Ekki kvarðað' = óumreiknað.
"""
from __future__ import annotations

import datetime as dt
import re

import pdfplumber

from ..config import DATA, Geo
from ..model import MONTHS_IS, IngestResult, Obs, SeriesKey

SITES = {  # heiti í skýrslu -> (geo id, sveitarfélag)
    "Illugastaðir": ("site.illugastadir", "mun.hunathing_vestra"),
    "Hvítserkur": ("site.hvitserkur", "mun.hunathing_vestra"),
    "Dimmuborgir": ("site.dimmuborgir", "mun.thingeyjarsveit"),
    "Hverfjall": ("site.hverfjall", "mun.thingeyjarsveit"),
    "Hverarönd": ("site.hverarond", "mun.thingeyjarsveit"),
}
MONTHS = [m.capitalize() for m in MONTHS_IS]
NUM = re.compile(r"^\d{1,3}(\.\d{3})*$")


def parse_page(page):
    words = page.extract_words(keep_blank_chars=False, use_text_flow=False)
    lines: dict[int, list] = {}
    for w in words:
        lines.setdefault(round(w["top"] / 3), []).append(w)
    rows = [sorted(ws, key=lambda w: w["x0"]) for _, ws in sorted(lines.items())]
    # Finna töflu 10: línan á eftir „10. tafla. Gestir á mánuði.“ með ártölum
    start = next(i for i, r in enumerate(rows) if " ".join(w["text"] for w in r).startswith("10. tafla"))
    year_row = next(r for r in rows[start + 1:] if all(re.fullmatch(r"20\d\d", w["text"]) for w in r))
    cols = [((w["x0"] + w["x1"]) / 2, int(w["text"])) for w in year_row]
    out, days = {}, {}
    for r in rows[start + 1:]:
        label = r[0]["text"]
        if label in MONTHS or label in ("Taldir", "Daga"):
            for w in r[1:]:
                if not NUM.match(w["text"]):
                    continue
                cx = (w["x0"] + w["x1"]) / 2
                year = min(cols, key=lambda c: abs(c[0] - cx))[1]
                val = int(w["text"].replace(".", ""))
                if label in MONTHS:
                    out[(year, MONTHS.index(label) + 1)] = val
                elif label == "Taldir":
                    days[year] = val
        if label == "Daga":
            break
    return out, days


def run(ds: dict, geo, source_id: str = "mn") -> IngestResult:
    path = DATA / "inbox" / "teljarar" / ds["ingest"].get("file", "mn_dreifing_2017.pdf")
    obs, new_geos, warnings = [], [], []
    with pdfplumber.open(path) as pdf:
        for page in pdf.pages:
            text = page.extract_text() or ""
            lines = text.split("\n")
            if len(lines) < 3 or lines[0].strip() not in SITES or "10. tafla" not in text:
                continue
            name = lines[0].strip()
            calibrated = "Kvörðuð gögn" in lines[1]
            gid, mun = SITES[name]
            new_geos.append(Geo(id=gid, level="site", name_is=name, parent=mun, in_north=True,
                                notes='{"unit": "gestir", "calibrated": %s, "source": "RMF/MN 2018"}' % str(calibrated).lower()))
            vals, days = parse_page(page)
            key = SeriesKey.make(ds["id"], "site_visits", "persons" if calibrated else "uncalibrated",
                                 {"calibrated": "já" if calibrated else "nei"})
            for (y, m), v in vals.items():
                obs.append(Obs(key, gid, dt.date(y, m, 1), "month", float(v), "measured" if calibrated else "estimate"))
            for y, d in days.items():
                if d < 365:
                    warnings.append(f"{name} {y}: aðeins {d} dagar taldir – árssumma ekki birt")
    return IngestResult(ds["id"], [(".pdf", path.read_bytes())], obs, new_geos=new_geos, warnings=warnings)
