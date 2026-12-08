"""Google Trends – hlutfallslegur leitaráhugi á stöðum á Norðurlandi (Akureyri = 100).

Les CSV-skrár sem sóttar eru með niðurhalshnappi trends.google.com (sjá config/google_trends.yaml).
Trends gefur vísitölu (0–100) innan hvers samanburðar, ekki fjölda leita. Með Akureyri í öllum hópum
má umreikna alla staði á sama kvarða: vísitala = summa vikugilda staðar / summa vikugilda Akureyrar × 100.
"""
from __future__ import annotations

import csv
import datetime as dt
from pathlib import Path

import yaml


def _read(f: Path):
    rows = list(csv.reader(f.open(encoding="utf-8-sig")))
    h = [c.split(":")[0].strip() for c in rows[2]]
    out = []
    for r in rows[3:]:
        if not r or not r[0]:
            continue
        d = dt.date.fromisoformat(r[0])
        vals = [0.5 if v.strip() == "<1" else float(v or 0) for v in r[1:]]
        out.append((d, dict(zip(h[1:], vals))))
    return out


def build(root: Path) -> dict | None:
    cf = root / "config" / "google_trends.yaml"
    dd = root / "data" / "manual" / "google_trends"
    if not cf.exists() or not dd.exists():
        return None
    cfg = yaml.safe_load(cf.read_text(encoding="utf-8"))
    idx12: dict[str, float] = {}
    first = last = None
    for f in sorted(dd.glob("12m_*.csv")):
        data = _read(f)
        if not data:
            continue
        first = min(first or data[0][0], data[0][0]); last = max(last or data[-1][0], data[-1][0])
        base = sum(v.get("Akureyri", 0) for _, v in data)
        for term in data[0][1]:
            idx12[term] = sum(v.get(term, 0) for _, v in data) / base * 100 if base else None
    # 5 ár: vetrarhlutfall og þróun vetraráhuga (nóv.–mars) fyrir hvert leitarorð, á kvarða Akureyrar í sama hópi
    winters: dict[str, dict[str, float]] = {}
    ak_w: dict[str, float] = {}
    for f in sorted(dd.glob("5y_*.csv")):
        data = _read(f)
        for term in data[0][1]:
            w, nw = {}, {}
            for d, v in data:
                if d.month in (11, 12, 1, 2, 3):
                    s = f"{d.year}-{str(d.year + 1)[2:]}" if d.month >= 11 else f"{d.year - 1}-{str(d.year)[2:]}"
                    w[s] = w.get(s, 0) + v.get(term, 0)
                    nw[s] = nw.get(s, 0) + 1
            w = {s: x for s, x in w.items() if nw[s] >= 20}  # aðeins heilir vetur (um 21 vika)
            tot = sum(v.get(term, 0) for _, v in data)
            winters.setdefault(term, {}).update({"_tot": tot, **w})
            if term == "Akureyri":
                ak_w = w
    out = []
    for name, c in cfg["stadir"].items():
        terms = c["ord"]
        v = sum(idx12.get(t) or 0 for t in terms) if any(t in idx12 for t in terms) else None
        w0 = winters.get(terms[0], {})
        seasons = sorted(k for k in w0 if not k.startswith("_"))
        full = seasons
        trend = None
        if len(full) >= 2 and w0.get(full[0]) and w0.get("_tot", 0) / 260 >= 1:
            trend = {"from": full[0], "to": full[-1], "ch": w0[full[-1]] / w0[full[0]] - 1}
        wshare = None
        if w0.get("_tot", 0) / 260 >= 1:
            ws = sum(w0[s] for s in seasons)
            wshare = ws / w0["_tot"]
        out.append({"nafn": name, "ord": terms, "idx": v, "tvirætt": c.get("tvirætt"), "winter_trend": trend, "winter_share_5y": wshare})
    return {"sott": str(cfg.get("sott")), "fra": str(first), "til": str(last), "places": out,
            "akureyri_winter": {k: v for k, v in ak_w.items()},
            "method": "Google Trends, leit um allan heim, vefleit. Vísitala = leitaráhugi síðustu 12 mánuði sem hlutfall af Akureyri (=100); "
                      "enskur og íslenskur ritháttur lagður saman. Trends gefur hlutfallstölur, ekki fjölda leita; staðir undir u.þ.b. 1 ná varla mælanlegu magni."}
