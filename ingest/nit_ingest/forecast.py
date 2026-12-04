"""Spálíkan fyrir gistinætur á Norðurlandi.

Markröð: hótelgistinætur á Norðurlandi (Hagstofa SAM01102), mánaðarleg og nýjasta röðin sem birt
er fyrir landshlutann. Gistinætur í öllum tegundum gististaða (SAM01601) eru aðeins birtar fyrir
NV/NE til desember 2025; þær eru metnar út frá hótelgistináttum með hlutfalli hvers mánaðar
síðasta heila árið (bil: lægsta/hæsta hlutfall síðustu þriggja ára) og merktar sem áætlun.

Aðferð (valin með afturvirku mati, rolling origin, 12 mánaða spá frá hverjum mánuði 2023-06 til
nýjasta mánaðar):
  meðaltal þriggja einfaldra líkana
    1. sami mánuður í fyrra (seasonal naive)
    2. meðaltal sama mánaðar síðustu tveggja ára x hálfur árlegur vöxtur
    3. Holt-Winters (log, dempuð leitni) þar sem faraldursmánuðum 2020-03..2022-03 er skipt út
       fyrir sama mánuð 2019
Óvissubil eru reynslubil: hlutfallsleg spávilla úr afturvirka matinu (10./90. og 2,5./97,5.
hundraðshlutamark) lögð á meðalspána. Spáin er ekki orsakalíkan og tekur ekki tillit til
breytinga á flugframboði, gengi eða öðrum ytri þáttum nema í gegnum söguna.
"""
from __future__ import annotations

import datetime as dt
import json
import warnings

import numpy as np
import pandas as pd

MODEL = "ensemble(snaive, avg2_growth, hw_covid_adj) v1"
COVID = ("2020-03", "2022-03")


def _series(conn, dataset_id: str, measure: str, nat: str = "Alls", geo: str = "nordurland") -> pd.Series:
    rows = conn.execute(
        """SELECT period, max(value) FROM mart.obs_with_north
           WHERE geo_id=%s AND dataset_id=%s AND measure=%s AND dims->>'nationality'=%s
             AND grain='month' AND value IS NOT NULL GROUP BY 1 ORDER BY 1""", (geo, dataset_id, measure, nat)).fetchall()
    return pd.Series([float(v) for _, v in rows], index=pd.PeriodIndex([pd.Period(p, "M") for p, _ in rows]))


def _snaive(t, H):
    last = t.values[-12:]
    return np.array([last[i % 12] for i in range(H)])


def _avg2g(t, H):
    last, prev = t.values[-12:], t.values[-24:-12]
    g = t.values[-12:].sum() / t.values[-24:-12].sum()
    base = (last + prev) / 2 * np.sqrt(g)
    return np.array([base[i % 12] for i in range(H)])


def _hw(t, H):
    from statsmodels.tsa.holtwinters import ExponentialSmoothing
    t = t.copy()
    lo, hi = pd.Period(COVID[0], "M"), pd.Period(COVID[1], "M")
    for p in t.index[(t.index >= lo) & (t.index <= hi)]:
        ref = pd.Period(f"2019-{p.month:02d}", "M")
        if ref in t.index:
            t[p] = t[ref]
    t = t[t.index >= pd.Period("2012-01", "M")]
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        m = ExponentialSmoothing(np.log(t.values), trend="add", damped_trend=True, seasonal="add",
                                 seasonal_periods=12).fit()
    return np.exp(np.asarray(m.forecast(H)))


def ensemble(t: pd.Series, H: int) -> np.ndarray:
    return (_snaive(t, H) + _avg2g(t, H) + _hw(t, H)) / 3


def backtest(s: pd.Series, start="2023-06", H=12):
    errs, by_h, origins = [], {}, []
    for origin in pd.period_range(start, s.index[-2], freq="M"):
        train, test = s[s.index <= origin], s[s.index > origin][:H]
        if len(test) < 3:
            continue
        f = ensemble(train, H)[:len(test)]
        e = (f - test.values) / test.values
        errs.extend(e.tolist())
        for i, v in enumerate(e):
            by_h.setdefault(i + 1, []).append(float(v))
        origins.append(str(origin))
    errs = np.array(errs)
    return {
        "mape": float(np.mean(np.abs(errs))),
        "bias": float(np.mean(errs)),
        "q": {k: float(np.quantile(errs, k / 1000)) for k in (25, 100, 900, 975)},
        "mape_by_horizon": {h: round(float(np.mean(np.abs(v))), 4) for h, v in by_h.items()},
        "origins": [origins[0], origins[-1]], "n_errors": int(len(errs)),
    }


