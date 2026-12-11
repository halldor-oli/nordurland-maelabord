"""Leit og auglýsingar: Google Search Console (northiceland.is) og Meta-auglýsingar Markaðsstofunnar, sótt um Windsor.ai.

Skrár í data/manual/windsor/:
  gsc_month.csv               – smellir, birtingar og meðalstaða á mánuði (Search Console geymir 16 mánuði)
  gsc_country_month.csv       – sama eftir löndum
  gsc_query_12m.csv           – leitarorð síðustu 12 heila mánuði (aðeins orð með ≥100 birtingar)
  gsc_query_sepnov2025/2026   – leitarorð sept.–nóv. bæði ár (≥50 birtingar) til samanburðar milli ára
  gsc_page_12m.csv            – síður síðustu 12 mánuði (≥200 birtingar)
  meta_campaign_country_month.csv – auglýsingar eftir herferð, landi og mánuði (USD, gjaldmiðill reikningsins)
  meta_age_traffic.csv        – aldur þeirra sem sáu umferðarherferðir síðustu 12 mánuði

Allt er reiknað úr skránum; tillögur eru reglur sem vísa í tölurnar sem kveiktu á þeim.
"""
from __future__ import annotations

import csv
import unicodedata
from collections import defaultdict
from pathlib import Path

import yaml

from .ga4 import NAME_IS

EXTRA_IS = {"Netherlands": "Holland", "Japan": "Japan", "China": "Kína", "Singapore": "Singapúr", "South Korea": "Suður-Kórea",
            "Hong Kong": "Hong Kong", "Taiwan": "Taívan", "Portugal": "Portúgal", "Hungary": "Ungverjaland", "Romania": "Rúmenía",
            "Mexico": "Mexíkó", "Brazil": "Brasilía", "New Zealand": "Nýja-Sjáland", "Faroe Islands": "Færeyjar", "Greenland": "Grænland",
            "Lithuania": "Litháen", "Latvia": "Lettland", "Estonia": "Eistland", "Slovakia": "Slóvakía", "Slovenia": "Slóvenía",
            "Croatia": "Króatía", "Greece": "Grikkland", "Turkey": "Tyrkland", "Ukraine": "Úkraína", "Philippines": "Filippseyjar",
            "Luxembourg": "Lúxemborg", "Thailand": "Taíland", "Malaysia": "Malasía", "Indonesia": "Indónesía", "South Africa": "Suður-Afríka",
            "United Arab Emirates": "Sameinuðu arabísku furstadæmin"}
NAMES = {**EXTRA_IS, **NAME_IS}
# Hagstofa notar sum heiti öðruvísi
HAG = {"Sviss": "Sviss (þ.m.t. Lichtenstein)"}

THEMES = [  # (heiti, orðhlutar í stöðluðu leitarorði) – fyrsta samsvörun ræður
    ("Flug", ["flug", "flight", "fly ", "airport", "easyjet", "edelweiss", "transavia"]),
    ("Vegir og göng", ["tunnel", "gong", "vadlaheid", "toll", "road", "vegur", "fard", "ferry", "ferja", "bus ", "car rental", "drive"]),
    ("Tjaldsvæði og gisting", ["camping", "campsite", "campground", "tjaldsvaed", "hotel", "gisting", "guesthouse", "cabin", "accommodation", "hostel", "glamping"]),
    ("Böð og sund", ["pool", "laug", " spa", "spa ", "baths", "lagoon", "hot spring", "geosea", "jardbod", "skogarbod", "bjorbod", "sjobod"]),
    ("Vetur og norðurljós", ["northern light", "aurora", "nordurljos", "ski", "winter", "vetur", "snow"]),
    ("Dýralíf", ["whale", "hval", "puffin", "lund", "seal", "selur", "selasetur", "bird", "fugl", "horse", "hest"]),
    ("Ferðaleiðir", ["diamond circle", "demantshring", "arctic coast", "nordurstrand", "itinerary", "road trip", "route"]),
    ("Menning og viðburðir", ["festival", "hatid", "museum", "safn", "event", "christmas", "jol", "church", "kirkja", "henge", "heimskautsgerd"]),
    ("Veður", ["weather", "vedur"]),
    ("Áfangastaðurinn", ["north iceland", "northern iceland", "nordurland", "markadsstofa", "visit north"]),
]


