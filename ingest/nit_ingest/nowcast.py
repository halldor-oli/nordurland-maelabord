"""„Hvernig endar 2026?“ – samantekt vísa og flugframboð.

Fyrir hvern vísi: tala ársins til þessa (sömu mánuðir og í fyrra), breyting, og áætluð ársniðurstaða.
Aðferðir:
  - hótelgistinætur: raun + spálíkan (forecast.point) með óvissubili
  - aðrir vísar: „hlutfallsaðferð“ – ársheild fyrra árs × (ár til þessa / sama tímabil í fyrra);
    gerir ráð fyrir að það sem eftir er ársins þróist eins og árið hingað til.
Flugframboð: sæti í beinu millilandaflugi um Akureyri reiknuð úr config/flugframbod.yaml.
"""
from __future__ import annotations

import datetime as dt

import yaml

from .config import CONFIG

MON = ["jan", "feb", "mars", "apríl", "maí", "júní", "júlí", "ág", "sept", "okt", "nóv", "des"]


def _m(conn, sql, args=()):
    return {(p.year, p.month): float(v) for p, v in conn.execute(sql, args).fetchall()}


def _ratio_indicator(name, unit, m, src, note=None):
    ys = sorted({k[0] for k in m})
    if 2026 not in ys or 2025 not in ys:
        return None
    last = max(k[1] for k in m if k[0] == 2026)
    a = sum(m.get((2026, i), 0) for i in range(1, last + 1))
    b = sum(m.get((2025, i), 0) for i in range(1, last + 1))
    full = sum(m.get((2025, i), 0) for i in range(1, 13)) if all((2025, i) in m for i in range(1, 13)) else None
    if not b:
        return None
    proj = full * a / b if full and last < 12 else (a if last == 12 else None)
    return {"name": name, "unit": unit, "months": last, "period": f"jan.–{MON[last-1]}.", "ytd2026": a, "ytd2025": b,
            "ch": a / b - 1, "full2025": full, "proj2026": proj, "method": "hlutfallsaðferð" if last < 12 else "raun",
            "source": src, "note": note}