def run(conn) -> dict:
    hotel = _series(conn, "hagstofa.SAM01102", "hotel_overnight_stays")
    allt = _series(conn, "hagstofa.SAM01601", "overnight_stays")
    last = hotel.index[-1]
    end = pd.Period(f"{last.year + 1}-12", "M")
    H = (end - last).n
    periods = pd.period_range(last + 1, end, freq="M")
    mean = ensemble(hotel, H)
    bt = backtest(hotel)
    q = bt["q"]
    # villa = (spá - raun)/raun, svo raun = spá/(1+villa): neðra mark kemur úr efri hundraðshluta
    pts = pd.DataFrame({"mean": mean, "lo80": mean / (1 + q[900]), "hi80": mean / (1 + q[100]),
                        "lo95": mean / (1 + q[975]), "hi95": mean / (1 + q[25])}, index=periods)

    # hlutfall hótel/allar tegundir eftir mánuði, síðustu þrjú heilu ár með báðum röðum
    both = pd.concat([hotel.rename("h"), allt.rename("a")], axis=1).dropna()
    yrs = sorted({p.year for p in both.index if (both.index.year == p.year).sum() == 12})[-3:]
    b = both[both.index.year.isin(yrs)]
    ratio = (b.h / b.a).groupby(b.index.month).agg(["min", "max"])
    # miðgildi: hlutfall síðasta heila árs (hlutur hótela hefur vaxið – meðaltal áranna ofmæti allar tegundir)
    lb = b[b.index.year == yrs[-1]]
    ratio["mean"] = (lb.h / lb.a).groupby(lb.index.month).mean()

    sid = lambda ds, m: conn.execute(
        "SELECT id FROM core.series WHERE dataset_id=%s AND measure=%s AND dims->>'nationality'='Alls'", (ds, m)
    ).fetchone()[0]
    out = {}
    with conn.transaction():
        rid = conn.execute(
            """INSERT INTO forecast.run (series_id, geo_id, model, horizon_months, backtest_mape, backtest_detail)
               VALUES (%s,'nordurland',%s,%s,%s,%s) RETURNING id""",
            (sid("hagstofa.SAM01102", "hotel_overnight_stays"), MODEL, H, bt["mape"],
             json.dumps({**bt, "trained_to": str(last)}))).fetchone()[0]
        for p, r in pts.iterrows():
            conn.execute("INSERT INTO forecast.point VALUES (%s,%s,%s,%s,%s,%s,%s)",
                         (rid, p.to_timestamp().date(), *[float(r[c]) for c in ("mean", "lo80", "hi80", "lo95", "hi95")]))
        # allar tegundir: áætlun = hótel / hlutfall (raun hótel eftir síðustu birtu tölu allra tegunda + spá)
        est_from = allt.index[-1] + 1
        h_all = pd.concat([hotel[hotel.index >= est_from], pts["mean"]])
        rid2 = conn.execute(
            """INSERT INTO forecast.run (series_id, geo_id, model, horizon_months, backtest_mape, backtest_detail)
               VALUES (%s,'nordurland',%s,%s,NULL,%s) RETURNING id""",
            (sid("hagstofa.SAM01601", "overnight_stays"), "ratio_to_hotel v1", len(h_all),
             json.dumps({"ratio_years": yrs, "ratio": {int(k): v for k, v in ratio["mean"].round(4).items()},
                         "hotel_actual_until": str(last), "all_types_actual_until": str(allt.index[-1])}))).fetchone()[0]
        for p, v in h_all.items():
            m = ratio.loc[p.month]
            conn.execute("INSERT INTO forecast.point VALUES (%s,%s,%s,%s,%s,NULL,NULL)",
                         (rid2, p.to_timestamp().date(), float(v / m["mean"]), float(v / m["max"]), float(v / m["min"])))
        out.update(_scenarios(conn, hotel, pts, sid("hagstofa.SAM01102", "hotel_overnight_stays")))
    conn.commit()
    out.update(run_hotel=rid, run_all=rid2, horizon=H, trained_to=str(last), mape=bt["mape"], bias=bt["bias"])
    return out