def norm(s: str) -> str:
    s = (s or "").lower().replace("þ", "th").replace("ð", "d").replace("æ", "ae").replace("ö", "o")
    s = unicodedata.normalize("NFKD", s)
    return "".join(c for c in s if not unicodedata.combining(c))


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


def _read(p: Path):
    return list(csv.DictReader(p.open(encoding="utf-8"))) if p.exists() else []


def _wpos(rows):
    """Birtingavegin meðalstaða."""
    i = sum(_num(r["impressions"]) for r in rows)
    return sum(_num(r["position"]) * _num(r["impressions"]) for r in rows) / i if i else None


def theme_of(q: str) -> str:
    n = " " + norm(q) + " "
    for name, keys in THEMES:
        if any(k in n for k in keys):
            return name
    return "Staðir og annað"


def _places(root: Path):
    cfg = yaml.safe_load((root / "config" / "stadir_leit.yaml").read_text(encoding="utf-8"))
    out = []
    for s in cfg.get("stadir", []):
        keys = {norm(s["nafn"]), norm(s.get("en", ""))} | {norm(x).replace("-", " ") for x in s.get("slug", [])}
        keys = {k for k in keys if len(k) >= 4}
        out.append((s["nafn"], keys))
    return out


def build(root: Path, payload: dict) -> dict | None:
    W = root / "data" / "manual" / "windsor"
    gm = _read(W / "gsc_month.csv")
    if not gm:
        return None
    res: dict = {"sources": {"gsc": "Google Search Console – northiceland.is (um Windsor.ai)", "meta": "Meta-auglýsingar Markaðsstofu Norðurlands (um Windsor.ai)"}}

    # ---------- Search Console: mánuðir ----------
    res["gsc_monthly"] = [{"p": f"{r['year_month'][:4]}-{r['year_month'][4:]}", "clicks": _num(r["clicks"]), "impr": _num(r["impressions"]),
                           "pos": _num(r["position"]), "partial": bool(r.get("note"))} for r in gm]
    full = [m for m in res["gsc_monthly"] if not m["partial"]]
    last12 = full[-12:]
    res["gsc_period"] = {"from": last12[0]["p"], "to": last12[-1]["p"]}
    c12, i12 = sum(m["clicks"] for m in last12), sum(m["impr"] for m in last12)
    res["gsc_total12"] = {"clicks": c12, "impr": i12, "ctr": c12 / i12 if i12 else None,
                          "pos": sum(m["pos"] * m["impr"] for m in last12) / i12 if i12 else None}
    def span(y, ms):
        L = [m for m in full if m["p"][:4] == str(y) and int(m["p"][5:]) in ms]
        return {"clicks": sum(m["clicks"] for m in L), "impr": sum(m["impr"] for m in L), "n": len(L)}
    res["gsc_sepnov"] = {"2025": span(2025, (9, 10, 11)), "2026": span(2026, (9, 10, 11))}

    # ---------- Search Console: lönd ----------
    gc = _read(W / "gsc_country_month.csv")
    per = defaultdict(lambda: defaultdict(lambda: [0.0, 0.0, 0.0]))  # land -> ym -> [clicks, impr, pos*impr]
    for r in gc:
        a = per[r["country"]][r["year_month"]]
        a[0] += _num(r["clicks"]); a[1] += _num(r["impressions"]); a[2] += _num(r["position"]) * _num(r["impressions"])
    yms12 = {m["p"].replace("-", "") for m in last12}
    countries = []
    for c, d in per.items():
        cl = sum(v[0] for k, v in d.items() if k in yms12); im = sum(v[1] for k, v in d.items() if k in yms12)
        ps = sum(v[2] for k, v in d.items() if k in yms12)
        s25 = sum(d.get(f"2025{m:02d}", [0, 0, 0])[0] for m in (9, 10, 11)); s26 = sum(d.get(f"2026{m:02d}", [0, 0, 0])[0] for m in (9, 10, 11))
        i25 = sum(d.get(f"2025{m:02d}", [0, 0, 0])[1] for m in (9, 10, 11)); i26 = sum(d.get(f"2026{m:02d}", [0, 0, 0])[1] for m in (9, 10, 11))
        countries.append({"en": c, "is": NAMES.get(c, c), "clicks12": cl, "impr12": im, "pos12": ps / im if im else None,
                          "ctr12": cl / im if im else None, "clicks_sn25": s25, "clicks_sn26": s26, "impr_sn25": i25, "impr_sn26": i26,
                          "monthly": sorted([[k, v[0], v[1]] for k, v in d.items()])})
    countries.sort(key=lambda x: -x["clicks12"])
    tot_c = sum(x["clicks12"] for x in countries) or 1
    for x in countries:
        x["share12"] = x["clicks12"] / tot_c
    res["gsc_countries"] = countries[:30]
    ice = next((x for x in countries if x["en"] == "Iceland"), None)
    res["gsc_iceland_share"] = ice["share12"] if ice else None

    # ---------- Search Console: leitarorð ----------
    q12 = _read(W / "gsc_query_12m.csv")
    places = _places(root)
    themes = defaultdict(lambda: [0.0, 0.0])
    place_stats = defaultdict(lambda: {"clicks": 0.0, "impr": 0.0, "pi": 0.0, "n": 0, "top": None, "top_impr": 0.0})
    queries = []
    for r in q12:
        q, cl, im, po = r["query"], _num(r["clicks"]), _num(r["impressions"]), _num(r["position"])
        th = theme_of(q)
        themes[th][0] += cl; themes[th][1] += im
        nq = " " + norm(q) + " "
        pl = next((n for n, keys in places if any((" " + k + " ") in nq or nq.strip().startswith(k) for k in keys)), None)
        if pl:
            st = place_stats[pl]; st["clicks"] += cl; st["impr"] += im; st["pi"] += po * im; st["n"] += 1
            if im > st["top_impr"]:
                st["top"], st["top_impr"] = q, im
        queries.append({"q": q, "clicks": cl, "impr": im, "pos": po, "ctr": cl / im if im else None, "theme": th, "place": pl})
    # Frávik: eitt leitarorð með óeðlilega margar birtingar og nánast enga smelli (t.d. birting í myndaleit,
    # gervigreindarsvari Google eða sjálfvirk umferð). Haldið utan við tillögur og staðasamantekt, en sýnt.
    tot_i = sum(q["impr"] for q in queries) or 1
    anom = [q for q in queries if q["impr"] / tot_i > 0.03 and (q["ctr"] or 0) < 0.001]
    for q in anom:
        q["anomaly"] = True
        if q["place"]:
            st = place_stats[q["place"]]; st["impr"] -= q["impr"]; st["clicks"] -= q["clicks"]; st["pi"] -= q["pos"] * q["impr"]; st["n"] -= 1
    res["gsc_anomalies"] = [{"q": q["q"], "impr": q["impr"], "clicks": q["clicks"], "pos": q["pos"], "share": q["impr"] / tot_i} for q in anom]
    res["gsc_query_coverage"] = {"n": len(queries), "clicks": sum(q["clicks"] for q in queries), "impr": sum(q["impr"] for q in queries),
                                 "rule": "Aðeins leitarorð með a.m.k. 100 birtingar á tímabilinu; önnur orð (og orð sem Google felur vegna persónuverndar) eru ekki með."}
    res["gsc_themes"] = sorted([{"theme": k, "clicks": v[0], "impr": v[1], "ctr": v[0] / v[1] if v[1] else None} for k, v in themes.items()],
                               key=lambda x: -x["clicks"])
    res["gsc_top_queries"] = sorted(queries, key=lambda x: -x["clicks"])[:40]
    # Nálægt efstu sætum: mikið birt, staða 4–15, fáir smellir
    near = [q for q in queries if q["impr"] >= 2000 and 4 <= q["pos"] <= 15 and not q.get("anomaly")]
    res["gsc_near_top"] = sorted(near, key=lambda x: -x["impr"])[:20]
    res["gsc_places"] = {k: {"clicks": v["clicks"], "impr": v["impr"], "pos": v["pi"] / v["impr"] if v["impr"] else None,
                             "ctr": v["clicks"] / v["impr"] if v["impr"] else None, "n_queries": v["n"], "top_query": v["top"]}
                         for k, v in place_stats.items()}

    # Breyting milli ára (sept.–nóv.)
    a = {r["query"]: r for r in _read(W / "gsc_query_sepnov2025.csv")}
    b = {r["query"]: r for r in _read(W / "gsc_query_sepnov2026.csv")}
    ch = []
    for q in set(a) | set(b):
        ia, ib = _num(a.get(q, {}).get("impressions")), _num(b.get(q, {}).get("impressions"))
        ca, cb = _num(a.get(q, {}).get("clicks")), _num(b.get(q, {}).get("clicks"))
        if max(ia, ib) >= 500:
            ch.append({"q": q, "impr25": ia, "impr26": ib, "clicks25": ca, "clicks26": cb, "d_impr": ib - ia, "theme": theme_of(q)})
    res["gsc_rising"] = sorted([x for x in ch if x["d_impr"] > 0], key=lambda x: -x["d_impr"])[:15]
    res["gsc_falling"] = sorted([x for x in ch if x["d_impr"] < 0], key=lambda x: x["d_impr"])[:15]
    res["gsc_yoy_rule"] = "Sept.–nóv. 2026 borið saman við sama tímabil 2025. Orð með færri en 50 birtingar á tímabili teljast 0 það tímabil."

    # Síður
    pages = []
    for r in _read(W / "gsc_page_12m.csv"):
        path = r["page"].replace("https://www.northiceland.is", "") or "/"
        lang = "is" if path.startswith("/is") else ("en" if path.startswith("/en") else "annað")
        pages.append({"path": path, "lang": lang, "clicks": _num(r["clicks"]), "impr": _num(r["impressions"]), "pos": _num(r["position"]),
                      "ctr": _num(r["clicks"]) / _num(r["impressions"]) if _num(r["impressions"]) else None})
    res["gsc_pages"] = sorted(pages, key=lambda x: -x["clicks"])[:30]
    lang = defaultdict(lambda: [0.0, 0.0])
    for p in pages:
        lang[p["lang"]][0] += p["clicks"]; lang[p["lang"]][1] += p["impr"]
    res["gsc_lang"] = {k: {"clicks": v[0], "impr": v[1]} for k, v in lang.items()}

    # ---------- Meta ----------
    mc = _read(W / "meta_campaign_country_month.csv")
    meta = None
    if mc:
        camp = defaultdict(lambda: {"spend": 0.0, "impr": 0.0, "clicks": 0.0, "link": 0.0, "is_impr": 0.0, "months": set(), "obj": None})
        for r in mc:
            c = camp[r["campaign"]]
            c["spend"] += _num(r["spend"]); c["impr"] += _num(r["impressions"]); c["clicks"] += _num(r["clicks"]); c["link"] += _num(r["link_clicks"])
            if r["country"] in ("Iceland", "IS"):
                c["is_impr"] += _num(r["impressions"])
            c["months"].add(r["year_month"]); c["obj"] = r.get("campaign_objective") or c["obj"]
        aud = {k: ("innlent" if v["impr"] and v["is_impr"] / v["impr"] >= 0.5 else "erlent") for k, v in camp.items()}
        monthly = defaultdict(lambda: {"erlent": [0.0, 0.0, 0.0], "innlent": [0.0, 0.0, 0.0]})
        bycountry = defaultdict(lambda: defaultdict(lambda: [0.0, 0.0, 0.0]))
        for r in mc:
            g = aud[r["campaign"]]; m = monthly[r["year_month"]][g]
            m[0] += _num(r["spend"]); m[1] += _num(r["impressions"]); m[2] += _num(r["link_clicks"])
            bycountry[r["country"]][r["year_month"]][0] += _num(r["spend"]) if g == "erlent" else 0
            bycountry[r["country"]][r["year_month"]][1] += _num(r["impressions"]) if g == "erlent" else 0
            bycountry[r["country"]][r["year_month"]][2] += _num(r["link_clicks"]) if g == "erlent" else 0
        mlist = sorted(monthly)
        mlast12 = [m for m in mlist if m in yms12] or mlist[-12:]
        def s12(g, i):
            return sum(monthly[m][g][i] for m in mlast12)
        cc = []
        for c, d in bycountry.items():
            sp = sum(v[0] for k, v in d.items() if k in mlast12)
            if sp <= 0 or c.lower() in ("unknown", ""):
                continue
            cc.append({"en": c, "is": NAMES.get(c, c), "spend12": sp, "impr12": sum(v[1] for k, v in d.items() if k in mlast12),
                       "link12": sum(v[2] for k, v in d.items() if k in mlast12)})
        tsp = sum(x["spend12"] for x in cc) or 1
        for x in cc:
            x["share12"] = x["spend12"] / tsp
        cc.sort(key=lambda x: -x["spend12"])
        winter = [m for m in mlast12 if int(m[4:]) in (1, 2, 3, 4, 10, 11, 12)]
        camps = [{"name": k, "aud": aud[k], "obj": v["obj"], "spend": v["spend"], "impr": v["impr"], "link": v["link"],
                  "cpl": v["spend"] / v["link"] if v["link"] else None, "first": min(v["months"]), "last": max(v["months"])}
                 for k, v in camp.items() if v["spend"] >= 1]
        camps.sort(key=lambda x: -x["spend"])
        ages = _read(W / "meta_age_traffic.csv")
        meta = {"currency": "USD", "period": {"from": mlast12[0], "to": mlast12[-1]},
                "monthly": [{"p": f"{m[:4]}-{m[4:]}", "spend_erl": monthly[m]["erlent"][0], "spend_inn": monthly[m]["innlent"][0],
                             "link_erl": monthly[m]["erlent"][2], "impr_erl": monthly[m]["erlent"][1]} for m in mlist],
                "total12": {"spend_erl": s12("erlent", 0), "spend_inn": s12("innlent", 0), "impr_erl": s12("erlent", 1), "link_erl": s12("erlent", 2)},
                "winter_share12": (sum(monthly[m]["erlent"][0] for m in winter) / s12("erlent", 0)) if s12("erlent", 0) else None,
                "countries": cc[:20], "campaigns": camps[:25],
                "ages": [{"age": r["age"], "spend": _num(r["spend"]), "impr": _num(r["impressions"]), "link": _num(r["link_clicks"])} for r in ages if r["age"] != "Unknown"],
                "rule": "Herferð telst innlend ef ≥50% birtinga voru á Íslandi (t.d. Mannamót og viðburðir fyrir fyrirtæki); annars erlend."}
    res["meta"] = meta

    # ---------- Markaðstafla: allt parað eftir löndum ----------
    nights = defaultdict(dict)
    t = payload.get("nights_by_nationality_year")
    if t:
        ci = {c: i for i, c in enumerate(t["cols"])}
        for r in t["rows"]:
            if r[ci["geo_id"]] == "nordurland":
                nights[r[ci["nationality"]]][int(r[ci["year"]])] = r[ci["value"]]
    ny = max((y for d in nights.values() for y in d), default=None)
    fn = nights.get("Útlendingar", {}).get(ny)
    ga = defaultdict(float)
    for r in _read(W / "ga4_nordurland_country_month.csv"):
        s, u = int(r["sessions"]), int(r["active_users"])
        if r["year_month"] in yms12 and not (s >= 500 and u / s >= 0.97):
            ga[r["country"]] += s
    mh = payload.get("markhopar") or {}
    mhw = {}
    for g in mh.get("groups", []):
        for k, v in g.get("share_by_market", {}).items():
            mhw.setdefault(k, {})[g["id"]] = v
    gscd = {x["en"]: x for x in countries}
    metad = {x["en"]: x for x in (meta or {}).get("countries", [])}
    cands = set(list(gscd)[:0])
    cands |= {x["en"] for x in countries[:20]} | set(metad) | {c for c, v in ga.items() if v >= 1000}
    cands |= {en for en, isn in NAMES.items() if nights.get(HAG.get(isn, isn), {}).get(ny, 0) >= 10000}
    cands.discard("Iceland"); cands.discard("(not set)"); cands.discard("Unknown")
    mt = []
    for en in cands:
        isn = NAMES.get(en, en); hn = HAG.get(isn, isn)
        n = nights.get(hn, {})
        g = gscd.get(en, {}); m = metad.get(en, {})
        mt.append({"en": en, "is": isn, "nights": n.get(ny), "nights_share": (n.get(ny) / fn) if n.get(ny) and fn else None,
                   "nights_ch19": (n[ny] / n[2019] - 1) if n.get(ny) and n.get(2019) else None,
                   "ga12": ga.get(en) or None, "gsc_clicks12": g.get("clicks12"), "gsc_impr12": g.get("impr12"),
                   "gsc_sn_ch": (g["impr_sn26"] / g["impr_sn25"] - 1) if g.get("impr_sn25") else None,
                   "meta_spend12": m.get("spend12"), "meta_share12": m.get("share12"), "meta_link12": m.get("link12"),
                   "mh": mhw.get(isn)})
    mt.sort(key=lambda x: -(x["nights"] or 0) - (x["gsc_impr12"] or 0) / 1000)
    res["markets"] = mt
    res["markets_year"] = ny

    res["recs"] = _recs(res, payload)
    return res


