"""Efnahagsleg áhrif ferðaþjónustu: útgjöld, hagkerfi Norðurlands, ríki, sveitarfélög og fyrirtæki.

Mælt (Hagstofa, landsvísu):
  SAM08002 útgjöld erlendra og innlendra ferðamanna eftir atvinnugreinum, SAM08008 ferðaþjónustureikningar (hlutur í VLF),
  SAM08010 vinnuafl í ferðaþjónustu, SAM08050 VSK-velta einkennandi greina.
Mælt (Norðurland): launagreiðslur og launþegar í einkennandi greinum eftir sveitarfélögum (TEK02004, í útflutningi),
  gistinætur eftir landshlutum (SAM01601), úthlutanir Framkvæmdasjóðs og landsáætlunar.
Áætlað (merkt sem áætlun, aðferð skráð við hverja tölu):
  – hlutur Norðurlands af útgjöldum ferðamanna = útgjöld á landsvísu (án millilandaflugs) × hlutur Norðurlands af gistinóttum
  – útsvar af launum í ferðaþjónustu = laun × (1 − 4% iðgjald launþega) × vegið meðalútsvar (aðferð SAF og Sambands ísl. sveitarfélaga)

Hagstofugögnin eru sótt beint úr PX-vefþjónustu við útflutning; síðasta svar er vistað í data/inbox/hagstofa_ahrif/
og notað ef vefþjónustan svarar ekki.
"""
from __future__ import annotations

import json
import urllib.request
from collections import defaultdict
from pathlib import Path

PX = "https://px.hagstofa.is/pxis/api/v1/is/"
TSA = "Efnahagur/thjodhagsreikningar/ferdathjonustureikningar/ferdathjonustureikningar/"
TABLES = {
    "SAM08000": TSA + "SAM08000.px",
    "SAM08002": TSA + "SAM08002.px",
    "SAM08008": TSA + "SAM08008.px",
    "SAM08010": TSA + "SAM08010.px",
    "SAM08050": "Atvinnuvegir/ferdathjonusta/ferdaidnadurhagvisar/SAM08050.px",
}
UTSVAR = 0.1494          # vegið meðalútsvar 2025 og 2026 (fjármála- og efnahagsráðuneytið, 23.12.2025)
PENSION = 0.04           # iðgjald launþega í lífeyrissjóð er frádráttarbært frá útsvarsstofni


def _fetch(root: Path, key: str) -> dict | None:
    cache = root / "data" / "inbox" / "hagstofa_ahrif" / f"{key}.json"
    try:
        url = PX + TABLES[key]
        meta = json.load(urllib.request.urlopen(url, timeout=30))
        q = {"query": [{"code": v["code"], "selection": {"filter": "all", "values": ["*"]}} for v in meta["variables"]],
             "response": {"format": "json"}}
        req = urllib.request.Request(url, data=json.dumps(q).encode(), headers={"Content-Type": "application/json"})
        data = json.load(urllib.request.urlopen(req, timeout=60))
        out = {"meta": meta, "data": data}
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
        return out
    except Exception as e:  # noqa: BLE001
        print(f"  ! {key}: {e} – nota vistað afrit" if cache.exists() else f"  ! {key}: {e}")
        return json.loads(cache.read_text(encoding="utf-8")) if cache.exists() else None


def _rows(t: dict):
    """Skilar (dict af gildistextum eftir breytu, gildi)."""
    vars_ = t["meta"]["variables"]
    look = [{c: tx for c, tx in zip(v["values"], v["valueTexts"])} for v in vars_]
    codes = [v["code"] for v in vars_]
    for r in t["data"]["data"]:
        val = r["values"][0]
        try:
            val = float(val)
        except ValueError:
            val = None
        yield {codes[i]: look[i].get(k, k) for i, k in enumerate(r["key"])}, val


def _tab(payload, key):
    t = payload.get(key)
    if not t:
        return []
    return [dict(zip(t["cols"], r)) for r in t["rows"]]


