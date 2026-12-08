"""Samkeppnishæfni: Norðurland borið saman við aðra landshluta og Norður-Skandinavíu.

Reiknar samræmda mælikvarða (heildarfjöldi, dvalarlengd, gistinætur, efnahagur, samgöngur) og
sjálfvirkar lykiltölur. Allar tölur koma úr gagnagrunninum (mart.obs / mart.obs_with_north);
þar sem tala er reiknuð eða nálguð er það skráð í `note`.
"""
from __future__ import annotations

from collections import defaultdict

REGIONS = [("nordurland", "Norðurland"), ("hofudborg", "Höfuðborgarsvæðið"), ("sudurnes", "Suðurnes"),
           ("vesturland", "Vesturland"), ("vestfirdir", "Vestfirðir"), ("austurland", "Austurland"),
           ("sudurland", "Suðurland"), ("is", "Ísland alls")]
NORDIC = [("nordurland", "Norðurland", "IS"), ("nordic.nordland", "Nordland (Noregur)", "NO"), ("nordic.troms", "Troms (Noregur)", "NO"),
          ("nordic.finnmark", "Finnmark (Noregur)", "NO"), ("nordic.lappi", "Lappland (Finnland)", "FI"), ("nordic.norrbotten", "Norrbotten (Svíþjóð)", "SE")]
COUNTRY_IS = {"NO": "Noregur", "FI": "Finnland", "SE": "Svíþjóð", "IS": "Ísland"}
WINTER = {1, 2, 3, 4, 10, 11, 12}


def _rows(conn, sql, args=()):
    return conn.execute(sql, args).fetchall()


def _monthly(conn, dataset, measure, geo, dims_filter: dict) -> dict:
    """{(year, month): value} – fyrir mánaðarraðir; dims_filter: {lykill: gildi}."""
    cond = " AND ".join(f"dims->>'{k}'=%s" for k in dims_filter) or "TRUE"
    rows = _rows(conn, f"""SELECT period, max(value) FROM mart.obs_with_north WHERE dataset_id=%s AND measure=%s
                 AND geo_id=%s AND grain='month' AND value IS NOT NULL AND {cond} GROUP BY 1""",
                 (dataset, measure, geo, *dims_filter.values()))
    return {(p.year, p.month): float(v) for p, v in rows}


def _year_sum(m: dict, y: int, months=range(1, 13)) -> float | None:
    vals = [m.get((y, k)) for k in months]
    return None if any(v is None for v in vals) else sum(vals)


def _series_sources(conn):
    """Skilgreinir hvaðan hver mælikvarði kemur fyrir hvert svæði."""
    S = {}
    # Ísland (allar tegundir gististaða): SAM01601
    for g, _ in REGIONS:
        S[(g, "nights", "total")] = _monthly(conn, "hagstofa.SAM01601", "overnight_stays", g, {"nationality": "Alls"})
        S[(g, "arrivals", "total")] = _monthly(conn, "hagstofa.SAM01601", "arrivals", g, {"nationality": "Alls"})
        S[(g, "nights", "foreign")] = {}
        S[(g, "arrivals", "foreign")] = {}
    # erlendir = alls − Ísland (SAM01601 er eftir þjóðerni)
    for g, _ in REGIONS:
        for meas, key in (("overnight_stays", "nights"), ("arrivals", "arrivals")):
            dom = _monthly(conn, "hagstofa.SAM01601", meas, g, {"nationality": "Ísland"})
            tot = S[(g, key, "total")]
            S[(g, key, "foreign")] = {k: tot[k] - dom[k] for k in tot if k in dom}
            S[(g, key, "domestic")] = dom
    # Hótel (SAM01102) – nýjasta röðin fyrir 2026
    for g in ("nordurland", "is"):
        S[(g, "hotel_nights", "total")] = _monthly(conn, "hagstofa.SAM01102", "hotel_overnight_stays", g, {"nationality": "Alls"})
    # Noregur
    for g, _, c in NORDIC:
        if c == "NO":
            for meas, key in (("overnight_stays", "nights"), ("arrivals", "arrivals")):
                ds = "ssb.14162" if key == "nights" else "ssb.14165"
                S[(g, key, "total")] = _monthly(conn, ds, meas, g, {"residence": "Total", "accommodation": "Total"})
                S[(g, key, "foreign")] = _monthly(conn, ds, meas, g, {"residence": "Foreign national, total", "accommodation": "Total"})
            S[(g, "hotel_nights", "total")] = _monthly(conn, "ssb.14162", "overnight_stays", g,
                                                      {"residence": "Total", "accommodation": "Hotels and similar establishments"})
        if c == "FI":
            for meas, key in (("overnight_stays", "nights"), ("arrivals", "arrivals")):
                S[(g, key, "total")] = _monthly(conn, "statfin.11iz", meas, g, {"residence": "Total", "accommodation": "All accommodation establishments"})
                S[(g, key, "foreign")] = _monthly(conn, "statfin.11iz", meas, g, {"residence": "Foreign countries", "accommodation": "All accommodation establishments"})
            S[(g, "hotel_nights", "total")] = _monthly(conn, "statfin.11iz", "overnight_stays", g, {"residence": "Total", "accommodation": "Hotels"})
    return S


