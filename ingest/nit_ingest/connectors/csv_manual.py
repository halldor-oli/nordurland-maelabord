"""Les handskráðar, birtar tölur úr data/manual/<dataset_id>.csv.

Hver lína verður að vísa á heimild (dálkurinn `source`). Notað fyrir tölur úr PDF-skýrslum
sem ekki er hægt að þátta áreiðanlega. Gildi sem vantar eru skráð með tómu value og status=unavailable.
"""
from __future__ import annotations

import csv
import datetime as dt

from ..config import DATA
from ..model import IngestResult, Obs, SeriesKey


def run(ds: dict, geo, source_id: str = "*") -> IngestResult:
    path = DATA / "manual" / f"{ds['id']}.csv"
    raw = path.read_bytes()
    obs, warnings = [], []
    for i, r in enumerate(csv.DictReader(raw.decode("utf-8").splitlines()), start=2):
        if not r.get("source"):
            warnings.append(f"lína {i}: heimild vantar – sleppt")
            continue
        v = r["value"].strip()
        obs.append(Obs(SeriesKey.make(ds["id"], r["measure"], r["unit"]), r["geo_id"],
                       dt.date.fromisoformat(r["period"]), r["grain"], float(v) if v else None,
                       r.get("status") or ("measured" if v else "unavailable")))
    return IngestResult(ds["id"], [(".csv", raw)], obs, warnings=warnings)
