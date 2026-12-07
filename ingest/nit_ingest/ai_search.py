"""Gervigreindarleit og nordurland.is: hversu mikil umferð kemur frá gervigreindarspjalli og hvert fer hún.

Gögn: GA4 um Windsor.ai (data/manual/windsor/). Tvær mælingar:
- Rásin „AI Assistant“ (GA4 byrjaði að flokka hana sérstaklega sumarið 2026 – áður lenti sama umferð í Referral/(not set)).
- Heimildir (session source) sem innihalda chatgpt, perplexity, gemini, copilot, claude eða openai – samfelld mæling frá 2024.
Líkleg vélmennaumferð (dagur-rás með ≥1000 heimsóknir og virka notendur ≥97% heimsókna) er tekin út.
"""
from __future__ import annotations

import csv
import re
from collections import Counter, defaultdict

from .config import DATA

D = DATA / "manual" / "windsor"
AI_NAMES = [("chatgpt", "ChatGPT"), ("openai", "ChatGPT"), ("gemini", "Gemini"), ("perplexity", "Perplexity"),
            ("copilot", "Copilot"), ("claude", "Claude")]


def _src(s: str) -> str:
    s = s.lower()
    for k, n in AI_NAMES:
        if k in s:
            return n
    return "Annað"


def _kind(path: str) -> str:
    p = path.lower()
    if p in ("/", "/en", "/is", "(not set)"):
        return "Forsíða / óþekkt"
    if re.search(r"/(place|stadur)/|/nature/|/scenic-nature/|/waterfalls/|/hiking|/gonguleidir", p):
        return "Staðir, náttúra og gönguleiðir"
    if "/towns/" in p or "/baeir-thorp/" in p:
        return "Bæir og þorp"
    if re.search(r"/travel-info/(how-to-get-around|practical-information)|toll-roads|weather|faq|road-conditions|direct-flights|gas-station", p):
        return "Hagnýtar upplýsingar"
    if "/events" in p or "/vidburdir" in p:
        return "Viðburðir"
    if re.search(r"/service/|/thjonusta/|/experiences/activities|/tours/", p):
        return "Fyrirtæki og afþreying"
    if re.search(r"accommodation|camping|food|taste-north-iceland", p):
        return "Gisting og matur"
    if re.search(r"/news/|/blogg/|itinerary|guide|winter-magic|northern-lights", p):
        return "Greinar og ferðahugmyndir"
    return "Annað"


def build() -> dict | None:
    fch, fai = D / "ga4_nordurland_channel_day.csv", D / "ga4_nordurland_ai_sources.csv"
    if not fch.exists():
        return None
    mon = defaultdict(Counter)
    for r in csv.DictReader(fch.open(encoding="utf-8")):
        s, u = int(r["sessions"]), int(r["active_users"])
        if s >= 1000 and u / s >= 0.97:
            continue
        mon[r["date"][:7]][r["channel"]] += s
    months = sorted(mon)
    last = months[-1]; ly, lm = int(last[:4]), int(last[5:])
    def ytd(y, ch=None):
        return sum((mon[p][ch] if ch else sum(mon[p].values())) for p in months if int(p[:4]) == y and int(p[5:]) <= lm)
    ai_src = defaultdict(Counter); pages = Counter(); kinds = Counter()
    if fai.exists():
        for r in csv.DictReader(fai.open(encoding="utf-8")):
            p = f"{r['year_month'][:4]}-{r['year_month'][4:]}"
            n = _src(r["source_medium"]); s = int(r["sessions"])
            ai_src[p][n] += s
            if p > f"{ly - 1}-{lm:02d}":  # síðustu 12 mánuðir
                pages[r["landing_page"]] += s
                kinds[_kind(r["landing_page"])] += s
    def ai_ytd(y):
        return sum(sum(ai_src[p].values()) for p in ai_src if int(p[:4]) == y and int(p[5:]) <= lm)
    top = [{"page": pg, "sessions": n, "kind": _kind(pg)} for pg, n in pages.most_common(40) if pg not in ("(not set)",)][:25]
    tot12 = sum(kinds.values())
    return {
        "last": last, "months_ytd": lm,
        "monthly": [{"p": p, "organic": mon[p]["Organic Search"], "ai_channel": mon[p]["AI Assistant"],
                     "ai_ref": sum(ai_src[p].values()), "total": sum(mon[p].values())} for p in months],
        "ai_by_source": [{"p": p, **dict(ai_src[p])} for p in sorted(ai_src)],
        "ytd": {"organic": ytd(ly, "Organic Search"), "organic_prev": ytd(ly - 1, "Organic Search"), "organic_prev2": ytd(ly - 2, "Organic Search"),
                "total": ytd(ly), "total_prev": ytd(ly - 1),
                "ai": ai_ytd(ly), "ai_prev": ai_ytd(ly - 1), "ai_prev2": ai_ytd(ly - 2)},
        "landing_kinds": [{"kind": k, "sessions": v, "share": v / tot12} for k, v in kinds.most_common()] if tot12 else [],
        "top_pages": top,
        "notes": ["Heimsóknir frá gervigreind eru aðeins þeir sem smella á tengil; flestir sem fá svar um Norðurland í gervigreind smella ekki.",
                  "GA4 flokkar umferð sem „AI Assistant“ frá sumri 2026; heimildamælingin (chatgpt.com o.fl.) nær lengra aftur og er samfelldari.",
                  "Hluti umferðar frá gervigreindarforritum í síma berst án heimildar og telst „Direct“ – raunveruleg tala er því líklega hærri."],
    }