def _annual(conn, dataset, measure, geo, dims_filter: dict) -> dict:
    cond = " AND ".join(f"dims->>'{k}'=%s" for k in dims_filter) or "TRUE"
    rows = _rows(conn, f"""SELECT extract(year from period)::int, max(value), min(status) FROM mart.obs_with_north
                 WHERE dataset_id=%s AND measure=%s AND geo_id=%s AND grain='year' AND value IS NOT NULL AND {cond}
                 GROUP BY 1""", (dataset, measure, geo, *dims_filter.values()))
    return {y: float(v) for y, v, _ in rows}


def build(conn) -> dict:
    S = _series_sources(conn)
    years = list(range(2015, 2026))
    out = {"domestic": [], "nordic": [], "airports": [], "occupancy": [], "jobs": [], "seasonality": [], "ytd": {},
           "insights": [], "notes": {}}

    def metrics(g, name, country=None):
        r = {"geo": g, "name": name, "country": country, "years": {}}
        for y in years:
            nt, nf = _year_sum(S.get((g, "nights", "total"), {}), y), _year_sum(S.get((g, "nights", "foreign"), {}), y)
            at, af = _year_sum(S.get((g, "arrivals", "total"), {}), y), _year_sum(S.get((g, "arrivals", "foreign"), {}), y)
            if nt is None:
                continue
            wint = sum(S[(g, "nights", "total")][(y, m)] for m in WINTER)
            r["years"][y] = {"nights": nt, "nights_foreign": nf, "arrivals": at, "arrivals_foreign": af,
                             "los": nt / at if at else None, "los_foreign": nf / af if nf and af else None,
                             "foreign_share": nf / nt if nf else None, "winter_share": wint / nt}
        return r

    for g, n in REGIONS:
        out["domestic"].append(metrics(g, n))
    # Norrbotten: aðeins árstölur úr Eurostat (NUTS3); dvalarlengd úr Övre Norrland (NUTS2)
    for g, n, c in NORDIC:
        if c != "SE":
            out["nordic"].append(metrics(g, n, c))
    nb_t = _annual(conn, "eurostat.tour_occ_nin3", "overnight_stays", "nordic.norrbotten", {"residence": "TOTAL"})
    nb_f = _annual(conn, "eurostat.tour_occ_nin3", "overnight_stays", "nordic.norrbotten", {"residence": "FOR"})
    on_n = _annual(conn, "eurostat.tour_occ_nin2", "overnight_stays", "nordic.ovre_norrland", {"residence": "TOTAL"})
    on_a = _annual(conn, "eurostat.tour_occ_arn2", "arrivals", "nordic.ovre_norrland", {"residence": "TOTAL"})
    on_nf = _annual(conn, "eurostat.tour_occ_nin2", "overnight_stays", "nordic.ovre_norrland", {"residence": "FOR"})
    on_af = _annual(conn, "eurostat.tour_occ_arn2", "arrivals", "nordic.ovre_norrland", {"residence": "FOR"})
    nb = {"geo": "nordic.norrbotten", "name": "Norrbotten (Svíþjóð)", "country": "SE", "years": {}}
    for y in years:
        if y in nb_t:
            nb["years"][y] = {"nights": nb_t[y], "nights_foreign": nb_f.get(y), "arrivals": None, "arrivals_foreign": None,
                              "los": on_n[y] / on_a[y] if on_n.get(y) and on_a.get(y) else None,
                              "los_foreign": on_nf[y] / on_af[y] if on_nf.get(y) and on_af.get(y) else None,
                              "foreign_share": nb_f[y] / nb_t[y] if nb_f.get(y) else None, "winter_share": None}
    out["nordic"].append(nb)
    out["notes"]["norrbotten"] = ("Svíþjóð birtir ekki mánaðartölur eftir lénum í opnum gagnagrunni: gistinætur Norrbotten "
                                  "eru árstölur Eurostat (NUTS3, frá 2020) og dvalarlengd er reiknuð fyrir Övre Norrland "
                                  "(Norrbotten + Västerbotten, NUTS2) sem nálgun.")
    out["notes"]["iceland"] = ("Ísland: allar tegundir gististaða (Hagstofa SAM01601) til 2025; erlendir = alls − Íslendingar. "
                               "Gistinætur í heimagistingu (t.d. Airbnb) eru ekki með.")

    # 2026 til þessa – hótel (sambærilegt): síðasti mánuður sem allir hafa
    hot = {g: S.get((g, "hotel_nights", "total"), {}) for g, _, c in NORDIC if c != "SE"}
    last = min(max((k for k in m if k[0] == 2026), default=(2026, 0)) for m in hot.values() if m)
    lm = last[1]
    if lm:
        out["ytd"] = {"months": lm, "rows": []}
        for g, n, c in NORDIC:
            if c == "SE":
                continue
            m = hot[g]
            a, b = _year_sum(m, 2026, range(1, lm + 1)), _year_sum(m, 2025, range(1, lm + 1))
            c19 = _year_sum(m, 2019, range(1, lm + 1))
            out["ytd"]["rows"].append({"geo": g, "name": n, "country": c, "y2026": a, "y2025": b, "y2019": c19,
                                       "ch": a / b - 1 if a and b else None, "ch19": a / c19 - 1 if a and c19 else None})

    # árstíðasveifla 2025 (hlutur hvers mánaðar)
    for g, n, c in NORDIC:
        m = S.get((g, "nights", "total"), {})
        tot = _year_sum(m, 2025)
        if tot:
            out["seasonality"].append({"geo": g, "name": n, "shares": [m[(2025, k)] / tot for k in range(1, 13)]})

    # Hótelnýting (herbergi) 2019 og 2025
    occ_src = {"nordurland": ("hagstofa.SAM01104", {}), "hofudborg": ("hagstofa.SAM01104", {}), "is": ("hagstofa.SAM01104", {}),
               "sudurland": ("hagstofa.SAM01104", {}), "austurland": ("hagstofa.SAM01104", {}),
               "nordic.nordland": ("ssb.14168", {}), "nordic.troms": ("ssb.14168", {}), "nordic.finnmark": ("ssb.14168", {}),
               "nordic.lappi": ("statfin.11ix", {})}
    names = dict([(g, n) for g, n in REGIONS] + [(g, n) for g, n, _ in NORDIC])
    for g, (ds, f) in occ_src.items():
        m = _monthly(conn, ds, "room_occupancy", g, f)
        row = {"geo": g, "name": names.get(g, g), "source": ds}
        for y in (2019, 2024, 2025):
            v = [m.get((y, k)) for k in range(1, 13)]
            row[str(y)] = sum(v) / 12 if all(x is not None for x in v) else None
        w = [m.get((2025, k)) for k in WINTER]
        row["winter2025"] = sum(w) / len(w) if all(x is not None for x in w) else None
        out["occupancy"].append(row)

    # Störf í einkennandi greinum ferðaþjónustu (launþegar, meðaltal árs) eftir landshlutum
    for g, n in REGIONS:
        t = _monthly(conn, "hagstofa.TEK02004", "wage_earners", g, {"industry_group": "Einkennandi greinar ferðaþjónustu"})
        a = _monthly(conn, "hagstofa.TEK02004", "wage_earners", g, {"industry_group": "Alls"})
        row = {"geo": g, "name": n}
        for y in (2019, 2025):
            tv, av = _year_sum(t, y), _year_sum(a, y)
            row[str(y)] = tv / 12 if tv else None
            row[f"share{y}"] = tv / av if tv and av else None
        out["jobs"].append(row)

    # Flugvellir (Eurostat): alls og millilanda
    ap = _rows(conn, """SELECT o.geo_id, g.name_is, dims->>'coverage', extract(year from period)::int, max(value)
                        FROM mart.obs o JOIN core.geo g ON g.id=o.geo_id WHERE dataset_id='eurostat.avia_paoa'
                        AND value IS NOT NULL GROUP BY 1,2,3,4""")
    apd = defaultdict(dict)
    for gid, name, cov, y, v in ap:
        apd[(gid, name)][(cov, y)] = float(v)
    for (gid, name), d in apd.items():
        ctry = conn.execute("SELECT parent_id FROM core.geo WHERE id=%s", (gid,)).fetchone()
        par = (ctry[0] if ctry else "") or ""
        cc = {"nordic.troms": "NO", "nordic.nordland": "NO", "nordic.finnmark": "NO", "nordic.lappi": "FI", "nordic.norrbotten": "SE"}.get(par)
        if cc:
            name = f"{name.replace(' (Evenes)', ' – Evenes')} ({COUNTRY_IS[cc]})"
        out["airports"].append({"geo": gid, "name": name,
                                "y": {str(y): {"total": d.get(("TOTAL", y)), "intl": d.get(("INTL", y))} for y in (2019, 2024, 2025)}})

    out["insights"] = _insights(out)
    return out