def flight_supply() -> dict:
    cfg = yaml.safe_load((CONFIG / "flugframbod.yaml").read_text(encoding="utf-8"))
    seats = cfg["seats_per_flight"]
    out_routes = set(cfg["assumptions"].get("outbound_routes", []))
    by_season, by_month = {}, {}
    rows = []
    for r in cfg["routes"]:
        s, e = r["start"], r["end"]
        s = s if isinstance(s, dt.date) else dt.date.fromisoformat(str(s))
        e = e if isinstance(e, dt.date) else dt.date.fromisoformat(str(e))
        weeks = ((e - s).days // 7) + 1
        flights = int(r.get("flights") or weeks * r["per_week"])   # „flights“ = staðfestur heildarfjöldi ferða, ef gefinn
        st = flights * seats[r["carrier"]] * 2   # sæti í báðar áttir
        inbound = flights * seats[r["carrier"]]
        rows.append({**{k: (str(v) if isinstance(v, dt.date) else v) for k, v in r.items()},
                     "flights": flights, "seats_two_way": st, "inbound_seats": inbound, "outbound_route": r["route"] in out_routes})
        if r["route"] in out_routes:
            continue
        by_season[r["season"]] = by_season.get(r["season"], 0) + inbound
        d, left = s, flights
        while d <= e and left > 0:  # skipta ferðum á mánuði (vikulega frá upphafi þar til ferðafjölda er náð)
            n = min(r["per_week"], left)
            key = f"{d.year}-{d.month:02d}"
            by_month[key] = by_month.get(key, 0) + n * seats[r["carrier"]]
            left -= n
            d += dt.timedelta(days=7)
    yr = {}
    for k, v in by_month.items():
        yr[k[:4]] = yr.get(k[:4], 0) + v
    return {"routes": rows, "inbound_seats_by_season": by_season, "inbound_seats_by_month": dict(sorted(by_month.items())),
            "inbound_seats_by_year": yr, "assumptions": cfg["assumptions"], "seats_per_flight": seats,
            "sources": cfg["sources"], "updated": str(cfg.get("updated"))}


def build(conn) -> dict:
    ind = []
    # hótelgistinætur: raun + spá
    act = _m(conn, """SELECT period, max(value) FROM mart.obs_with_north WHERE geo_id='nordurland' AND dataset_id='hagstofa.SAM01102'
                     AND dims->>'nationality'='Alls' AND grain='month' AND value IS NOT NULL GROUP BY 1""")
    fc = conn.execute("""SELECT p.period, p.mean, p.lo80, p.hi80 FROM forecast.point p JOIN forecast.run r ON r.id=p.run_id
                        WHERE r.id=(SELECT max(id) FROM forecast.run WHERE model LIKE 'ensemble%%')""").fetchall()
    h = _ratio_indicator("Hótelgistinætur á Norðurlandi", "gistinætur", act, "Hagstofa SAM01102")
    if h:
        f26 = [(p, m, lo, hi) for p, m, lo, hi in fc if p.year == 2026]
        a = sum(v for (y, _), v in act.items() if y == 2026)
        h.update(proj2026=a + sum(x[1] for x in f26), lo80=a + sum(x[2] for x in f26), hi80=a + sum(x[3] for x in f26),
                 method="raun + spálíkan")
        ind.append(h)
    allt = conn.execute("""SELECT sum(mean) FROM forecast.point p JOIN forecast.run r ON r.id=p.run_id
                          WHERE r.id=(SELECT max(id) FROM forecast.run WHERE model LIKE 'ratio_to_hotel%%') AND extract(year from period)=2026""").fetchone()[0]
    if allt:
        ind.append({"name": "Gistinætur allra tegunda (áætlun)", "unit": "gistinætur", "proj2026": float(allt),
                    "full2025": None, "method": "hótel ÷ hlutur hótela 2025", "source": "Hagstofa SAM01102/SAM01601"})
    aey = _m(conn, """SELECT period, max(value) FROM mart.obs WHERE dataset_id='isavia.monthly' AND geo_id='airport.AEY'
                      AND measure='passengers' AND grain='month' AND value IS NOT NULL GROUP BY 1""")
    ind.append(_ratio_indicator("Farþegar um Akureyrarflugvöll", "farþegar", aey, "Isavia – mánaðarskýrslur"))
    kef = _m(conn, """SELECT period, max(value) FROM mart.obs WHERE dataset_id='hagstofa.SAM02001' AND dims->>'nationality'='Útlendingar alls'
                      AND grain='month' AND value IS NOT NULL GROUP BY 1""")
    ind.append(_ratio_indicator("Erlendir brottfararfarþegar um Keflavík", "farþegar", kef, "Ferðamálastofa/Hagstofa SAM02001",
                                "Isavia áætlar um 2,30 milljónir erlendra ferðamanna 2026."))
    # Teljarar á einstökum stöðum: staður-mánuður þar sem 2026 er undir 20% eða yfir 5× sama mánaðar 2025
    # er líklega bilun í teljara (t.d. Hvítserkur feb.–mars 2026) og er tekinn út úr BÁÐUM árum.
    rows = conn.execute("""SELECT o.geo_id, o.period, o.value FROM mart.obs o JOIN core.geo g ON g.id=o.geo_id
                      WHERE o.dataset_id='fms.teljarar' AND g.in_north AND o.grain='month' AND o.status<>'provisional'
                        AND o.value IS NOT NULL AND extract(year from o.period) IN (2025, 2026) AND o.geo_id IN (
                        SELECT geo_id FROM mart.obs WHERE dataset_id='fms.teljarar' AND extract(year from period)=2025 GROUP BY 1 HAVING count(*)=12)""").fetchall()
    sv = {(g, p.year, p.month): float(v) for g, p, v in rows}
    drop = {(g, mo) for (g, y, mo), v in sv.items() if y == 2026 and (sv.get((g, 2025, mo)) or 0) > 0
            and not (0.2 <= v / sv[(g, 2025, mo)] <= 5)}
    fms: dict = {}
    for (g, y, mo), v in sv.items():
        if (g, mo) in drop:
            continue
        fms[(y, mo)] = fms.get((y, mo), 0.0) + v
    ind.append(_ratio_indicator("Gestir á talningarstöðum Ferðamálastofu (Norðurland)", "heimsóknir", fms, "Ferðamálastofa – teljarar",
                                f"Aðeins staðir með talningu alla 12 mánuði 2025. {len(drop)} staður-mánuðir með líklegri teljarabilun "
                                f"(2026 undir 20% eða yfir 5× sama mánaðar 2025) teknir út úr báðum árum."))
    lyk = _m(conn, """SELECT period, sum(value) FROM mart.obs WHERE dataset_id='vegagerdin.lykilteljarar' AND measure='vehicles'
                      AND geo_id IN ('lyk.1-j1','lyk.1-k7','lyk.1-p2','lyk.1-q9','lyk.1-r3') AND grain='month' GROUP BY 1""")
    ind.append(_ratio_indicator("Umferð á lykilteljurum á Norðurlandi", "ökutæki/dag (summa)", lyk, "Vegagerðin – Hringvegur"))
    jobs = _m(conn, """SELECT period, max(value) FROM mart.obs_with_north WHERE dataset_id='hagstofa.TEK02004' AND measure='wage_earners'
                       AND geo_id='nordurland' AND dims->>'industry_group'='Einkennandi greinar ferðaþjónustu' AND grain='month' GROUP BY 1""")
    j = _ratio_indicator("Launþegar í ferðaþjónustu á Norðurlandi", "launþegar (mánaðarsumma)", jobs, "Hagstofa TEK02004")
    if j:
        j.update(proj2026=None, note="Meðalfjöldi á mánuði: " + f"{j['ytd2026']/j['months']:.0f}" + " (2026) á móti " + f"{j['ytd2025']/j['months']:.0f}" + " (2025)")
    ind.append(j)
    cr = conn.execute("""SELECT extract(year from period)::int, sum(value) FROM mart.obs o JOIN core.geo g ON g.id=o.geo_id
                        WHERE dataset_id='dokk.calls' AND measure='ship_calls' AND g.in_north AND extract(year from period) IN (2025,2026)
                        GROUP BY 1""").fetchall()
    if len(cr) == 2:
        d = {y: float(v) for y, v in cr}
        ind.append({"name": "Skipakomur á norðlenskar hafnir", "unit": "komur", "ytd2026": d[2026], "ytd2025": d[2025],
                    "ch": d[2026] / d[2025] - 1, "full2025": d[2025], "proj2026": d[2026], "period": "árið", "method": "raun (vertíð lokið)",
                    "source": "DOKK"})
    return {"indicators": [i for i in ind if i], "flight_supply": flight_supply()}
