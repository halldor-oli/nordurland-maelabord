"""Staðir sem fólk leitar að – leitargreining út frá GA4 (nordurland.is / northiceland.is).

Gögn (Windsor.ai → GA4, uppfært mánaðarlega):
  data/manual/windsor/ga4_nordurland_organic_landing_month.csv  – lendingarsíður úr lífrænni leit (Google o.fl.) eftir mánuði
  data/manual/windsor/ga4_nordurland_ai_sources.csv             – lendingarsíður úr gervigreindarvísunum (ChatGPT, Gemini, Perplexity …)
Staðalisti: config/stadir_leit.yaml.

Mælikvarðinn er fjöldi heimsókna sem hefjast á síðu um staðinn eftir leit. Hann sýnir eftirspurn
SEM NÆR TIL OKKAR VEFJAR – hann ræðst líka af því hve vel síðan raðast í leit. Þetta er ekki Google Trends.
"""
from __future__ import annotations

import csv
from collections import defaultdict
from pathlib import Path

import yaml

AI_PAT = ("chatgpt", "openai", "gemini", "bard", "perplexity", "copilot", "claude", "anthropic", "deepseek", "you.com")
WINTER = (11, 12, 1, 2, 3)


def _match(path: str, places: list[dict], excl: list[str]):
    p = (path or "").lower().split("?")[0]
    if not p or p in ("/", "/is", "/en") or p.startswith("(not"):
        return None
    if any(x in p for x in excl):
        return None
    segs = [s for s in p.split("/") if s]
    toks = [s.split("-") for s in (segs[1:] or segs)]

    def hit(sl: str) -> bool:
        st = sl.split("-")
        return any(t[i:i + len(st)] == st for t in toks for i in range(len(t) - len(st) + 1))

    for pl in places:
        if any(hit(sl) for sl in pl["slug"]):
            return pl
    return None