def _g(rows, geo):
    return next((r for r in rows if r["geo"] == geo), None)


def _insights(c: dict) -> list[dict]:
    """Sjálfvirkar lykiltölur: jákvæðar og neikvæðar, aðeins þar sem munurinn er marktækur að stærð."""
    ins = []
    N = _g(c["domestic"], "nordurland")
    IS = _g(c["domestic"], "is")
    y = max(N["years"]) if N else None
    if N and y and 2019 in N["years"]:
        a, b = N["years"][y], N["years"][2019]
        ch = a["nights"] / b["nights"] - 1
        chi = IS["years"][y]["nights"] / IS["years"][2019]["nights"] - 1
        ins.append({"tone": "pos" if ch > chi else "neg", "topic": "Gistinætur",
                    "text": f"Gistinóttum á Norðurlandi hefur {'fjölgað' if ch >= 0 else 'fækkað'} um {abs(ch):.0%} frá 2019, "
                            f"samanborið við {chi:+.0%} á landinu öllu."})
        chf = a["nights_foreign"] / b["nights_foreign"] - 1
        chd = (a["nights"] - a["nights_foreign"]) / (b["nights"] - b["nights_foreign"]) - 1
        ins.append({"tone": "pos" if chf > 0 else "neg", "topic": "Erlendir gestir",
                    "text": f"Erlendum gistinóttum á Norðurlandi hefur fjölgað um {chf:.0%} frá 2019 en innlendum "
                            f"{'fjölgað' if chd >= 0 else 'fækkað'} um {abs(chd):.0%}."})
        ins.append({"tone": "neg" if a["los"] < IS["years"][y]["los"] else "pos", "topic": "Dvalarlengd",
                    "text": f"Hver gestur gistir að meðaltali {a['los']:.1f} nætur á Norðurlandi ({y}), en {IS['years'][y]['los']:.1f} á landinu öllu."})
        ins.append({"tone": "neg" if a["winter_share"] < IS["years"][y]["winter_share"] else "pos", "topic": "Árstíðasveifla",
                    "text": f"{a['winter_share']:.0%} gistinátta á Norðurlandi eru utan sumars (okt.–apríl), en {IS['years'][y]['winter_share']:.0%} á landinu öllu."})
    # Norðurlönd
    nordic = [r for r in c["nordic"] if r["years"]]
    yy = 2025
    def v(r, k):
        return r["years"].get(yy, {}).get(k)
    ranked = sorted([r for r in nordic if v(r, "nights")], key=lambda r: -v(r, "nights"))
    if N and ranked:
        pos = [r["geo"] for r in ranked].index("nordurland") + 1
        lap = _g(nordic, "nordic.lappi")
        ins.append({"tone": "neg" if pos > 3 else "pos", "topic": "Norður-Skandinavía",
                    "text": f"Norðurland er {pos}. stærsta svæðið af {len(ranked)} í Norður-Skandinavíu að gistinóttum {yy} "
                            f"({v(_g(nordic,'nordurland'),'nights')/1e6:.2f} m.) – Lappland er með {v(lap,'nights')/1e6:.2f} m."})
        g19 = {r["geo"]: (v(r, "nights_foreign") or 0) / (r["years"].get(2019, {}).get("nights_foreign") or 1) - 1
               for r in nordic if r["years"].get(2019, {}).get("nights_foreign") and v(r, "nights_foreign")}
        if "nordurland" in g19:
            best = max(g19, key=g19.get)
            nm = {r["geo"]: r["name"] for r in nordic}
            ins.append({"tone": "pos" if g19["nordurland"] >= sorted(g19.values())[len(g19) // 2] else "neg", "topic": "Vöxtur erlendra",
                        "text": f"Erlendum gistinóttum frá 2019: Norðurland {g19['nordurland']:+.0%}, mestur vöxtur í {nm[best]} ({g19[best]:+.0%})."})
        lapl = v(_g(nordic, "nordic.lappi"), "los_foreign")
        nl = v(_g(nordic, "nordurland"), "los_foreign")
        if lapl and nl:
            ins.append({"tone": "neg" if nl < lapl else "pos", "topic": "Dvalarlengd erlendra",
                        "text": f"Erlendir gestir gista {nl:.1f} nætur á Norðurlandi en {lapl:.1f} í Lapplandi – Lappland selur lengri vetrarferðir."})
    if c.get("ytd", {}).get("rows"):
        rr = c["ytd"]["rows"]
        n = _g(rr, "nordurland")
        others = [r for r in rr if r["geo"] != "nordurland" and r["ch"] is not None]
        if n and n["ch"] is not None and others:
            avg = sum(r["ch"] for r in others) / len(others)
            ins.append({"tone": "pos" if n["ch"] >= avg else "neg", "topic": "2026 til þessa",
                        "text": f"Hótelgistinætur jan.–{['jan','feb','mars','apríl','maí','júní','júlí','ág','sept','okt','nóv','des'][c['ytd']['months']-1]}. 2026: "
                                f"Norðurland {n['ch']:+.1%} en meðaltal norrænu samanburðarsvæðanna {avg:+.1%}."})
    occ = _g(c["occupancy"], "nordurland")
    if occ and occ.get("2025"):
        oth = [o for o in c["occupancy"] if o["geo"].startswith("nordic.") and o.get("2025")]
        if oth:
            mx = max(oth, key=lambda o: o["2025"])
            ins.append({"tone": "neg" if occ["2025"] < sum(o["2025"] for o in oth) / len(oth) else "pos", "topic": "Hótelnýting",
                        "text": f"Herbergjanýting hótela á Norðurlandi var {occ['2025']:.0f}% árið 2025 (vetur {occ['winter2025']:.0f}%), en {mx['2025']:.0f}% í {mx['name']}."})
    aey = _g(c["airports"], "airport.AEY")
    if aey and aey["y"]["2025"]["intl"] and aey["y"]["2019"]["intl"]:
        ch = aey["y"]["2025"]["intl"] / aey["y"]["2019"]["intl"] - 1
        rvn = _g(c["airports"], "airport.RVN")
        ins.append({"tone": "pos", "topic": "Millilandaflug",
                    "text": f"Millilandafarþegum um Akureyri hefur fjölgað um {ch:.0%} frá 2019 – en Rovaniemi tók á móti "
                            f"{(rvn['y']['2025']['intl'] or 0)/1000:.0f} þúsund millilandafarþegum 2025, um {(rvn['y']['2025']['intl'] or 0)/aey['y']['2025']['intl']:.0f}× fleiri."})
    J = _g(c["jobs"], "nordurland")
    if J and J.get("2025") and J.get("2019"):
        ch = J["2025"] / J["2019"] - 1
        ins.append({"tone": "pos" if ch > 0 else "neg", "topic": "Störf",
                    "text": f"Launþegar í einkennandi greinum ferðaþjónustu á Norðurlandi voru að meðaltali {format(round(J['2025']),',').replace(',','§')} árið 2025 "
                            f"({ch:+.0%} frá 2019), {J['share2025']:.1%} allra launþega."})
    import re
    for i in ins:  # íslenskt talnasnið: kommu sem tugabrotsmerki, punkt sem þúsundaskil (§ í texta)
        i["text"] = re.sub(r"(?<=\d)\.(?=\d)", ",", i["text"]).replace("§", ".")
    return ins