def _pct(v, d=0):
    return "–" if v is None else f"{v * 100:.{d}f}%".replace(".", ",")


def _n(v):
    return "–" if v is None else f"{v:,.0f}".replace(",", ".")


def _d(v, d=1):
    return "–" if v is None else f"{v:.{d}f}".replace(".", ",")


def _recs(r: dict, payload: dict) -> list[dict]:
    """Tillögur: hver tillaga segir hvaða tölur kveiktu á henni. Reglurnar eru einfaldar og sýnilegar."""
    out = []
    near = r.get("gsc_near_top") or []
    if near:
        top = near[:5]
        out.append({"area": "Efni og leit", "title": "Styrkja síður sem birtast oft en fá fáa smelli",
                    "why": "; ".join(f"„{q['q']}“: {_n(q['impr'])} birtingar, staða {_d(q['pos'])}, {_pct(q['ctr'], 1)} smella" for q in top) + ".",
                    "do": "Fara yfir titil, lýsingu og fyrstu efnisgrein síðnanna sem birtast fyrir þessi orð og bæta við svörum við því sem fólk leitar að (opnunartími, aðgengi að vetri, fjarlægðir).",
                    "rule": "Orð með ≥2.000 birtingar og meðalstöðu 4–15 síðustu 12 mánuði."})
    gp = r.get("gsc_places") or {}
    low = sorted([(k, v) for k, v in gp.items() if v["impr"] >= 20000 and (v["ctr"] or 0) < 0.01], key=lambda kv: -kv[1]["impr"])[:4]
    if low:
        out.append({"area": "Staðir", "title": "Fjölsóttir staðir þar sem fólk velur aðrar síður en okkar",
                    "why": "; ".join(f"{k}: {_n(v['impr'])} birtingar, {_pct(v['ctr'], 1)} smella, staða {_d(v['pos'])}" for k, v in low) + ".",
                    "do": "Gera síður þessara staða að bestu upplýsingunum á netinu (myndir, kort, árstíðir, aðgengi, næsta þjónusta) og tengja þær við fyrirtæki í nágrenninu.",
                    "rule": "Staðir með ≥20.000 birtingar og undir 1% smellihlutfall."})
    meta = r.get("meta")
    mt = r.get("markets") or []
    if meta and mt:
        gaps = [m for m in mt if (m["nights_share"] or 0) >= 0.03 and (m["meta_share12"] or 0) < 0.02]
        heavy = [m for m in mt if (m["meta_share12"] or 0) >= 0.15]
        if gaps:
            out.append({"area": "Auglýsingar", "title": "Stórir markaðir sem auglýsingarnar ná ekki til",
                        "why": "; ".join(f"{m['is']}: {_pct(m['nights_share'])} erlendra gistinátta {r['markets_year']}, {_pct(m['meta_share12'] or 0)} af auglýsingafé" for m in gaps[:5]) + ".",
                        "do": "Áherslan á Bretland fylgir beinu flugi til Akureyrar. Rétt er að meta hvort litlar, mælanlegar prófanir á þessum mörkuðum eigi rétt á sér, t.d. með ferðaskrifstofum sem selja Norðurland þar eða í tengslum við Zürich- og Amsterdam-flugin.",
                        "rule": "Markaðir með ≥3% erlendra gistinátta á Norðurlandi og <2% af erlendu auglýsingafé Meta síðustu 12 mánuði."})
        if heavy:
            out.append({"area": "Auglýsingar", "title": "Auglýsingafé er bundið fáum löndum",
                        "why": "; ".join(f"{m['is']}: {_pct(m['meta_share12'])} af fé, {_pct(m['nights_share'])} erlendra gistinátta" + (f", Google-birtingar sept.–nóv. {'+' if (m['gsc_sn_ch'] or 0) > 0 else ''}{_pct(m['gsc_sn_ch'])}" if m['gsc_sn_ch'] is not None else '') for m in heavy) + ".",
                        "do": "Bera mánaðarlega saman leit, heimsóknir og gistinætur frá þessum löndum við auglýsingaféð. Gistinætur ná ekki til allra farþega beina flugsins sem gista utan skráðra gististaða.",
                        "rule": "Lönd með ≥15% af erlendu auglýsingafé."})
        ws = meta.get("winter_share12")
        if ws is not None:
            out.append({"area": "Árstíðir", "title": "Auglýsingar eftir árstíðum",
                        "why": f"{_pct(ws)} af erlendu auglýsingafé síðustu 12 mánaða fór í okt.–apríl, þegar aðeins um 22% gistinátta á Norðurlandi falla.",
                        "do": "Halda vetraráherslunni og tengja hana beinu flugi (easyJet frá London og Manchester) þar sem hægt er að mæla árangur í komum.",
                        "rule": "Hlutfall auglýsingafjár í okt.–apríl."})
        ages = meta.get("ages") or []
        ts = sum(a["impr"] for a in ages)
        if ts:
            o55 = sum(a["impr"] for a in ages if a["age"] in ("55-64", "65+")) / ts
            u45 = sum(a["impr"] for a in ages if a["age"] in ("18-24", "25-34", "35-44")) / ts
            out.append({"area": "Markhópar", "title": "Hvaða markhóp ná auglýsingarnar til?",
                        "why": f"{_pct(o55)} birtinga umferðarherferða fóru til 55 ára og eldri, {_pct(u45)} til yngri en 45. Í markhópagreiningu Íslandsstofu eru 34% Sjálfstæða landkönnuðarins 55+ en 68% Lífsglaða heimshornaflakkarans undir 45.",
                        "do": "Aldursdreifingin líkist Sjálfstæða landkönnuðinum mun meira en heimshornaflakkaranum. Ef markmiðið er líka að ná til yngri hópsins þarf að skoða efni, miðla og markhópastillingar sérstaklega.",
                        "rule": "Aldursskipting birtinga í herferðum með „Traffic“ í heiti síðustu 12 mánuði."})
    for a in r.get("gsc_anomalies") or []:
        out.append({"area": "Gagnagæði", "title": f"Óeðlilegar birtingar fyrir „{a['q']}“",
                    "why": f"{_n(a['impr'])} birtingar ({_pct(a['share'])} allra birtinga í leitarorðaskránni) en {_n(a['clicks'])} smellir.",
                    "do": "Skoða orðið í Search Console eftir mánuðum og tegund leitar (vefur, myndir). Talan er höfð utan við aðrar tillögur og samantekt staða þar til skýring finnst.",
                    "rule": "Leitarorð með >3% allra birtinga og smellihlutfall undir 0,1%."})
    ice = r.get("gsc_iceland_share")
    if ice is not None:
        out.append({"area": "Efni og leit", "title": "Hverjir finna vefinn í Google?",
                    "why": f"{_pct(ice)} smella úr Google-leit síðustu 12 mánuði komu frá Íslandi. Algengustu erlendu löndin: " +
                           ", ".join(f"{c['is']} {_pct(c['share12'])}" for c in [c for c in (r.get('gsc_countries') or []) if c['en'] != 'Iceland'][:5]) + ".",
                    "do": "Enska efnið ber erlenda leit; forgangsraða uppfærslum þar sem erlendar birtingar eru mestar.",
                    "rule": "Smellir úr Search Console eftir löndum."})
    return out
