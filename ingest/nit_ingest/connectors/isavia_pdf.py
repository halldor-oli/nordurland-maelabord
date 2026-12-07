"""Þáttar mánaðarskýrslur Isavia („Monthly report – Traffic statistics / summary“, PDF).

Slóðir skýrslnanna breytast hverju sinni, svo skrár eru lagðar í `data/inbox/isavia/`
(handvirkt eða með sérskriftu) og þetta tengi les allar skrár þar. Hver skýrsla gefur
mánuðinn og sama mánuð árið áður fyrir farþega, hreyfingar og frakt.
"""
from __future__ import annotations

import datetime as dt
import re
from pathlib import Path

import pdfplumber

from ..config import DATA, ROOT
from ..model import IngestResult, Obs, SeriesKey, month_index

SECTIONS = {"Passengers": ("passengers", "count"), "Movements": ("movements", "count"),
            "Cargo & Mail": ("cargo_mail", "tonnes")}
AIRPORTS = {"Keflavik": "airport.KEF", "Reykjavik": "airport.RKV", "Akureyri": "airport.AEY",
            "Egilsstadir": "airport.EGS"}
LINE = re.compile(r"^(Keflavik|Reykjavik|Akureyri|Egilsstadir)\s+([-\d.,]+)\s+([-\d.,]+)\s+(-?[\d.,]+)%", re.I)
MONTHS_EN = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
FILE_MONTHS = {"jan": 1, "feb": 2, "mar": 3, "apr": 4, "mai": 5, "jun": 6, "jul": 7, "agu": 8, "sep": 9,
               "okt": 10, "nov": 11, "des": 12}


def _num(s: str, decimal: str = ",") -> float:
    """Isavia hefur notað bæði íslenskt (1.234,5) og enskt (1,234.5) talnasnið."""
    if decimal == ",":
        return float(s.replace(".", "").replace(",", "."))
    return float(s.replace(",", ""))


def _month_year(text: str, name: str) -> tuple[int, int]:
    head = " ".join(text.splitlines()[:6]).lower()
    yr = re.search(r"\b(20\d\d)\s+(20\d\d)\s+change", text, re.I)
    month = None
    for i, m in enumerate(MONTHS_EN):
        if re.search(rf"\b{m}[a-z]*\b", head.replace("year to date", "")):
            month = i + 1
            break
    if month is None:  # varaleið: skráarheitið (01-jan-2014-…, 10-2017-…)
        mm = re.match(r"(\d\d)-", name)
        month = int(mm.group(1)) if mm else None
    if not (yr and month):
        raise ValueError(f"{name}: fann ekki mánuð í skýrslu")
    return month, int(yr.group(1))


def parse_pdf(path: Path) -> tuple[dt.date, list[tuple[str, str, str, dt.date, float]]]:
    with pdfplumber.open(path) as pdf:
        text = "\n".join(p.extract_text() or "" for p in pdf.pages)
    month, year = _month_year(text, path.name)
    cur, prev = dt.date(year, month, 1), dt.date(year - 1, month, 1)
    rows, section = [], None
    dec = "," if re.search(r"\d,\d%", text) else "."
    for line in text.splitlines():
        s = line.strip()
        for key in SECTIONS:
            if s.lower().startswith(key.split()[0].lower()):
                section = key
        if s.lower().startswith("reykjavik control area"):
            section = None
        mm = LINE.match(s)
        if section and mm:
            measure, unit = SECTIONS[section]
            ap = AIRPORTS[mm.group(1).capitalize()]
            rows.append((measure, unit, ap, cur, _num(mm.group(2), dec)))
            rows.append((measure, unit, ap, prev, _num(mm.group(3), dec)))
    if not any(r[2] == "airport.AEY" and r[0] == "passengers" for r in rows):
        raise ValueError(f"{path.name}: engin Akureyrarlína fannst – snið skýrslu gæti hafa breyst")
    return cur, rows


LIST_URL = "https://www.innanlandsflugvellir.is/innanlandsflugvellir/um-okkur/flugtolur"


def download(folder: Path) -> None:
    """Sækir allar mánaðarskýrslur sem birtar eru á flugtölusíðu Isavia (frá 2014)."""
    from ..webfetch import page_links, sync
    # allar PDF-skrár síðunnar: flestar heita *tolur-fyrir-vefsiduna*, en nokkrar hafa önnur heiti
    # (t.d. isavia-april-flugtolur-2023.pdf). Þáttarinn hafnar skrám sem ekki eru mánaðarskýrslur.
    links = page_links(LIST_URL, r'href="(/media/[^"]+\.pdf)"')
    sync(folder, [(l, "https://www.innanlandsflugvellir.is" + l, l.rsplit("/", 1)[-1]) for l in links])


def run(ds: dict, geo, source_id: str = "isavia") -> IngestResult:
    inbox = ROOT / ds["ingest"].get("inbox", "data/inbox/isavia")
    if not inbox.is_absolute():
        inbox = ROOT / inbox
    warnings = []
    if ds["ingest"].get("download", True):
        try:
            download(inbox / "auto")
        except Exception as e:  # noqa: BLE001 – vefur niðri: lesum það sem til er
            warnings.append(f"Niðurhal mistókst: {e}")
    files = sorted(p for p in inbox.rglob("*.pdf") if not p.name.startswith("flugtolur"))
    obs, raws = [], []
    by_key: dict[tuple, tuple[dt.date, Obs]] = {}
    for f in files:
        try:
            report_month, rows = parse_pdf(f)
        except ValueError as e:
            warnings.append(str(e))
            continue
        raws.append((f".{f.stem}.pdf", f.read_bytes()))
        for measure, unit, ap, period, value in rows:
            o = Obs(SeriesKey.make(ds["id"], measure, unit), ap, period, "month", value)
            k = (measure, ap, period)
            # Nýrri skýrsla vinnur (t.d. endurskoðuð tala fyrra árs)
            if k not in by_key or by_key[k][0] < report_month:
                by_key[k] = (report_month, o)
    obs = [o for _, o in by_key.values()]
    return IngestResult(ds["id"], raws, obs, warnings=warnings)
