"""Flytur greiningarlag úr PostgreSQL í JSON fyrir kyrrstætt mælaborð (web/data/dashboard.json).

Mælaborðið þarf þá engan þjón: hver keyrsla innsöfnunar endar á þessum útflutningi og
skrárnar eru afritaðar á hvaða vefhýsingu sem er.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import sys
from pathlib import Path

import psycopg

from .config import ROOT

Q = {
    "nights_monthly": """
        SELECT geo_id, nationality, measure, to_char(period,'YYYY-MM') p, value, status
        FROM mart.accommodation_monthly
        WHERE dataset_id='hagstofa.SAM01601' AND geo_id IN ('nordurland','nv','ne','is')
          AND nationality IN ('Alls','Ísland','Útlendingar') AND value IS NOT NULL
        ORDER BY period""",
    "nights_by_nationality_year": """
        SELECT geo_id, nationality, year, value FROM mart.accommodation_yearly
        WHERE dataset_id='hagstofa.SAM01601' AND measure='overnight_stays' AND geo_id IN ('nordurland','is')
          AND months=12 AND year >= 2010 AND value IS NOT NULL""",
    "hotel_monthly": """
        SELECT geo_id, dims->>'nationality' nationality, to_char(period,'YYYY-MM') p, value, status
        FROM mart.obs WHERE dataset_id='hagstofa.SAM01102' AND grain='month' AND geo_id IN ('nordurland','is')
          AND value IS NOT NULL ORDER BY period""",
    "municipality_yearly": """
        SELECT o.geo_id, o.geo_name, g.parent_id region, extract(year from o.period)::int y, o.measure,
               o.dims->>'nationality' nationality, o.value, o.status
        FROM mart.obs o JOIN core.geo g ON g.id=o.geo_id
        WHERE o.dataset_id='hagstofa.SAM01603' AND o.grain='year' AND o.geo_id LIKE 'mun.%'""",
    "municipality_monthly": """
        SELECT geo_id, to_char(period,'YYYY-MM') p, value FROM mart.obs
        WHERE dataset_id='hagstofa.SAM01603' AND grain='month' AND measure='overnight_stays'
          AND dims->>'nationality'='Alls' AND geo_id LIKE 'mun.%' AND period >= '2015-01-01' AND value IS NOT NULL""",
    "population": """
        SELECT geo_id, extract(year from period)::int y, value FROM mart.obs
        WHERE dataset_id='hagstofa.MAN02005' AND value IS NOT NULL""",
    "occupancy": """
        SELECT geo_id, measure, to_char(period,'YYYY-MM') p, value FROM mart.obs
        WHERE dataset_id='hagstofa.SAM01104' AND grain='month' AND geo_id IN ('nordurland','is')
          AND value IS NOT NULL ORDER BY period""",
    "supply": """
        SELECT geo_id, dims->>'accommodation_type' t, measure, to_char(period,'YYYY-MM') p, value FROM mart.obs_with_north
        WHERE dataset_id='hagstofa.SAM01602' AND geo_id IN ('nordurland','nv','ne','is') AND measure IN ('beds','rooms')
          AND value IS NOT NULL ORDER BY period""",
    "wages_monthly": """
        SELECT geo_id, dims->>'industry_group' grp, measure, to_char(period,'YYYY-MM') p, value FROM mart.obs_with_north
        WHERE dataset_id='hagstofa.TEK02004' AND measure IN ('wages','wage_earners') AND value IS NOT NULL ORDER BY period""",
    "flights": """
        SELECT dataset_id, measure, geo_id, to_char(period,'YYYY-MM') p, grain, value, status FROM mart.obs
        WHERE dataset_id IN ('isavia.annual','isavia.monthly') ORDER BY period""",
    "traffic": """
        SELECT o.geo_id, g.name_is, g.parent_id region, (g.notes::jsonb->>'key')::boolean is_key,
               to_char(o.period,'YYYY-MM-DD') d, sum(o.value) v, count(o.value) n_dirs, count(*) n_total
        FROM core.observation_latest o JOIN core.series s ON s.id=o.series_id JOIN core.geo g ON g.id=o.geo_id
        WHERE s.dataset_id='vegagerdin.umferdvika' AND g.in_north AND (s.dims->>'feature')='0'
        GROUP BY 1,2,3,4,5 ORDER BY 5""",
    "road_gates": """
        SELECT o.geo_id, o.geo_name, g.notes::jsonb->>'side' side, o.measure, extract(year from o.period)::int y, o.value
        FROM mart.obs o JOIN core.geo g ON g.id=o.geo_id
        WHERE o.dataset_id='vegagerdin.adu' AND o.value IS NOT NULL ORDER BY y""",
    "lykil_monthly": """
        SELECT geo_id, geo_name, to_char(period,'YYYY-MM') p, value, status FROM mart.obs
        WHERE dataset_id='vegagerdin.lykilteljarar' AND measure='vehicles' AND value IS NOT NULL ORDER BY period""",
    "region_index": """
        SELECT geo_id, extract(year from period)::int y, value,
               CASE WHEN period >= (SELECT max(period) FROM mart.obs WHERE dataset_id='vegagerdin.lykilteljarar' AND measure='traffic_index_2005') THEN 'provisional' ELSE status END status
        FROM mart.obs
        WHERE dataset_id='vegagerdin.lykilteljarar' AND measure='traffic_index_2005' ORDER BY y""",
    "cruise": """
        SELECT o.geo_id, o.geo_name, o.in_north, g.parent_id mun, o.measure, o.dims->>'booking' booking,
               to_char(o.period,'YYYY-MM') p, o.value, o.status
        FROM mart.obs o JOIN core.geo g ON g.id=o.geo_id WHERE o.dataset_id='dokk.calls' ORDER BY o.period""",
    "sites": """
        SELECT o.geo_id, o.geo_name, g.parent_id mun, o.dims->>'calibrated' calibrated, to_char(o.period,'YYYY-MM') p, o.value, o.status
        FROM mart.obs o JOIN core.geo g ON g.id=o.geo_id WHERE o.dataset_id='mn.teljarar_2017' ORDER BY o.period""",
    "fms_sites": """
        SELECT o.geo_id, o.geo_name, o.in_north, g.parent_id mun, m.name_is mun_name, to_char(o.period,'YYYY-MM') p, o.value, o.status
        FROM mart.obs o JOIN core.geo g ON g.id=o.geo_id LEFT JOIN core.geo m ON m.id=g.parent_id
        WHERE o.dataset_id='fms.teljarar' ORDER BY o.period""",
    "fc_points": """
        SELECT r.model, to_char(p.period,'YYYY-MM') p, p.mean, p.lo80, p.hi80, p.lo95, p.hi95
        FROM forecast.point p JOIN forecast.run r ON r.id=p.run_id
        WHERE r.id IN (SELECT max(id) FROM forecast.run GROUP BY model) ORDER BY 1,2""",
    "fc_runs": """
        SELECT model, created_at, backtest_mape, backtest_detail::text detail FROM forecast.run
        WHERE id IN (SELECT max(id) FROM forecast.run GROUP BY model)""",
    "fc_actual": """
        SELECT measure, to_char(period,'YYYY-MM') p, max(value) value, min(status) status FROM mart.obs_with_north
        WHERE geo_id='nordurland' AND dims->>'nationality'='Alls' AND grain='month' AND value IS NOT NULL
          AND measure IN ('hotel_overnight_stays','overnight_stays')
          AND dataset_id IN ('hagstofa.SAM01102','hagstofa.SAM01601') AND period >= '2017-01-01'
        GROUP BY 1,2 ORDER BY 1,2""",
    "fs_agg": """
        SELECT geo_id, measure, extract(year from period)::int y, value FROM mart.obs
        WHERE dataset_id='fms.framkvaemdasjodur' ORDER BY 1,2,3""",
    "datasets": """
        SELECT d.id, d.title, d.url, d.access_method, d.geo_level, d.time_grain, d.update_freq, d.automated,
               d.limitations, s.name source,
               r.finished_at, r.status, r.rows_loaded, r.publisher_updated_at,
               (SELECT to_char(max(o.period),'YYYY-MM-DD') FROM core.observation o JOIN core.series se ON se.id=o.series_id
                 WHERE se.dataset_id=d.id AND o.value IS NOT NULL) last_period
        FROM core.dataset d JOIN core.source s ON s.id=d.source_id
        LEFT JOIN LATERAL (SELECT * FROM core.ingest_run r WHERE r.dataset_id=d.id AND r.status IN ('ok','unchanged','failed')
                           ORDER BY r.started_at DESC LIMIT 1) r ON true
        ORDER BY d.automated DESC, d.id""",
}


def _jsonable(v):
    if isinstance(v, (dt.date, dt.datetime)):
        return v.isoformat()
    return v


def main() -> int:
    dsn = os.environ["DATABASE_URL"]
    out = Path(os.environ.get("NIT_WEB_DATA", ROOT / "web" / "data"))
    out.mkdir(parents=True, exist_ok=True)
    payload = {"generated_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")}
    with psycopg.connect(dsn) as conn, conn.cursor() as cur:
        for key, sql in Q.items():
            cur.execute(sql)
            cols = [c.name for c in cur.description]
            payload[key] = {"cols": cols, "rows": [[_jsonable(v) for v in r] for r in cur.fetchall()]}
    try:
        from . import competitiveness
        with psycopg.connect(dsn) as c2:
            payload["comp"] = json.loads(json.dumps(competitiveness.build(c2), default=float))
    except Exception as e:  # noqa: BLE001
        print(f"  ! samkeppnishæfni mistókst: {e}")
    try:
        from . import cruise_econ
        with psycopg.connect(dsn) as c4:
            payload["cruise_econ"] = json.loads(json.dumps(cruise_econ.build(c4), default=str))
    except Exception as e:  # noqa: BLE001
        print(f"  ! tekjumat skemmtiskipa mistókst: {e}")
    try:
        from . import nowcast
        with psycopg.connect(dsn) as c3:
            payload["nowcast"] = json.loads(json.dumps(nowcast.build(c3), default=str))
    except Exception as e:  # noqa: BLE001
        print(f"  ! nowcast mistókst: {e}")
    # Framkvæmdasjóður: verkefni (öll) og mörk norðlenskra sveitarfélaga fyrir kort
    fs = ROOT / "data" / "core" / "framkvaemdasjodur_verkefni.json"
    if fs.exists():
        proj = json.loads(fs.read_text(encoding="utf-8"))
        mun = json.loads((ROOT / "config" / "sveitarfelog.geojson").read_text(encoding="utf-8"))
        north = {"type": "FeatureCollection", "features": [f for f in mun["features"] if f["properties"]["north"]]}
        lap = ROOT / "data" / "core" / "landsaaetlun_verkefni.json"
        la = json.loads(lap.read_text(encoding="utf-8")) if lap.exists() else []
        (out / "framkvaemdasjodur.json").write_text(json.dumps({"projects": proj, "la_projects": la, "north_mun": north,
            "source": "Ferðamálastofa – Framkvæmdasjóður ferðamannastaða (ogc.gis.is, framkvsj_geom); mörk: Landmælingar Íslands IS 50V"},
            ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    rb = ROOT / "config" / "research_beint_akureyri.yaml"
    if rb.exists():
        import yaml
        payload["rmf_beint"] = yaml.safe_load(rb.read_text(encoding="utf-8"))
    # Ferðahegðunarkönnun Ferðamálastofu – nýjasta töflusett
    import re as _re
    tsets = sorted((ROOT / "data" / "manual" / "ferdamalastofa" / "konnun").glob("toflusett-*.xlsx"))
    if tsets:
        try:
            from . import fms_konnun
            ts = tsets[-1]
            payload["fms_konnun"] = fms_konnun.build(ts, int(_re.search(r"(\d{4})", ts.name).group(1)))
        except Exception as e:  # noqa: BLE001
            print(f"  ! ferðahegðunarkönnun mistókst: {e}")
    try:
        from . import place_search
        ps = place_search.build(ROOT)
        if ps:
            payload["place_search"] = ps
        from . import google_trends
        gt = google_trends.build(ROOT)
        if gt:
            payload["google_trends"] = gt
    except Exception as e:  # noqa: BLE001
        print(f"  ! leitargreining staða mistókst: {e}")
    tc = ROOT / "config" / "teljarastadir.yaml"
    if tc.exists():
        import yaml
        payload["site_coords"] = yaml.safe_load(tc.read_text(encoding="utf-8"))
    sk = ROOT / "config" / "skattforsendur.yaml"
    if sk.exists():
        import yaml
        cfg = yaml.safe_load(sk.read_text(encoding="utf-8"))
        with psycopg.connect(dsn) as c6:
            rows_ = c6.execute("""
                WITH w AS (SELECT extract(year from period)::int y, sum(value) wages, count(*) n,
                                  avg(NULL::numeric) e FROM mart.obs_with_north
                           WHERE dataset_id='hagstofa.TEK02004' AND geo_id='is' AND measure='wages'
                             AND dims->>'industry_group'='Einkennandi greinar ferðaþjónustu' AND value IS NOT NULL GROUP BY 1),
                     e AS (SELECT extract(year from period)::int y, avg(value) earners FROM mart.obs_with_north
                           WHERE dataset_id='hagstofa.TEK02004' AND geo_id='is' AND measure='wage_earners'
                             AND dims->>'industry_group'='Einkennandi greinar ferðaþjónustu' AND value IS NOT NULL GROUP BY 1),
                     v AS (SELECT extract(year from period)::int y, sum(value) vat, count(*) n FROM mart.obs_with_north
                           WHERE dataset_id='hagstofa.SAM08050' AND geo_id='is' AND dims->>'industry'='Alls' AND value IS NOT NULL GROUP BY 1)
                SELECT w.y, w.wages, v.vat, e.earners FROM w JOIN v USING (y) JOIN e USING (y)
                WHERE w.n=12 AND v.n=6 ORDER BY w.y DESC LIMIT 1""").fetchall()
        if rows_:
            y, wages, vat, earners = rows_[0]
            st = cfg["stadgreidsla"]
            mw = float(wages) * 1e6 / float(earners) / 12  # meðallaun á launþega á mánuði
            tax = min(mw, st["midthrep_mork"]) * st["threp"][0] + max(0, min(mw, st["hathrep_mork"]) - st["midthrep_mork"]) * st["threp"][1] \
                + max(0, mw - st["hathrep_mork"]) * st["threp"][2] - st["personuafslattur"]
            tax = max(tax, 0)
            utsvar = st["utsvar"] * mw
            cfg["laun"] = {"ar": y, "launahlutfall": float(wages) / float(vat), "medallaun_manadar": mw,
                           "virkt_utsvar": min(utsvar, tax) / mw, "virkur_tekjuskattur_rikis": max(tax - utsvar, 0) / mw,
                           "heimild": f"Hagstofa TEK02004 (laun í einkennandi greinum ferðaþjónustu, landið) / SAM08050 (VSK-velta sömu greina), {y}"}
        payload["skattar"] = cfg
    bm = ROOT / "config" / "forecast_benchmarks.yaml"
    if bm.exists():
        import yaml
        payload["benchmarks"] = json.loads(json.dumps(yaml.safe_load(bm.read_text(encoding="utf-8")), default=str))
    kd = ROOT / "data" / "manual" / "ferdamalastofa" / "konnun"
    if (kd / "dvalarlengd_manudir.csv").exists():
        import csv
        def _num(x):
            try:
                v = float(str(x).replace(",", "."))
            except ValueError:
                return None
            return v if v > 0 else None  # 0,0 = gögn vantar
        with open(kd / "dvalarlengd_manudir.csv", encoding="utf-8-sig") as f:
            mon = [{"y": int(r[0]), "m": int(r[1]), "v": _num(r[2])} for r in list(csv.reader(f, delimiter=";"))[1:] if len(r) >= 3]
        age = []
        if (kd / "dvalarlengd_aldur.csv").exists():
            with open(kd / "dvalarlengd_aldur.csv", encoding="utf-8-sig") as f:
                age = [{"group": r[0], "median": _num(r[1]), "mean": _num(r[2])} for r in list(csv.reader(f, delimiter=";"))[1:] if len(r) >= 3]
        payload["fms_survey"] = {"los_monthly": mon, "los_age": age, "retrieved": "2026-12-07"}
    ef = ROOT / "config" / "efnistaekifaeri.yaml"
    if ef.exists():
        import yaml as _y
        payload["efni"] = json.loads(json.dumps(_y.safe_load(ef.read_text(encoding="utf-8")), default=str))
    for key, fn in (("markhopar", "markhopar_2022.yaml"), ("soluadilar", "soluadilar.yaml"), ("markadsskyrslur", "markadsskyrslur_2026.yaml")):
        f = ROOT / "data" / "manual" / "islandsstofa" / fn
        if f.exists():
            import yaml
            payload[key] = json.loads(json.dumps(yaml.safe_load(f.read_text(encoding="utf-8")), default=str))
    lk = ROOT / "config" / "landkynning.yaml"
    if lk.exists():
        import yaml
        payload["landkynning"] = json.loads(json.dumps(yaml.safe_load(lk.read_text(encoding="utf-8")), default=str))
    try:
        from . import ga4
        payload["ga4"] = ga4.build()
        from . import ai_search
        payload["ai_search"] = ai_search.build()
    except Exception as e:  # noqa: BLE001
        print(f"  ! GA4 mistókst: {e}")
    try:
        from . import ahrif
        ah = ahrif.build(ROOT, payload)
        if ah:
            payload["ahrif"] = json.loads(json.dumps(ah, default=str))
    except Exception as e:  # noqa: BLE001
        import traceback; traceback.print_exc()
        print(f"  ! Efnahagsleg áhrif mistókust: {e}")
    try:
        from . import markadssetning
        mk = markadssetning.build(ROOT, payload)
        if mk:
            payload["markadssetning"] = json.loads(json.dumps(mk, default=str))
    except Exception as e:  # noqa: BLE001
        import traceback; traceback.print_exc()
        print(f"  ! Leit og auglýsingar mistókst: {e}")
    try:
        from . import findings
        with psycopg.connect(dsn) as c5:
            payload["findings"] = json.loads(json.dumps(findings.build(c5, payload), default=str))
    except Exception as e:  # noqa: BLE001
        import traceback; traceback.print_exc()
        print(f"  ! lykilniðurstöður mistókust: {e}")
    (out / "dashboard.json").write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    try:
        from . import roadmap
        roadmap.build(out)
    except Exception as e:  # noqa: BLE001 – kortið má ekki stöðva útflutning
        print(f"  ! vegakort mistókst: {e}")
    try:
        from . import ferdaleidir
        ferdaleidir.build(out)
    except Exception as e:  # noqa: BLE001 – ferðaleiðir mega ekki stöðva útflutning
        print(f"  ! ferðaleiðir mistókust: {e}")
    size = (out / "dashboard.json").stat().st_size
    print(f"Skrifaði {out / 'dashboard.json'} ({size / 1024:.0f} KB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