def _elasticity(kef: pd.Series, nf: pd.Series) -> dict:
    """Söguleg teygni: árlegur vöxtur erlendra hótelgistinátta á Norðurlandi á móti vexti erlendra
    brottfararfarþega um KEF (lína gegnum núllpunkt). Faraldursár 2020–2023 undanskilin."""
    yk = kef.groupby(kef.index.year).agg(["sum", "count"])
    yf = nf.groupby(nf.index.year).agg(["sum", "count"])
    full = [y for y in yk.index if yk.loc[y, "count"] == 12 and y in yf.index and yf.loc[y, "count"] == 12]
    df = pd.DataFrame({"k": yk.loc[full, "sum"], "f": yf.loc[full, "sum"]}).pct_change().dropna()
    df = df[(df.index >= 2011) & ~df.index.isin([2020, 2021, 2022, 2023])]
    b = float((df.k * df.f).sum() / (df.k ** 2).sum())
    return {"elasticity": round(b, 3), "corr": round(float(df.k.corr(df.f)), 3), "years": [int(y) for y in df.index]}


def _scenarios(conn, hotel: pd.Series, pts: pd.DataFrame, series_id: int) -> dict:
    import yaml
    from .config import CONFIG
    cfg = yaml.safe_load((CONFIG / "forecast_benchmarks.yaml").read_text(encoding="utf-8"))
    nf = _series(conn, "hagstofa.SAM01102", "hotel_overnight_stays", "Útlendingar")
    nd = _series(conn, "hagstofa.SAM01102", "hotel_overnight_stays", "Ísland")
    kef = _series(conn, "hagstofa.SAM02001", "kef_departures", "Útlendingar alls", geo="is")
    el = _elasticity(kef, nf) if len(kef) else {"elasticity": 1.0, "corr": None, "years": []}
    last_full = max(y for y in set(nf.index.year) if (nf.index.year == y).sum() == 12)
    yr = pts.index[-1].year            # spáár sviðsmynda (t.d. 2027)
    base_y = yr - 1
    # grunnár: raun þar sem til, annars grunnspá skipt í erlent/innlent eftir hlut síðasta heila árs
    share = {m: nf[pd.Period(f"{last_full}-{m:02d}", "M")] / hotel[pd.Period(f"{last_full}-{m:02d}", "M")] for m in range(1, 13)}
    f0, d0 = {}, {}
    for m in range(1, 13):
        p = pd.Period(f"{base_y}-{m:02d}", "M")
        if p in nf.index and p in nd.index:
            f0[m], d0[m] = nf[p], nd[p]
        else:
            v = float(pts.loc[p, "mean"])
            f0[m], d0[m] = v * share[m], v * (1 - share[m])
    res = {"elasticity": el}
    for sc in cfg["scenarios"]:
        if "foreign_growth_from" in sc:
            sect, key = sc["foreign_growth_from"].split(".")
            g_in = float(cfg[sect][key])
        else:
            g_in = float(sc["foreign_growth"])
        g = g_in * el["elasticity"] if sc.get("use_elasticity") else g_in
        detail = {"name": sc["name"], "input_growth": g_in, "foreign_growth_applied": round(g, 4),
                  "elasticity": el if sc.get("use_elasticity") else None, "domestic_growth": 0.0,
                  "base_year": base_y, "foreign_base": round(sum(f0.values())), "domestic_base": round(sum(d0.values()))}
        rid = conn.execute(
            """INSERT INTO forecast.run (series_id, geo_id, model, horizon_months, backtest_mape, backtest_detail)
               VALUES (%s,'nordurland',%s,12,NULL,%s) RETURNING id""",
            (series_id, f"scenario_{sc['id']} v1", json.dumps(detail))).fetchone()[0]
        for m in range(1, 13):
            conn.execute("INSERT INTO forecast.point (run_id, period, mean) VALUES (%s,%s,%s)",
                         (rid, dt.date(yr, m, 1), float(f0[m] * (1 + g) + d0[m])))
        res[sc["id"]] = round(sum(f0[m] * (1 + g) + d0[m] for m in range(1, 13)))
    return res
