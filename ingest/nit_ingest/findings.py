"""Lykilniðurstöður fyrir hverja síðu mælaborðsins, skrifaðar fyrir þrjá markhópa.

Markhópar: f = fyrirtæki í ferðaþjónustu, s = sveitarfélög, r = ríki/stjórnvöld.
Hver niðurstaða: {"tone": pos|neg|neu, "text": ..., "aud": [...], "act": "hvað má gera", "src": "heimild"}.
Allt er reiknað úr gögnum sem þegar eru í gagnagrunninum eða útflutningnum – engar tölur eru handskrifaðar hér.
Fylgni er aldrei sett fram sem orsök; aðgerðir eru tillögur til umræðu, ekki niðurstöður.
"""
from __future__ import annotations

import datetime as dt

MON = ["jan.", "feb.", "mars", "apríl", "maí", "júní", "júlí", "ágúst", "sept.", "okt.", "nóv.", "des."]


def _f(v, d=0):
    if v is None:
        return "–"
    s = f"{abs(v):,.{d}f}".replace(",", "§").replace(".", ",").replace("§", ".")
    return ("−" if v < 0 else "") + s


def _p(v, d=1):
    if v is None:
        return "–"
    return ("+" if v > 0 else "") + _f(v * 100, d) + "%"


def _sh(v, d=0):
    """Hlutfall (ekki breyting): aldrei með formerki."""
    if v is None:
        return "–"
    return _f(v * 100, d) + "%"


def _tone(ch, good_up=True, tol=0.01):
    if ch is None:
        return "neu"
    if abs(ch) < tol:
        return "neu"
    return "pos" if (ch > 0) == good_up else "neg"


class Q:
    def __init__(self, conn):
        self.c = conn

    def monthly(self, ds, measure, geo, dims: dict | None = None, view="mart.obs_with_north"):
        sql = f"""SELECT period, value FROM {view} WHERE dataset_id=%s AND measure=%s AND geo_id=%s
                  AND grain='month' AND value IS NOT NULL"""
        args = [ds, measure, geo]
        for k, v in (dims or {}).items():
            sql += " AND dims->>%s = %s"
            args += [k, v]
        return {(p.year, p.month): float(v) for p, v in self.c.execute(sql, args).fetchall()}

    @staticmethod
    def ysum(m, y):
        v = [m.get((y, k)) for k in range(1, 13)]
        return sum(v) if all(x is not None for x in v) else None

    @staticmethod
    def yavg(m, y):
        s = Q.ysum(m, y)
        return s / 12 if s is not None else None

    @staticmethod
    def last(m):
        return max(m) if m else None

    @staticmethod
    def ytd(m, y, upto):
        v = [m.get((y, k)) for k in range(1, upto + 1)]
        return sum(v) if all(x is not None for x in v) else None