def _ym_add(ym: int, k: int) -> int:
    y, m = divmod(ym, 100)
    m0 = y * 12 + (m - 1) + k
    return (m0 // 12) * 100 + m0 % 12 + 1


def build(root: Path) -> dict | None:
    cfg = yaml.safe_load((root / "config" / "stadir_leit.yaml").read_text(encoding="utf-8"))
    places, excl, themes = cfg["stadir"], cfg.get("utiloka", []), cfg.get("themu", [])
    org_f = root / "data" / "manual" / "windsor" / "ga4_nordurland_organic_landing_month.csv"
    ai_f = root / "data" / "manual" / "windsor" / "ga4_nordurland_ai_sources.csv"
    if not org_f.exists():
        return None
    org = defaultdict(lambda: defaultdict(float))   # nafn -> ym -> sessions
    th = defaultdict(lambda: defaultdict(float))
    months = set()
    for r in csv.DictReader(org_f.open(encoding="utf-8")):
        ym, s = int(r["year_month"]), float(r["sessions"])
        months.add(ym)
        pl = _match(r["landing_page"], places, excl)
        if pl:
            org[pl["nafn"]][ym] += s
        t = _match(r["landing_page"], themes, [])
        if t:
            th[t["nafn"]][ym] += s
    ai = defaultdict(lambda: defaultdict(float))
    ai_src = defaultdict(lambda: defaultdict(float))
    if ai_f.exists():
        for r in csv.DictReader(ai_f.open(encoding="utf-8")):
            sm = (r["source_medium"] or "").lower()
            if not any(a in sm for a in AI_PAT):
                continue
            pl = _match(r["landing_page"], places, excl)
            if pl:
                ym = int(r["year_month"])
                ai[pl["nafn"]][ym] += float(r["sessions"])
                src = next(a for a in AI_PAT if a in sm)
                ai_src[pl["nafn"]][{"openai": "chatgpt", "bard": "gemini", "anthropic": "claude"}.get(src, src)] += float(r["sessions"])
    if not months:
        return None
    last = max(months)
    win12 = [_ym_add(last, -k) for k in range(12)]
    prev12 = [_ym_add(m, -12) for m in win12]
    # síðasti heili vetur (nóv–mars) sem lýkur í síðasta lagi í síðasta mánuði gagna
    ly, lm = divmod(last, 100)
    wy = ly if lm >= 3 else ly - 1                       # ár sem veturinn endar (mars)
    winter = [(wy - 1) * 100 + m for m in (11, 12)] + [wy * 100 + m for m in (1, 2, 3)]
    winter_prev = [_ym_add(m, -12) for m in winter]
    S = lambda d, ms: sum(d.get(m, 0) for m in ms)

    rows = []
    for pl in places:
        n = pl["nafn"]
        o12, o12p, ow, owp = S(org[n], win12), S(org[n], prev12), S(org[n], winter), S(org[n], winter_prev)
        a12, aw = S(ai[n], win12), S(ai[n], winter)
        aall = sum(ai[n].values())
        if not (o12 or ow or aall):
            continue
        rows.append({"nafn": n, "en": pl.get("en"), "tegund": pl.get("tegund"), "svf": pl.get("svf"), "vetur": bool(pl.get("vetur")),
                     "org12": o12, "org12_prev": o12p, "ch12": (o12 / o12p - 1) if o12p >= 30 else None,
                     "orgw": ow, "orgw_prev": owp, "chw": (ow / owp - 1) if owp >= 30 else None,
                     "winter_share": ow / o12 if o12 else None,
                     "ai12": a12, "aiw": aw, "ai_all": aall, "ai_src": dict(ai_src[n]),
                     "monthly": [[m, org[n].get(m, 0)] for m in sorted(set(win12) | set(prev12))]})
    tot12 = sum(r["org12"] for r in rows) or 1
    totw = sum(r["orgw"] for r in rows) or 1
    totai = sum(r["ai_all"] for r in rows) or 1
    for r in rows:
        r["share12"], r["sharew"], r["share_ai"] = r["org12"] / tot12, r["orgw"] / totw, r["ai_all"] / totai
        # samsett stig: 70% lífræn leit, 30% gervigreind (hlutdeild hvors)
        r["score"] = 0.7 * r["share12"] + 0.3 * r["share_ai"]
        r["score_w"] = 0.7 * r["sharew"] + 0.3 * r["share_ai"]
    top20 = sorted(rows, key=lambda r: -r["score"])[:20]
    win30 = sorted(rows, key=lambda r: -r["score_w"])[:30]
    themes_out = [{"nafn": t["nafn"], "vetur": t.get("vetur"), "org12": S(th[t["nafn"]], win12), "orgw": S(th[t["nafn"]], winter),
                   "orgw_prev": S(th[t["nafn"]], winter_prev)} for t in themes]
    lbl = lambda ym: f"{ym // 100}-{ym % 100:02d}"
    return {"last": lbl(last), "win12": [lbl(min(win12)), lbl(max(win12))], "winter": [lbl(winter[0]), lbl(winter[-1])],
            "winter_prev": [lbl(winter_prev[0]), lbl(winter_prev[-1])],
            "top20": top20, "winter30": win30,
            "all": [{k: v for k, v in r.items() if k not in ("share12", "sharew", "share_ai", "score", "score_w")} for r in rows], "themes": themes_out, "n_places": len(rows),
            "ai_total12": sum(r["ai12"] for r in rows), "org_total12": tot12,
            "method": "Lífræn leit = heimsóknir sem hefjast á síðu um staðinn eftir leit í leitarvél (GA4, rás Organic Search). "
                      "Gervigreind = heimsóknir sem koma með vísun frá ChatGPT, Gemini, Perplexity, Copilot, Claude o.fl. (öll tiltæk gögn, fá tilvik). "
                      "Röðun = 70% hlutdeild í lífrænni leit + 30% hlutdeild í gervigreindarvísunum. Vetur = nóvember–mars."}
