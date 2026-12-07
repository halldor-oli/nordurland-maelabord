"""Tekjumat skemmtiferðaskipa á Norðurlandi: rými (DOKK) × nýting × hlutfall í landi × útgjöld á farþega (RMF).

Niðurstaðan er áætlun byggð á forsendum í config/skemmtiskip.yaml, ekki mæling.
"""
from __future__ import annotations

import yaml

from .config import CONFIG


def build(conn) -> dict | None:
    cfg = yaml.safe_load((CONFIG / "skemmtiskip.yaml").read_text(encoding="utf-8"))
    sp = cfg["spending"]
    by, bm = sp["price_base"].split("-")
    cpi = dict(conn.execute("""SELECT to_char(period,'YYYY-MM'), value FROM mart.obs WHERE dataset_id=%s
                               AND value IS NOT NULL""", (sp["cpi_dataset"],)).fetchall())
    if not cpi:
        return None
    last_cpi_p = max(cpi)
    factor = cpi[last_cpi_p] / cpi[f"{by}-{bm}"]
    rows = conn.execute("""SELECT o.geo_id, o.geo_name, extract(year from o.period)::int y, o.measure, o.dims->>'booking' b, sum(o.value)
                           FROM mart.obs o WHERE o.dataset_id='dokk.calls' AND o.in_north AND o.value IS NOT NULL
                           GROUP BY 1,2,3,4,5""").fetchall()
    ports: dict = {}
    for g, name, y, m, b, v in rows:
        e = ports.setdefault(g, {"name": name, "y": {}}).get("y").setdefault(y, {})
        e.setdefault(b, {})[m] = float(v)
    occ, ash = cfg["occupancy"]["value"], cfg["ashore_share"]["value"]
    out_ports, years = [], {}
    for g, p in ports.items():
        s = sp["ports"].get(g, sp["default"])
        spend = s["isk"] * factor
        py = {}
        for y, bk in sorted(p["y"].items()):
            for b in ("completed", "scheduled"):
                d = bk.get(b)
                if not d or not d.get("ship_calls"):
                    continue
                cap = d.get("passenger_capacity") or None  # 0 = rými ekki skráð í bókun → óþekkt
                rec = {"booking": b, "calls": d["ship_calls"], "capacity": cap,
                       "pax": cap * occ if cap else None, "ashore": cap * occ * ash if cap else None,
                       "spend_isk": cap * occ * ash * spend if cap else None}
                py.setdefault(y, []).append(rec)
                t = years.setdefault((y, b), {"calls": 0, "capacity": 0, "spend_isk": 0, "cap_missing_calls": 0})
                t["calls"] += d["ship_calls"]
                if cap:
                    t["capacity"] += cap
                    t["spend_isk"] += rec["spend_isk"]
                else:
                    t["cap_missing_calls"] += d["ship_calls"]
        out_ports.append({"geo": g, "name": p["name"], "spend_per_pax": round(spend), "survey": s["survey"], "years": py})
    yr = []
    for (y, b), t in sorted(years.items()):
        complete = t["cap_missing_calls"] == 0
        yr.append({"y": y, "booking": b, "calls": t["calls"], "capacity": t["capacity"] or None,
                   "avg_size": t["capacity"] / t["calls"] if t["capacity"] and complete else None,
                   "pax": t["capacity"] * occ if complete and t["capacity"] else None,
                   "spend_isk": t["spend_isk"] if complete and t["capacity"] else None,
                   "cap_missing_calls": t["cap_missing_calls"]})
    return {"assumptions": {"occupancy": cfg["occupancy"], "ashore_share": cfg["ashore_share"],
                            "price_base": sp["price_base"], "price_to": last_cpi_p, "cpi_factor": round(factor, 4)},
            "capacity_note": cfg["capacity_note"], "years": yr,
            "ports": sorted(out_ports, key=lambda p: -sum((r["capacity"] or 0) for rs in p["years"].values() for r in rs)),
            "sources": cfg["sources"], "caveats": cfg["caveats"]}
