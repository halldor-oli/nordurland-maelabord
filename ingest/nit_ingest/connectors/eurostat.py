"""Almennt Eurostat-tengi (Statistics API 1.0, JSON-stat 2.0).

ingest-skilgreining í sources.yaml:
  dataset: tour_occ_nin3
  params: {freq: A, unit: NR, nace_r2: I551-I553, c_resid: [TOTAL, FOR, DOM], geo: [SE332, FI1D7]}
  geo_dim: geo              # vídd sem varpast á landfræðiauðkenni (alias source: eurostat)
  measure: overnight_stays
  unit: count
  dims: {c_resid: residence} # Eurostat-vídd -> nafn víddar hjá okkur
  since: 2015
"""
from __future__ import annotations

import datetime as dt
import itertools
import json
import urllib.parse
import urllib.request

from ..model import IngestResult, Obs, SeriesKey

BASE = "https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/"


def _url(spec: dict) -> str:
    q = [("format", "JSON"), ("lang", "EN")]
    for k, v in spec.get("params", {}).items():
        for x in (v if isinstance(v, list) else [v]):
            q.append((k, str(x)))
    if spec.get("since"):
        q.append(("sinceTimePeriod", str(spec["since"])))
    return BASE + spec["dataset"] + "?" + urllib.parse.urlencode(q)


def run(ds: dict, geo, source_id: str = "eurostat") -> IngestResult:
    spec = ds["ingest"]
    url = _url(spec)
    raw = urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=180).read()
    js = json.loads(raw)
    ids, sizes = js["id"], js["size"]
    cats = [sorted(js["dimension"][d]["category"]["index"].items(), key=lambda kv: kv[1]) for d in ids]
    values, status = js.get("value", {}), js.get("status", {})
    gdim = spec.get("geo_dim", "geo")
    dmap = spec.get("dims", {})
    obs, unmapped = [], set()
    for flat, combo in enumerate(itertools.product(*[[c for c, _ in cs] for cs in cats])):
        lab = dict(zip(ids, combo))
        gid = geo.resolve(lab[gdim], "eurostat")
        if gid is None:
            unmapped.add(lab[gdim])
            continue
        t = lab["time"]
        if "M" in t:
            period, grain = dt.date(int(t[:4]), int(t[5:7]), 1), "month"
        elif "-" in t:
            period, grain = dt.date(int(t[:4]), int(t[5:7]), 1), "month"
        else:
            period, grain = dt.date(int(t), 1, 1), "year"
        v = values.get(str(flat))
        flag = status.get(str(flat), "")
        st = "unavailable" if v is None else ("provisional" if "p" in flag else ("estimate" if "e" in flag else "measured"))
        dims = {dmap[k]: lab[k] for k in dmap}
        obs.append(Obs(SeriesKey.make(ds["id"], spec["measure"], spec.get("unit", "count"), dims), gid, period, grain,
                       float(v) if v is not None else None, st))
    warnings = [f"Óþekkt landfræðiheiti sleppt: {sorted(unmapped)[:10]}"] if unmapped else []
    return IngestResult(ds["id"], [(".json", raw)], obs, publisher_updated_at=js.get("updated"), warnings=warnings)
