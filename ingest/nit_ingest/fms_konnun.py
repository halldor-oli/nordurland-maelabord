"""Ferðahegðunarkönnun Ferðamálastofu – töflusett (landamærakönnun meðal erlendra brottfararfarþega).

Les Excel-töflusett Ferðamálastofu (data/manual/ferdamalastofa/konnun/toflusett-<ár>.xlsx) og dregur út
það sem varðar Norðurland:
  * hlutfall ferðamanna sem heimsótti Norðurland, eftir þjóðerni og markaðssvæðum
  * gistinætur á Norðurlandi meðal þeirra sem heimsóttu landshlutann
  * snið þeirra sem heimsóttu Norðurland borið saman við alla ferðamenn (lína „Heimsótt landsvæði: Norðurland“)
  * áhugi á að heimsækja Norðurland í næstu ferð
Öll gildi eru vegin hlutföll eða meðaltöl eins og Ferðamálastofa birtir þau; ekkert er áætlað.
"""
from __future__ import annotations

import re
from pathlib import Path


def _txt(v) -> str:
    return "" if v is None else str(v).strip()


def _num(v):
    if v is None or v == "":
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip().replace(" ", "").replace(" ", "")
    if re.fullmatch(r"-?\d+(,\d+)?", s):
        return float(s.replace(",", "."))
    try:
        return float(s)
    except ValueError:
        return None


def _clean_label(s: str) -> str:
    s = re.sub(r"\s+", " ", s.replace("-\n", "").replace("\n", " ")).strip()
    s = re.sub(r"(\w)- (?!og\b|eða\b)(\w)", r"\1\2", s)  # „Norður- land“ -> „Norðurland“ (en ekki „kvikmynda- og“)
    # orðskiptingar á borð við „Höfuð-borgar-svæðið“ – en ekki innan sviga („(apríl-maí)“)
    parts = re.split(r"(\([^)]*\))", s)
    s = "".join(p_ if p_.startswith("(") else re.sub(r"(?<=[a-záéíóúýþæöð])-(?=[a-záéíóúýþæöð])", "", p_) for p_ in parts)
    return s


def parse(path: Path) -> list[dict]:
    """Skilar lista af töflum: {sheet, title, sub, cols, rows:[{group,label,vals:{col:val}}]}."""
    import openpyxl

    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    tables = []
    for ws in wb.worksheets:
        rows = [list(r) for r in ws.iter_rows(values_only=True)]
        i = 0
        while i < len(rows):
            r = rows[i]
            # gagnalína hefst á „Allir“ í dálki A
            if _txt(r[0] if r else None) != "Allir":
                i += 1
                continue
            # hliðstæðar töflur: fleiri „Allir“ í sömu línu
            starts = [j for j in range(len(r) - 1) if _txt(r[j]) == "Allir" and _txt(r[j + 1]) == "Allir"] or [0]
            # haus: línur fyrir ofan þar til titill finnst
            head_rows, k = [], i - 1
            while k >= 0 and len(head_rows) < 4:
                hr = rows[k]
                if any(isinstance(c, (int, float)) for c in hr) or _txt(hr[0] if hr else None).startswith(("*", "¹", "Heimild")):
                    break  # gagnalína eða neðanmálsgrein fyrri töflu
                if any(_txt(c) for c in hr):
                    head_rows.insert(0, hr)
                k -= 1
            # gagnalínur
            data, g = [], {}
            j = i
            while j < len(rows) and any(_txt(c) for c in rows[j]) and not _txt(rows[j][0]).startswith(("*", "¹", "Heimild")):
                data.append(rows[j])
                j += 1
            for si, s0 in enumerate(starts):
                s1 = starts[si + 1] if si + 1 < len(starts) else max(len(x) for x in [*head_rows, *data])
                # titill = fyrsta texti í dálki s0 í hauslínum þar sem dálkur s0+1 er tómur og ekki dálkaheiti
                title, sub, cols = "", "", {}
                texts = [_txt(hr[s0] if s0 < len(hr) else None) for hr in head_rows]
                texts = [t_ for t_ in texts if t_]
                notes = [t_ for t_ in texts if t_.startswith("Þeir spurðir")]
                heads = [t_ for t_ in texts if t_ not in notes]
                title = heads[-1] if heads else ""
                sub = notes[0] if notes else (heads[-2] if len(heads) > 1 else "")
                for hr in head_rows:
                    for c in range(s0 + 2, s1):
                        v = _txt(hr[c] if c < len(hr) else None)
                        if v:
                            cols[c] = _clean_label(v)  # neðri hauslína vinnur
                grp = ""
                out = []
                for dr in data:
                    a, b = _txt(dr[s0] if s0 < len(dr) else None), _txt(dr[s0 + 1] if s0 + 1 < len(dr) else None)
                    if a:
                        grp = a
                    if not b:
                        continue
                    vals = {cols[c]: _num(dr[c] if c < len(dr) else None) for c in cols}
                    out.append({"group": grp, "label": b, "vals": vals})
                if out:
                    tables.append({"sheet": ws.title, "title": _clean_label(title), "sub": _clean_label(sub),
                                   "cols": list(cols.values()), "rows": out})
            i = j
    return tables