def build(conn, payload: dict) -> dict:
    q = Q(conn)
    out: dict[str, list] = {}

    def add(page, tone, text, aud, act=None, src=None):
        out.setdefault(page, []).append({"tone": tone, "text": text, "aud": aud, "act": act, "src": src})

    # ---------- Gisting ----------
    N = q.monthly("hagstofa.SAM01601", "overnight_stays", "nordurland", {"nationality": "Alls"})
    NF = q.monthly("hagstofa.SAM01601", "overnight_stays", "nordurland", {"nationality": "Útlendingar"})
    ND = q.monthly("hagstofa.SAM01601", "overnight_stays", "nordurland", {"nationality": "Ísland"})
    IS = q.monthly("hagstofa.SAM01601", "overnight_stays", "is", {"nationality": "Alls"})
    ly = max(y for (y, m) in N if q.ysum(N, y) is not None) if N else None
    if ly:
        a, b, c19 = q.ysum(N, ly), q.ysum(N, ly - 1), q.ysum(N, 2019)
        add("gisting", _tone(a / b - 1), f"Gistinætur á Norðurlandi voru {_f(a)} árið {ly}, {_p(a / b - 1)} frá {ly - 1} og "
            f"{_p(a / c19 - 1)} frá 2019.", ["f", "s", "r"],
            "Grunntala fyrir áætlanir sveitarfélaga og rekstraráætlanir fyrirtækja.", "SAM01601")
        f, f19, d, d19 = q.ysum(NF, ly), q.ysum(NF, 2019), q.ysum(ND, ly), q.ysum(ND, 2019)
        if f and f19 and d and d19:
            gf, gd = f / f19 - 1, d / d19 - 1
            add("gisting", "neg" if gf < gd - 0.1 else "pos",
                f"Frá 2019 hefur erlendum gistinóttum {'fjölgað' if gf >= 0 else 'fækkað'} um {_f(abs(gf) * 100)}% en innlendum {'fjölgað' if gd >= 0 else 'fækkað'} um {_f(abs(gd) * 100)}%. "
                + (f"Íslendingar standa undir {_sh((d - d19) / ((f - f19) + (d - d19)))} af fjölguninni." if (f - f19) + (d - d19) > 0 and d > d19 else ""),
                ["f", "r"], "Til umræðu: hvaða leiðir gætu aukið hlut erlendra gesta (t.d. beint flug, markaðssókn)?", "SAM01601")
    H = q.monthly("hagstofa.SAM01102", "hotel_overnight_stays", "nordurland", {"nationality": "Alls"})
    if H:
        y, m = q.last(H)
        a, b = q.ytd(H, y, m), q.ytd(H, y - 1, m)
        if a and b:
            add("gisting", _tone(a / b - 1), f"Hótelgistinætur jan.–{MON[m - 1]} {y}: {_f(a)}, {_p(a / b - 1)} frá sama tíma í fyrra.",
                ["f"], None, "SAM01102")
    O = q.monthly("hagstofa.SAM01104", "room_occupancy", "nordurland")
    if O and ly:
        yr = [O.get((ly, k)) for k in range(1, 13)]
        if all(v is not None for v in yr):
            ann = sum(yr) / 12
            win = sum(yr[i] for i in (0, 1, 2, 3, 9, 10, 11)) / 7
            add("gisting", "neg" if win < 40 else "neu",
                f"Herbergjanýting hótela var {_f(ann)}% að meðaltali árið {ly} en aðeins {_f(win)}% í vetrarmánuðunum (okt.–apríl).",
                ["f", "s"], "Til umræðu: ónýtt herbergi að vetri eru rými til vaxtar án nýrra gististaða.",
                "SAM01104")

    # ---------- Árstíðasveiflur ----------
    if ly and N and IS:
        def winter_share(m, y):
            t = q.ysum(m, y)
            return sum(m[(y, k)] for k in (1, 2, 3, 4, 10, 11, 12)) / t if t else None
        wn, wi, w19 = winter_share(N, ly), winter_share(IS, ly), winter_share(N, 2019)
        jul = N[(ly, 7)] / q.ysum(N, ly)
        add("arstidir", "neg", f"{_f(wn * 100)}% gistinátta á Norðurlandi eru utan sumars (okt.–apríl) en {_f(wi * 100)}% á landinu öllu. "
            f"Júlí einn ber {_f(jul * 100)}% ársins.", ["f", "s", "r"],
            "Árstíðasveifla þýðir lausráðið starfsfólk, lága nýtingu fjárfestinga og álag á innviði á sumrin. "
            "Vetrarmarkaðssetning og samgöngur að vetri eru lykilatriði.", "SAM01601")
        if w19:
            add("arstidir", _tone(wn - w19, tol=0.005), f"Hlutfall utan sumars var {_f(w19 * 100)}% árið 2019 og {_f(wn * 100)}% árið {ly}.",
                ["f", "s"], None, "SAM01601")

    # ---------- Sveitarfélög ----------
    rows = conn.execute("""SELECT geo_id, geo_name, extract(year from period)::int y, sum(value), count(*)
                           FROM mart.obs WHERE dataset_id='hagstofa.SAM01603' AND measure='overnight_stays'
                           AND dims->>'nationality'='Alls' AND grain='month' AND value IS NOT NULL AND in_north
                           AND geo_level='municipality' GROUP BY 1,2,3""").fetchall()
    mun: dict = {}
    for g, n, y, v, c in rows:
        if c == 12:
            mun.setdefault(g, {"n": n, "y": {}})["y"][y] = float(v)
    if mun:
        yy = max(max(d["y"]) for d in mun.values())
        tot = sum(d["y"].get(yy, 0) for d in mun.values())
        top = max(mun.values(), key=lambda d: d["y"].get(yy, 0))
        add("sveitarfelog", "neu", f"{top['n']} er með {_f(top['y'][yy] / tot * 100)}% gistinátta á Norðurlandi ({yy}).", ["s", "r"],
            "Mikil samþjöppun: dreifing ferðamanna út fyrir stærsta þéttbýlið kallar á samstarf sveitarfélaga um vöru, merkingar og samgöngur.",
            "SAM01603")
        ch = [(d["n"], d["y"][yy] / d["y"][2019] - 1, d["y"][yy]) for d in mun.values() if d["y"].get(2019, 0) >= 10000 and d["y"].get(yy)]
        if ch:
            up = max(ch, key=lambda x: x[1]); dn = min(ch, key=lambda x: x[1])
            add("sveitarfelog", "pos", f"Mest fjölgun gistinátta frá 2019 (sveitarfélög með yfir 10 þús. nætur): {up[0]} {_p(up[1], 0)}.",
                ["s", "f"], None, "SAM01603")
            if dn[1] < 0:
                add("sveitarfelog", "neg", f"Mest fækkun frá 2019: {dn[0]} {_p(dn[1], 0)}.", ["s"],
                    "Rétt að skoða hvort framboð gistingar, aðgengi eða vöruframboð hafi breyst.", "SAM01603")
    fs = payload.get("fs_agg", {}).get("rows", [])
    if fs:
        amt = lambda g: sum(v for gg, m, y, v in fs if gg == g and m == "grant_amount" and v)
        nshare = amt("nordurland") / amt("is") if amt("is") else None
        if nshare and ly and N and IS:
            gshare = sum(q.ysum(N, y) or 0 for y in range(2012, ly + 1)) / sum(q.ysum(IS, y) or 0 for y in range(2012, ly + 1))
            add("sveitarfelog", "pos" if nshare > gshare else "neg",
                f"Norðurland hefur fengið {_f(nshare * 100)}% úthlutana Framkvæmdasjóðs ferðamannastaða frá 2012, "
                f"en hefur {_f(gshare * 100)}% gistinátta á sama tímabili.", ["s", "r"],
                "Sveitarfélög og landeigendur geta nýtt sjóðinn markvisst; hlutfallið sýnir hvort svæðið fái sanngjarnan hlut miðað við umfang.",
                "fms.framkvaemdasjodur")

    # ---------- Flug ----------
    fl = {(r[1], r[2], r[3][:4]): r[5] for r in payload.get("flights", {}).get("rows", []) if r[0] == "isavia.annual"}
    yrs = sorted({int(k[2]) for k in fl if k[0] == "international_passengers" and k[1] == "airport.AEY"})
    if yrs:
        y = yrs[-1]; i1, i0, i19 = fl.get(("international_passengers", "airport.AEY", str(y))), fl.get(("international_passengers", "airport.AEY", str(y - 1))), fl.get(("international_passengers", "airport.AEY", "2019"))
        add("flug", _tone(i1 / i0 - 1), f"Millilandafarþegar um Akureyrarflugvöll voru {_f(i1)} árið {y} ({_p(i1 / i0 - 1)} frá {y - 1}, "
            f"{_p(i1 / i19 - 1, 0)} frá 2019).", ["f", "s", "r"],
            "Beint flug er mikilvæg leið til að auka erlenda eftirspurn norðanlands; sameiginleg markaðssetning með flugfélögum og "
            "aðstaða á flugvelli styðja við það.", "isavia.annual")
    nc = payload.get("nowcast") or {}
    fsup = nc.get("flight_supply") or {}
    sb = fsup.get("inbound_seats_by_season") or {}
    if sb.get("V25/26") and sb.get("V26/27"):
        add("flug", _tone(sb["V26/27"] / sb["V25/26"] - 1), f"Áætlað sætaframboð inn til Akureyrar veturinn 2026/27 er {_f(sb['V26/27'])} sæti, "
            f"{_p(sb['V26/27'] / sb['V25/26'] - 1)} frá síðasta vetri (sætafjöldi á vél er forsenda).", ["f", "s"],
            "Fyrirtæki geta skipulagt vöruframboð og starfsmannahald að vetri út frá flugáætlun.", "flugframbod")

    # ---------- Umferð ----------
    gates = [r for r in payload.get("road_gates", {}).get("rows", [])] if isinstance(payload.get("road_gates"), dict) else []
    ridx = payload.get("region_index", {}).get("rows", [])
    if ridx:
        done = [r for r in ridx if r[3] != "provisional"]
        yy = max(r[1] for r in done)
        v = {r[0]: r[2] for r in done if r[1] == yy}
        if "nordurland" in v:
            others = [k for k in v if k != "nordurland"]
            rank = 1 + sum(1 for k in others if v[k] > v["nordurland"])
            add("umferd", "pos" if rank <= 2 else "neu", f"Umferðarvísitala Norðurlands (2005 = 100) var {_f(v['nordurland'], 1)} árið {yy}, "
                f"{rank}. hæst af {len(v)} landshlutum.", ["s", "r"],
                "Vaxandi umferð kallar á viðhald og vetrarþjónustu vega; vegir eru forsenda dreifingar ferðamanna um svæðið.",
                "vegagerdin.lykilteljarar")
    lyk = next((i for i in nc.get("indicators", []) if "lykilteljur" in i.get("name", "")), None)
    if lyk and lyk.get("ch") is not None:
        add("umferd", _tone(lyk["ch"]), f"Umferð á lykilteljurum á Norðurlandi {lyk['period']} {dt.date.today().year}: {_p(lyk['ch'])} frá sama tíma í fyrra.",
            ["s", "r"], None, "vegagerdin.lykilteljarar")

    # ---------- Hafnir ----------
    ce = payload.get("cruise_econ") or {}
    yrs_c = [r for r in ce.get("years", []) if r.get("booking") == "completed" and r.get("spend_isk")]
    if len(yrs_c) >= 2:
        a, b = yrs_c[-1], yrs_c[-2]
        add("hafnir", _tone(a["calls"] / b["calls"] - 1), f"Skipakomur á Norðurlandi voru {_f(a['calls'])} árið {a['y']} ({_p(a['calls'] / b['calls'] - 1)} frá {b['y']}) og "
            f"farþegarými {_f(a['capacity'])} pláss ({_p(a['capacity'] / b['capacity'] - 1)}).", ["f", "s", "r"],
            "Færri komur þýða að öðru óbreyttu minni hafnartekjur og færri gesti í hafnarbæjum. Ástæður fækkunar eru ekki greindar í gögnunum.",
            "dokk.calls")
        add("hafnir", "neu", f"Áætluð útgjöld farþega í landi á Norðurlandi {a['y']}: um {_f(a['spend_isk'] / 1e6)} m.kr. "
            f"(áætlun: rými × 90% nýting × 80% í land × útgjöld úr könnunum RMF).", ["f", "s"],
            "Afþreyingarfyrirtæki og verslanir í hafnarbæjum: tölurnar gefa stærðargráðu, ekki nákvæma veltu.", "skemmtiskip")
        nxt = next((r for r in ce.get("years", []) if r.get("booking") == "scheduled" and r.get("capacity")), None)
        if nxt:
            add("hafnir", _tone(nxt["calls"] / a["calls"] - 1), f"Bókaðar komur {nxt['y']}: {_f(nxt['calls'])} ({_p(nxt['calls'] / a['calls'] - 1)}), "
                f"en skipin eru stærri – meðalrými {_f(nxt['avg_size'])} pláss á komu.", ["f", "s"], None, "dokk.calls")

    # ---------- Efnahagur ----------
    J = q.monthly("hagstofa.TEK02004", "wage_earners", "nordurland", {"industry_group": "Einkennandi greinar ferðaþjónustu"})
    JA = q.monthly("hagstofa.TEK02004", "wage_earners", "nordurland", {"industry_group": "Alls"})
    if J and JA:
        yj = max(y for (y, m) in J if q.ysum(J, y))
        a, a19 = q.yavg(J, yj), q.yavg(J, 2019)
        share = q.ysum(J, yj) / q.ysum(JA, yj)
        add("efnahagur", _tone(a / a19 - 1), f"Að meðaltali {_f(a)} launþegar störfuðu í einkennandi greinum ferðaþjónustu á Norðurlandi "
            f"árið {yj} ({_f(share * 100, 1)}% allra launþega, {_p(a / a19 - 1, 0)} frá 2019).", ["s", "r", "f"],
            "Ferðaþjónustan er stór vinnuveitandi; húsnæði fyrir starfsfólk og heilsársstörf eru sameiginlegt viðfangsefni sveitarfélaga og fyrirtækja.",
            "TEK02004")
    tsa = dict(conn.execute("""SELECT extract(year from period)::int, value FROM mart.obs WHERE dataset_id='hagstofa.SAM08008'
                               AND measure='tsa_gdp_share' AND value IS NOT NULL""").fetchall())
    if tsa:
        y = max(tsa)
        add("efnahagur", "neu", f"Á landsvísu var ferðaþjónustan {_f(tsa[y], 1)}% af vergri landsframleiðslu árið {y} (ferðaþjónustureikningar Hagstofu).",
            ["r", "s"], "Hagstofa birtir ekki ferðaþjónustureikninga eftir landshlutum; svæðisbundnir reikningar væru verðmæt viðbót.", "SAM08008")
    vat = conn.execute("""SELECT period, value FROM mart.obs WHERE dataset_id='hagstofa.SAM08050' AND measure='vat_turnover'
                          AND dims->>'industry'='Alls' AND value IS NOT NULL ORDER BY period""").fetchall()
    if vat:
        lp = vat[-1][0]
        cur = sum(float(v) for p, v in vat if p.year == lp.year and p.month <= lp.month)
        prev = sum(float(v) for p, v in vat if p.year == lp.year - 1 and p.month <= lp.month)
        if prev:
            add("efnahagur", _tone(cur / prev - 1), f"VSK-velta í einkennandi greinum ferðaþjónustu á landsvísu jan.–{MON[lp.month]} {lp.year}: "
                f"{_p(cur / prev - 1)} frá sama tíma í fyrra (á verðlagi hvers árs).", ["r", "f"], None, "SAM08050")

    # ---------- Ferðamenn ----------
    sv = payload.get("fms_survey") or {}
    mon = sv.get("los_monthly") or []
    if mon:
        by: dict = {}
        for r in mon:
            if r["v"]:
                by.setdefault(r["y"], []).append(r["v"])
        if by.get(2025) and by.get(2019) and len(by[2025]) == 12:
            a, b = sum(by[2025]) / 12, sum(by[2019]) / len(by[2019])
            add("ferdamenn", _tone(a / b - 1), f"Erlendir ferðamenn dvöldu að meðaltali {_f(a, 1)} nætur á Íslandi árið 2025 ({_f(b, 1)} árið 2019).",
                ["f", "r"], "Lengri dvöl á landinu er forsenda þess að ferðamenn komist út á land; Norðurland þarf að vera hluti af ferðaáætlun "
                "strax við bókun.", "fms.konnun")

    fk = payload.get("fms_konnun") or {}
    if fk.get("visited_north_by"):
        allv = next((r["v"] for r in fk["visited_north_by"] if r["group"] == "Allir"), None)
        alln = next((r["v"] for r in fk.get("next_north_by", []) if r["group"] == "Allir"), None)
        if allv and alln:
            add("ferdamenn", "pos", f"{_sh(allv)} erlendra ferðamanna heimsóttu Norðurland árið {fk['year']}, en {_sh(alln)} þeirra sem ætla aftur "
                "til Íslands hafa áhuga á Norðurlandi í næstu ferð.", ["f", "s", "r"],
                "Bilið milli áhuga og heimsókna er tækifæri; markaðir með mikinn áhuga en fáar heimsóknir eru forgangsmarkhópar.", "fms.ferdahegdun")
        tr = next((p for p in fk.get("profile", []) if p["key"] == "transport"), None)
        car = next((i for i in (tr or {}).get("items", []) if i["c"].startswith("Bílaleigu")), None)
        if car and car["north"] and car["all"]:
            add("ferdamenn", "neu", f"{_sh(car['north'])} Norðurlandsgesta ferðast á bílaleigubíl (allir ferðamenn: {_sh(car['all'])}).",
                ["s", "r", "f"], "Vegir, merkingar, vetrarþjónusta og áningarstaðir skipta Norðurlandsgesti meira máli en aðra.", "fms.ferdahegdun")

    g4 = payload.get("ga4") or {}
    if g4.get("ytd"):
        Y = g4["ytd"]; lm = g4["months_ytd"]; ly = int(g4["last"][:4])
        add("ferdamenn", _tone(Y["intl"] / Y["intl_prev"] - 1), f"Erlendar heimsóknir á nordurland.is jan.–{MON[lm - 1]} {ly}: {_f(Y['intl'])} "
            f"({_p(Y['intl'] / Y['intl_prev'] - 1)}); íslenskar {_p(Y['is'] / Y['is_prev'] - 1)}.", ["f"],
            "Vefáhugi er snemmbær vísbending; fækkun á flestum mörkuðum gæti einnig stafað af breyttri leitarhegðun (t.d. gervigreindarleit) "
            "frekar en minni eftirspurn.", "ga4")
        mk = [m for m in g4.get("markets", []) if m["en"] != "Iceland" and m.get("ch") is not None]
        if mk:
            up = max(mk, key=lambda m: m["ch"])
            down = sum(1 for m in mk if m["ch"] < 0)
            add("ferdamenn", "neu", f"Mest aukning í vefheimsóknum: {up['country']} ({_p(up['ch'], 0)}). {down} af {len(mk)} erlendum mörkuðum drógust saman.",
                ["f"], "Gott að bera saman við gistinætur eftir þjóðerni og staðsetningu auglýsinga áður en ályktað er.", "ga4")

    ai = payload.get("ai_search") or {}
    if ai.get("ytd"):
        Y = ai["ytd"]; lm = ai["months_ytd"]; ly = int(ai["last"][:4])
        if Y["organic_prev2"] and Y["ai_prev"]:
            add("efni", "neg", f"Heimsóknir úr Google-leit á nordurland.is jan.–{MON[lm - 1]} {ly}: {_f(Y['organic'])}, "
                f"{_p(Y['organic'] / Y['organic_prev'] - 1)} frá {ly - 1} og {_p(Y['organic'] / Y['organic_prev2'] - 1)} frá {ly - 2}.",
                ["f", "s", "r"], "Færri smellir úr leit þurfa ekki að þýða minni áhuga: gervigreindarsvör í leitarvélum geta dregið úr smellum. Það er tilgáta sem gögnin hér staðfesta ekki.",
                "ga4")
            add("efni", "pos", f"Heimsóknir frá gervigreind (ChatGPT, Gemini, Perplexity o.fl.) jan.–{MON[lm - 1]} {ly}: {_f(Y['ai'])}, "
                f"{_f(Y['ai'] / Y['ai_prev'], 1).replace(',0', '')}-falt fleiri en á sama tíma {ly - 1} ({_f(Y['ai_prev'])}).",
                ["f", "s"], "Gervigreind er orðin ný leið að áfangastaðnum; efni sem hún getur vitnað í skiptir máli.", "ga4")
        lk = {k["kind"]: k["share"] for k in ai.get("landing_kinds", [])}
        if lk:
            add("efni", "neu", f"{_f(lk.get('Fyrirtæki og afþreying', 0) * 100)}% smella úr gervigreind síðustu 12 mánuði lentu á síðum fyrirtækja og afþreyingar "
                f"og {_f(lk.get('Staðir, náttúra og gönguleiðir', 0) * 100)}% á síðum um staði og gönguleiðir.", ["f"],
                "Tilgáta til að prófa: skýrar, sértækar og uppfærðar síður eru frekar nefndar í svörum gervigreindar.", "ga4")

    # ---------- Leit og auglýsingar ----------
    mk = payload.get("markadssetning") or {}
    sn = mk.get("gsc_sepnov") or {}
    a25, a26 = sn.get("2025") or {}, sn.get("2026") or {}
    if a25.get("clicks") and a26.get("clicks"):
        add("markadssetning", _tone(a26["clicks"] / a25["clicks"] - 1),
            f"Smellir úr Google á vef Markaðsstofunnar sept.–nóv. 2026: {_f(a26['clicks'])} ({_p(a26['clicks'] / a25['clicks'] - 1)} frá sama tíma 2025), "
            f"en birtingar í leitarniðurstöðum {_p(a26['impr'] / a25['impr'] - 1)}.", ["f", "s"],
            "Til umræðu: fleiri birtingar en færri smellir benda til þess að síður birtist víðar en neðar, eða að svör Google svari spurningunni án smells.",
            "gsc")
    me = mk.get("meta") or {}
    if me.get("winter_share12") is not None and me.get("countries"):
        top = me["countries"][0]
        add("markadssetning", "neu", f"{_f(me['winter_share12'] * 100)}% erlends auglýsingafjár í Meta síðustu 12 mánuði fór í okt.–apríl og "
            f"{_f(top['share12'] * 100)}% til {top['is']}.", ["f"], None, "meta")

    # ---------- Samkeppnishæfni ----------
    comp = payload.get("comp") or {}
    aud_by_topic = {"Störf": ["s", "r"], "Hótelnýting": ["f"], "Millilandaflug": ["f", "s", "r"], "Árstíðasveifla": ["f", "s"],
                    "Gistinætur": ["s", "r"], "Erlendir gestir": ["f", "r"], "Dvalarlengd": ["f"]}
    for i in comp.get("insights", [])[:6]:
        add("samkeppni", i["tone"], i["text"], aud_by_topic.get(i["topic"], ["f", "s", "r"]), None, "comp")

    # ---------- Spá ----------
    hot = next((i for i in nc.get("indicators", []) if i["name"].startswith("Hótel")), None)
    if hot and hot.get("proj2026"):
        add("spa", _tone(hot["proj2026"] / hot["full2025"] - 1), f"Hótelgistinætur á Norðurlandi stefna í um {_f(hot['proj2026'])} árið 2026 "
            f"({_p(hot['proj2026'] / hot['full2025'] - 1)} frá 2025).", ["f", "s", "r"],
            "Fyrirtæki: lítill vöxtur kallar á áherslu á verð og nýtingu frekar en aukið framboð.", "SAM01102")

    # ---------- Yfirlit: mikilvægustu úr hverri síðu ----------
    for page in ("gisting", "arstidir", "flug", "markadssetning", "hafnir", "efnahagur", "sveitarfelog"):
        if out.get(page):
            out.setdefault("yfirlit", []).append({**out[page][0], "page": page})
    return out
