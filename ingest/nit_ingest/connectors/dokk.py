"""DOKK – bókunarkerfi hafna fyrir skemmtiferðaskip (portal.dokk.com).

Opna dagatalið sem hafnir fella inn á vefi sína kallar á /api/embed/calendar. Gögnin ná frá
apríl 2023 og innihalda líka bókaðar komur fram í tímann (2027–2029).

Mælikvarðar eftir höfn og mánuði (eftir komudegi í tímabelti hafnar):
  - ship_calls:          fjöldi skipakoma
  - passenger_capacity:  summa farþegarýmis skipanna (vessel_passengers) – HÁMARKSFJÖLDI, ekki raunfarþegar
  - turnarounds:         komur með farþegaskiptum
Vídd `booking`: 'completed' (brottför liðin þegar sótt var) eða 'scheduled' (bókað).
Bókaðar komur fá status 'estimate' því þær geta fallið niður.
"""
from __future__ import annotations

import datetime as dt
import json
import time
import urllib.request
from collections import defaultdict
from zoneinfo import ZoneInfo

from ..model import IngestResult, Obs, SeriesKey

API = "https://portal.dokk.com/api/embed/calendar?start_date={s}&end_date={e}&port=&location=&vessel="


def _month_ranges(first: dt.date, last: dt.date):
    y, m = first.year, first.month
    while (y, m) <= (last.year, last.month):
        start = dt.date(y, m, 1)
        nxt = dt.date(y + (m == 12), m % 12 + 1, 1)
        yield start, nxt - dt.timedelta(days=1)
        y, m = nxt.year, nxt.month


def run(ds: dict, geo, source_id: str = "dokk") -> IngestResult:
    spec = ds.get("ingest", {})
    first = dt.date.fromisoformat(spec.get("start", "2023-01-01"))
    last = dt.date(dt.date.today().year + spec.get("years_ahead", 3), 12, 31)
    now = dt.datetime.now(dt.timezone.utc)
    calls: dict[str, dict] = {}
    raws = []
    for s, e in _month_ranges(first, last):
        req = urllib.request.Request(API.format(s=s, e=e), headers={"User-Agent": "north-iceland-tourism-intelligence/0.1"})
        for attempt in range(3):
            try:
                raw = urllib.request.urlopen(req, timeout=120).read()
                break
            except Exception:  # noqa: BLE001
                if attempt == 2:
                    raise
                time.sleep(5)
        raws.append((f".{s:%Y-%m}.json", raw))
        for c in json.loads(raw):
            if c.get("port_country_code") == "IS":
                calls[c["id"]] = c          # sama koma getur birst í tveimur mánuðum
        time.sleep(0.5)

    agg = defaultdict(lambda: defaultdict(float))
    unmapped, warnings = set(), []
    for c in calls.values():
        gid = geo.resolve(c["port_name"], "dokk")
        if gid is None:
            unmapped.add(c["port_name"])
            continue
        tz = ZoneInfo(c.get("port_time_zone") or "Atlantic/Reykjavik")
        arr = dt.datetime.fromisoformat(c["arrival"].replace("Z", "+00:00"))
        dep = dt.datetime.fromisoformat((c.get("departure") or c["arrival"]).replace("Z", "+00:00"))
        month = arr.astimezone(tz).date().replace(day=1)
        booking = "completed" if dep < now else "scheduled"
        k = (gid, month, booking)
        agg[k]["ship_calls"] += 1
        agg[k]["turnarounds"] += 1 if c.get("turn_around") else 0
        if c.get("vessel_passengers") is not None:
            agg[k]["passenger_capacity"] += c["vessel_passengers"]
        else:
            agg[k]["capacity_missing"] += 1

    obs = []
    units = {"ship_calls": "count", "turnarounds": "count", "passenger_capacity": "count"}
    for (gid, month, booking), vals in agg.items():
        status = "measured" if booking == "completed" else "estimate"
        for m, unit in units.items():
            v, st = vals.get(m, 0.0), status
            # Farþegarými sem vantar á einhverri komu: summan væri vanmat, svo gildið er 'unavailable'
            if m == "passenger_capacity" and vals.get("capacity_missing"):
                v, st = None, "unavailable"
            obs.append(Obs(SeriesKey.make(ds["id"], m, unit, {"booking": booking}), gid, month, "month", v, st))
        if vals.get("capacity_missing"):
            warnings.append(f"{gid} {month:%Y-%m}: {int(vals['capacity_missing'])} komur án farþegarýmis")
    if unmapped:
        warnings.append(f"Hafnir án landfræðieiningar (sleppt): {sorted(unmapped)}")
    return IngestResult(ds["id"], raws, obs, warnings=warnings[:20])