def build(root: Path, payload: dict) -> dict | None:
    res: dict = {"notes": []}
    # ---------- Landsvísu: ferðaþjónustureikningar ----------
    t = _fetch(root, "SAM08008")
    if t:
        tsa = defaultdict(dict)
        for d, v in _rows(t):
            tsa[int(d["Ár"])][d["Eining"]] = v
        res["tsa"] = [{"y": y, "gdp_share": x.get("Hlutfall ferðaþjónustu af vergri landsframleiðslu (%)"),
                       "gdp_isk": x.get("Hlutur ferðaþjónustu í vergri landsframleiðslu"),
                       "hours_share": x.get("Hlutfall ferðaþjónustu af heildarvinnustundum (%)")} for y, x in sorted(tsa.items())]
    t = _fetch(root, "SAM08002")
    spend = defaultdict(lambda: defaultdict(dict))  # tegund -> ár -> grein -> m.kr.
    if t:
        for d, v in _rows(t):
            tg = d["Tegund"].lstrip("- ").strip()
            spend[tg][int(d["Ár"])][d["Atvinnugrein"].lstrip("- ").strip()] = v
        F, I = spend.get("Útgjöld erlendra ferðamanna", {}), spend.get("Útgjöld innlendra ferðamanna", {})
        yrs = sorted(set(F) & set(I))
        res["spend_years"] = [{"y": y, "foreign": F[y].get("Alls"), "domestic": I[y].get("Alls")} for y in yrs]
        ly = yrs[-1] if yrs else None
        if ly:
            res["spend_year"] = ly
            res["spend_by_industry"] = [{"ind": k, "foreign": F[ly].get(k), "domestic": I[ly].get(k)}
                                        for k in F[ly] if k not in ("Alls", "Einkennandi atvinnugreinar í ferðaþjónustu", "Aðrar atvinnugreinar")]
    # Útgjöld farþega skemmtiferðaskipa (daggesta) eru hluti af útgjöldum erlendra ferðamanna í SAM08002
    day = {}
    t = _fetch(root, "SAM08000")
    if t:
        for d, v in _rows(t):
            if d["Ferðamenn"].startswith("Daggestir") and d["Atvinnugrein"] == "Heildarneysla erlendra ferðamanna" and v is not None:
                day[int(d["Ár"])] = v
    res["cruise_day_national"] = [[y, v] for y, v in sorted(day.items())]
    t = _fetch(root, "SAM08010")
    if t:
        lab = defaultdict(dict)
        for d, v in _rows(t):
            if d["Mælikvarði"] == "Starfandi":
                lab[int(d["Ár"])][d["Tegund"].lstrip("- ").strip()] = v
        res["labour"] = [{"y": y, "total": x.get("Alls"), "core": x.get("Einkennandi atvinnugreinar í ferðaþjónustu"),
                          "lodging": x.get("Gistiþjónusta"), "food": x.get("Veitingaþjónusta")} for y, x in sorted(lab.items())]
    t = _fetch(root, "SAM08050")
    if t:
        vat = defaultdict(lambda: defaultdict(dict))
        for d, v in _rows(t):
            if d["Velta/Breyting milli ára"].startswith("Velta") and v is not None:
                vat[d["Atvinnugrein (ÍSAT2008)"]][int(d["Ár"])][d["Tímabil"]] = v
        per = ["Jan.-feb.", "Mars-apríl", "Maí-júní", "Júlí-ágúst", "Sept.-okt.", "Nóv.-des."]
        alls = vat.get("Alls", {})
        ly = max(alls) if alls else None
        if ly:
            n = len(alls[ly]); pp = per[:n]
            def ytd(ind, y):
                x = vat.get(ind, {}).get(y, {})
                return sum(x[p] for p in pp) if all(p in x for p in pp) else None
            res["vat"] = {"year": ly, "periods": n, "last_period": pp[-1],
                          "by_industry": [{"ind": k.split(": ", 1)[-1], "ytd": ytd(k, ly), "ytd_prev": ytd(k, ly - 1)} for k in vat if k != "Alls"],
                          "total": {"ytd": ytd("Alls", ly), "ytd_prev": ytd("Alls", ly - 1)},
                          "years": [{"y": y, "v": sum(x.values())} for y, x in sorted(alls.items()) if len(x) == 6]}

    # ---------- Norðurland: gistinætur og áætlaður hlutur útgjalda ----------
    nights = defaultdict(dict)
    for r in _tab(payload, "nights_by_nationality_year"):
        nights[(r["geo_id"], r["nationality"])][int(r["year"])] = r["value"]
    est = []
    for y in [x["y"] for x in res.get("spend_years", [])]:
        nf, isf = nights.get(("nordurland", "Útlendingar"), {}).get(y), nights.get(("is", "Útlendingar"), {}).get(y)
        nd, isd = nights.get(("nordurland", "Ísland"), {}).get(y), nights.get(("is", "Ísland"), {}).get(y)
        F, I = spend["Útgjöld erlendra ferðamanna"][y], spend["Útgjöld innlendra ferðamanna"][y]
        if not (nf and isf and nd and isd):
            continue
        # Daggestir (skemmtiferðaskip) gista ekki á gististöðum og eru því teknir út og metnir sér (cruise_econ)
        f_base = (F.get("Alls") or 0) - (F.get("Farþegaflutningar með flugi") or 0) - (day.get(y) or 0)
        # innlendir: ferðaskrifstofuþjónusta er að mestu ferðir Íslendinga til útlanda og fellur ekki til innanlands í landshlutum
        d_base = (I.get("Alls") or 0) - (I.get("Farþegaflutningar með flugi") or 0) - (I.get("Ferðaskrifstofur") or 0)
        cr = next((c for c in (payload.get("cruise_econ") or {}).get("years", []) if c.get("y") == y and c.get("booking") == "completed"), None)
        est.append({"y": y, "share_f": nf / isf, "share_d": nd / isd, "base_f": f_base, "base_d": d_base, "day_national": day.get(y),
                    "north_f": f_base * nf / isf, "north_d": d_base * nd / isd,
                    "north_cruise": (cr["spend_isk"] / 1e6) if cr and cr.get("spend_isk") else None})
    res["north_spend_est"] = est
    res["north_spend_method"] = ("Útgjöld ferðamanna sem gista (ferðaþjónustureikningar Hagstofu) án flugfargjalda – og hjá Íslendingum án ferðaskrifstofuþjónustu, sem er að mestu vegna utanlandsferða – margfölduð með hlut "
                                 "Norðurlands af gistinóttum á skráðum gististöðum, sitt í hvoru lagi fyrir erlenda og innlenda ferðamenn. "
                                 "Gert er ráð fyrir sömu útgjöldum á gistinótt og á landinu öllu; dagsferðir, gisting hjá vinum, sumarhús og óskráð gisting "
                                 "eru ekki teknar sérstaklega með. Útgjöld farþega skemmtiferðaskipa eru tekin út úr landstölunni (Hagstofa telur þá sem daggesti) "
                                 "og í staðinn bætt við áætlun mælaborðsins fyrir norðlenskar hafnir (rými × nýting × hlutfall í land × útgjöld úr könnunum RMF). "
                                 "Talan er stærðargráða, ekki mæling.")

    # ---------- Laun, útsvar ----------
    W = defaultdict(lambda: defaultdict(float)); N = defaultdict(lambda: defaultdict(list))
    for r in _tab(payload, "wages_monthly"):
        y = int(r["p"][:4])
        if r["measure"] == "wages" and r["value"] is not None:
            W[(r["geo_id"], r["grp"])][y] += r["value"]
        if r["measure"] == "wage_earners" and r["value"] is not None:
            N[(r["geo_id"], r["grp"])][y].append(r["value"])
    months = defaultdict(set)
    for r in _tab(payload, "wages_monthly"):
        if r["geo_id"] == "nordurland" and r["measure"] == "wages" and r["grp"] == "Einkennandi greinar ferðaþjónustu":
            months[int(r["p"][:4])].add(r["p"])
    full = sorted(y for y, m in months.items() if len(m) == 12)
    TG = "Einkennandi greinar ferðaþjónustu"
    if full:
        Y = full[-1]
        res["wage_year"] = Y
        def blk(g):
            w, wa = W[(g, TG)].get(Y), W[(g, "Alls")].get(Y)
            e = N[(g, TG)].get(Y)
            return {"wages": w, "share": w / wa if w and wa else None, "earners": sum(e) / len(e) if e else None,
                    "utsvar": w * (1 - PENSION) * UTSVAR if w else None,
                    "wages19": W[(g, TG)].get(2019), "series": [[y, W[(g, TG)].get(y), (W[(g, TG)].get(y) or 0) / W[(g, "Alls")][y] if W[(g, "Alls")].get(y) else None] for y in full]}
        res["regions"] = {g: blk(g) for g in ("nordurland", "ne", "nv", "is")}
        pop = {}
        for r in _tab(payload, "population"):
            if int(r["y"]) == Y:
                pop[r["geo_id"]] = r["value"]
        mun_n = defaultdict(float)
        for r in _tab(payload, "municipality_yearly"):
            if int(r.get("y", r.get("year", 0)) or 0) == Y and r.get("measure", "overnight_stays") == "overnight_stays" and r.get("nationality", "Alls") == "Alls":
                mun_n[r["geo_id"]] += r["value"] or 0
        muns = []
        for (g, grp) in list(W):
            if grp != TG or not g.startswith("mun."):
                continue
            b = blk(g)
            muns.append({"geo": g, **{k: b[k] for k in ("wages", "share", "earners", "utsvar", "wages19")},
                         "pop": pop.get(g), "nights": mun_n.get(g) or None})
        muns.sort(key=lambda x: -(x["wages"] or 0))
        res["municipalities"] = muns
        res["utsvar_method"] = (f"Laun í einkennandi greinum ferðaþjónustu (staðgreiðsluskrá, eftir búsetu launþega) × (1 − {PENSION:.0%} iðgjald launþega) "
                                f"× vegið meðalútsvar {UTSVAR * 100:.2f}%. ".replace(".", ",", 1) + f"Sama nálgun og SAF og Samband íslenskra sveitarfélaga nota (útsvarshlutfall × "
                                "launafjárhæð). Útsvarshlutfall einstakra sveitarfélaga er á bilinu um 14,5–14,97% og er ekki notað sérstaklega. "
                                "Fasteignaskattur af gisti- og veitingastöðum er ekki með (krefst fasteignamats frá HMS).")

    # ---------- Ríkið leggur til ----------
    inv = defaultdict(float)
    for r in _tab(payload, "fs_agg"):
        if r["geo_id"] == "nordurland" and r["measure"] == "grant_amount" and r["value"]:
            inv[int(r["y"])] += r["value"]
    res["fs_grants"] = sorted([[y, v] for y, v in inv.items()])

    # ---------- Kannanir sem ná til Norðurlands ----------
    rb = payload.get("rmf_beint") or {}
    ce = payload.get("cruise_econ") or {}
    res["surveys"] = {"rmf_beint": {"title": rb.get("title"), "year": rb.get("year"), "url": rb.get("url"), "figures": rb.get("figures")},
                      "cruise": {"years": ce.get("years"), "ports": ce.get("ports")}}
    res["gaps"] = [
        "Verg landsframleiðsla eftir landshlutum: nýjasta útgáfa Byggðastofnunar og Hagfræðistofnunar (Hagvöxtur landshluta) nær til 2017. Hagstofa birtir ekki landshlutareikninga.",
        "Kortavelta erlendra ferðamanna eftir landshlutum er ekki birt opinberlega (Rannsóknasetur verslunarinnar birtir landstölur).",
        "VSK-velta eftir landshlutum er ekki birt; aðeins landstölur einkennandi greina (SAM08050).",
        "Gistináttaskattur rennur í ríkissjóð og er ekki birtur eftir landshlutum.",
        "Fasteignaskattur af gisti- og veitingahúsum: krefst fasteignamats eftir notkun frá HMS (aðferð SAF og Sambandsins).",
        "Fjöldi og afkoma ferðaþjónustufyrirtækja eftir landshlutum er ekki birt (Hagstofa FYR08000 er landstölur).",
    ]
    return res
