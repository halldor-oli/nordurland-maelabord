"""Almennt PXWeb-tengi sem keyrir eftir `ingest`-hluta í sources.yaml."""
from __future__ import annotations

import datetime as dt
import json

from .. import pxweb
from ..model import IngestResult, Obs, SeriesKey, month_index, parse_yearmonth


def _period(labels: dict, tspec: dict) -> tuple[dt.date, str] | None:
    if "yearmonth" in tspec:
        return parse_yearmonth(labels[tspec["yearmonth"]]), "month"
    year = int(labels[tspec["year"]])
    if "bimonth" in tspec:  # tveggja mánaða VSK-tímabil: Jan.-feb. = 1 … Nóv.-des. = 6
        order = tspec.get("bimonth_order") or ["Jan.-feb.", "Mars-apríl", "Maí-júní", "Júlí-ágúst", "Sept.-okt.", "Nóv.-des."]
        lab = labels[tspec["bimonth"]]
        if lab not in order:
            return None
        return dt.date(year, 2 * order.index(lab) + 1, 1), "bimonth"
    if "month" in tspec:
        m = month_index(labels[tspec["month"]])
        if m is None:
            return dt.date(year, 1, 1), "year"
        return dt.date(year, m, 1), "month"
    return dt.date(year, 1, 1), "year"


def run(ds: dict, geo, source_id: str = "hagstofa") -> IngestResult:
    spec = ds["ingest"]
    meta, raws = pxweb.fetch(ds["url"], spec.get("select", {}))
    obs: list[Obs] = []
    warnings: list[str] = []
    unmapped: set[str] = set()
    measures = spec.get("measures", {})
    units = spec.get("units", {})
    dims_map = spec.get("dims", {})

    for raw in raws:
        js = json.loads(raw)
        for labels, value, status in pxweb.iter_rows(js):
            if "geo_fixed" in spec:  # landstafla án landfræðibreytu
                geo_label, geo_id = spec["geo_fixed"], spec["geo_fixed"]
            else:
                geo_label = labels[spec["geo_var"]]
                geo_id = geo.resolve(geo_label, source_id)
            if geo_id is None:
                unmapped.add(geo_label)
                continue
            if "measure_var" in spec:
                mlabel = labels[spec["measure_var"]]
                measure = measures.get(mlabel)
                if measure is None:
                    continue
            else:
                measure = spec["measure"]
            unit = units.get(measure, spec.get("unit", "count"))
            dims = {dims_map[k]: labels[k] for k in dims_map}
            p = _period(labels, spec["time"])
            if p is None:
                continue
            period, grain = p
            st = "measured" if value is not None else "unavailable"
            obs.append(Obs(SeriesKey.make(ds["id"], measure, unit, dims), geo_id, period, grain,
                           float(value) if value is not None else None, st))

    # Bráðabirgðamerking síðustu mánaða
    months = [o.period for o in obs if o.grain == "month" and o.value is not None]
    if months:
        last = max(months)
        n_prov = spec.get("provisional_months") or 0
        idx = last.year * 12 + last.month - 1 - n_prov
        cutoff = dt.date(idx // 12, idx % 12 + 1, 1)
        for o in obs:
            if o.status != "measured":
                continue
            if o.grain == "month" and n_prov and o.period > cutoff:
                o.status = "provisional"
            # Árssumma fyrir ár sem er ekki lokið er hlutasumma – merkt bráðabirgða
            if o.grain == "year" and o.period.year == last.year and last.month < 12:
                o.status = "provisional"

    if unmapped:
        warnings.append(f"Óþekkt landfræðiheiti sleppt: {sorted(unmapped)[:10]}")
    return IngestResult(ds["id"], [(".json", r) for r in raws], obs,
                        publisher_updated_at=meta.get("updated"), warnings=warnings)
