"""Sameiginleg gagnaskipan fyrir öll tengi."""
from __future__ import annotations

import datetime as dt
import json
from dataclasses import dataclass, field

MONTHS_IS = ["janúar", "febrúar", "mars", "apríl", "maí", "júní", "júlí", "ágúst",
             "september", "október", "nóvember", "desember"]
MONTHS_EN = ["january", "february", "march", "april", "may", "june", "july", "august",
             "september", "october", "november", "december"]


@dataclass(frozen=True)
class SeriesKey:
    dataset_id: str
    measure: str
    unit: str
    dims: str = "{}"           # JSON með röðuðum lyklum

    @staticmethod
    def make(dataset_id, measure, unit, dims: dict | None = None) -> "SeriesKey":
        return SeriesKey(dataset_id, measure, unit, json.dumps(dims or {}, ensure_ascii=False, sort_keys=True))


@dataclass
class Obs:
    series: SeriesKey
    geo_id: str
    period: dt.date
    grain: str               # day | month | bimonth | quarter | year
    value: float | None
    status: str = "measured"  # measured | provisional | estimate | forecast | unavailable


@dataclass
class IngestResult:
    dataset_id: str
    raw_files: list[tuple[str, bytes]]          # (viðskeyti, innihald)
    observations: list[Obs]
    new_geos: list = field(default_factory=list)  # Geo-hlutir sem tengið bjó til (t.d. mælistöðvar)
    publisher_updated_at: str | None = None
    warnings: list[str] = field(default_factory=list)


def month_index(label: str) -> int | None:
    """'Janúar' -> 1; 'Allir'/'Alls' -> None (ár í heild)."""
    s = label.strip().casefold()
    if s in MONTHS_IS:
        return MONTHS_IS.index(s) + 1
    if s in MONTHS_EN:
        return MONTHS_EN.index(s) + 1
    return None


def parse_yearmonth(label: str) -> dt.date:
    """'2015M01' -> 2015-01-01. Stjarna (t.d. '2026M09*', bráðabirgðatala hjá Statistics Finland) hunsuð."""
    y, m = label.strip().rstrip("*").split("M")
    return dt.date(int(y), int(m), 1)