def _find(tables, sheet, pat):
    for t in tables:
        if t["sheet"] == sheet and re.search(pat, t["title"] + " " + t["sub"], re.I):
            return t
    return None


def _row(t, group, label):
    for r in t["rows"]:
        if (group is None or r["group"] == group) and r["label"] == label:
            return r["vals"]
    return None


def build(path: Path, year: int) -> dict:
    T = parse(path)
    out: dict = {"year": year, "source": "Ferðamálastofa – Ferðahegðunarkönnun (töflusett), erlendir brottfararfarþegar um Keflavíkurflugvöll",
                 "url": "https://www.ferdamalastofa.is/is/tolur-og-utgafur/kannanir-og-rannsoknir"}
    NORTH = ("Heimsótt landsvæði", "Norðurland")

    # 1) Hlutfall sem heimsótti hvern landshluta
    t = _find(T, "Heimsóknir", r"Hvaða landshluta heimsóttu")
    if t:
        ncol = next(c for c in t["cols"] if c.startswith("Norður"))
        out["visited_regions"] = {c: t["rows"][0]["vals"].get(c) for c in t["cols"] if "fjöldi" not in c.lower()}
        out["visited_north_by"] = [{"group": r["group"], "label": r["label"], "v": r["vals"].get(ncol),
                                    "n": next((v for k, v in r["vals"].items() if "fjöldi" in k.lower()), None)}
                                   for r in t["rows"] if r["group"] in ("Allir", "Þjóðerni", "Markaðssvæði", "Aldur", "Flugfélag")]
        nr = _row(t, *NORTH)
        out["north_visitors_also"] = {c: nr.get(c) for c in t["cols"] if nr and "fjöldi" not in c.lower() and not c.startswith("Norður")}
    # 2) Gistinætur á Norðurlandi (þeir sem heimsóttu)
    tn = [x for x in T if x["sheet"] == "Heimsóknir" and "Norðurland" in x["title"] and "heimsóttu" in x["title"]]
    if tn:
        t = tn[0]
        mcol = next((c for c in t["cols"] if c.startswith("Meðaltal")), None)
        out["nights_north"] = [{"group": r["group"], "label": r["label"], "mean": r["vals"].get(mcol),
                                "dist": {c: r["vals"][c] for c in t["cols"] if c not in (mcol,) and "fjöldi" not in c.lower() and "Staðal" not in c}}
                               for r in t["rows"] if r["group"] in ("Allir", "Þjóðerni", "Markaðssvæði")]
    # 3) Snið: Norðurlandsgestir vs allir
    prof = []

    def add(sheet, pat, key, label, cols=None, kind="share", pick=None):
        t = _find(T, sheet, pat)
        if not t:
            return
        a, nn = _row(t, "Allir", "Allir"), _row(t, *NORTH)
        if not a or not nn:
            return
        cs = cols or [c for c in t["cols"] if "fjöldi" not in c.lower() and "Staðal" not in c and c != "Meðaltal"]
        prof.append({"key": key, "label": label, "kind": kind, "title": t["title"],
                     "items": [{"c": c, "all": a.get(c), "north": nn.get(c)} for c in cs if c in a]})

    add("Bakgrunnur", r"^Aldur ferðamanna", "age", "Aldur")
    add("Bakgrunnur", r"^Heimilistekjur", "income", "Heimilistekjur")
    add("Endurkoma", r"komið áður", "repeat", "Höfðu komið áður til Íslands")
    add("Ferðafélagar", r"^Fjöldi ferðafélaga í", "party", "Ferðafélagar")
    add("Ferðamáti", r"Aðalferðamátinn", "transport", "Aðalferðamáti")
    add("Afþreying", r"afþreying", "activities", "Afþreying sem var nýtt")
    add("Ferðaákvörðun", r"bókuð", "booking", "Bókunartími")
    add("Ferðaákvörðun", r"hugmyndin", "idea", "Hvenær vaknaði hugmyndin")
    add("Gistinætur", r"^Gistinætur á Íslandi", "nights_is", "Gistinætur á Íslandi")
    add("Heildarmat á ferð", r"væntingum", "expect", "Stóð ferðin undir væntingum")
    add("Heildarmat á ferð", r"peninganna", "value", "Var ferðin peninganna virði")
    add("Áhugi á endurkomu", r"líklegt er að heimsækja", "return", "Líkur á að koma aftur")
    add("Áhugi á endurkomu", r"svæði er áhugi", "next_region", "Svæði sem áhugi er á í næstu ferð")
    add("Áhugi á endurkomu", r"árstíma", "next_season", "Árstími næstu ferðar")
    out["profile"] = prof
    # meðaltöl: NPS, ánægja (9 þættir), áhrifaþættir (miklu leyti)
    means = []
    for t in T:
        a, nn = _row(t, "Allir", "Allir"), _row(t, *NORTH)
        if not a or not nn:
            continue
        if t["sheet"] == "NPS skor":
            nps = next((c for c in t["cols"] if c.startswith("NPS")), None)
            means.append({"key": "nps", "label": "NPS (meðmælaskor)", "all": a.get(nps), "north": nn.get(nps), "unit": "NPS"})
            means.append({"key": "nps_mean", "label": "Líkur á meðmælum (0–10)", "all": a.get("Meðaltal"), "north": nn.get("Meðaltal"), "unit": "0–10"})
        elif t["sheet"] == "Upplifun-9 þættir":
            means.append({"key": "sat", "label": re.sub(r"\s*\(\d{4}\)\s*$", "", t["title"]).rstrip("?"), "all": a.get("Meðaltal"),
                          "north": nn.get("Meðaltal"), "unit": "0–10", "group": "Ánægja"})
        elif t["sheet"] == "Áhrifaþættir" and "Miklu leyti" in t["cols"]:
            means.append({"key": "infl", "label": re.sub(r"\s*\(\d{4}\)\s*$", "", t["title"]), "all": a.get("Miklu leyti"),
                          "north": nn.get("Miklu leyti"), "unit": "hlutfall", "group": "Áhrif á ákvörðun (miklu leyti)"})
    out["means"] = means
    # 4) Áhugi á Norðurlandi í næstu ferð eftir markaði
    t = _find(T, "Áhugi á endurkomu", r"svæði er áhugi")
    if t:
        ncol = next(c for c in t["cols"] if c.startswith("Norður"))
        out["next_north_by"] = [{"group": r["group"], "label": r["label"], "v": r["vals"].get(ncol)}
                                for r in t["rows"] if r["group"] in ("Allir", "Þjóðerni", "Markaðssvæði")]
    out["n_tables"] = len(T)
    return out
