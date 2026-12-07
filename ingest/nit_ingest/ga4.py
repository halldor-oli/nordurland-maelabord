"""GA4 fyrir nordurland.is (sótt um Windsor.ai): heimsóknir eftir löndum og mánuðum.

Líkleg vélmennaumferð er tekin út: land-mánuður með ≥500 heimsóknir þar sem virkir notendur eru ≥97% heimsókna
(nánast engin endurkoma), t.d. Írland og „(not set)“ 2023–2025. Fyrsti mánuður mælinga (maí 2023) er ófullkominn.
"""
from __future__ import annotations

import csv
from collections import defaultdict

from .config import DATA

SRC = DATA / "manual" / "windsor" / "ga4_nordurland_country_month.csv"
IS_NAMES = {"Iceland"}
NAME_IS = {"Iceland": "Ísland", "United Kingdom": "Bretland", "United States": "Bandaríkin", "Germany": "Þýskaland",
           "France": "Frakkland", "Netherlands": "Holland", "Canada": "Kanada", "Italy": "Ítalía", "Spain": "Spánn",
           "Switzerland": "Sviss", "Denmark": "Danmörk", "Poland": "Pólland", "Belgium": "Belgía", "Sweden": "Svíþjóð",
           "Norway": "Noregur", "Australia": "Ástralía", "Austria": "Austurríki", "Czech Republic": "Tékkland",
           "Finland": "Finnland", "India": "Indland", "Ireland": "Írland", "Israel": "Ísrael"}


def build() -> dict | None:
    if not SRC.exists():
        return None
    rows = list(csv.DictReader(SRC.open(encoding="utf-8")))
    monthly = defaultdict(lambda: {"is": 0, "intl": 0, "bot": 0})
    by_c = defaultdict(lambda: defaultdict(int))
    for r in rows:
        ym, c, s, u = r["year_month"], r["country"], int(r["sessions"]), int(r["active_users"])
        if ym < "202306":
            continue
        p = f"{ym[:4]}-{ym[4:]}"
        if s >= 500 and u / s >= 0.97:
            monthly[p]["bot"] += s
            continue
        monthly[p]["is" if c in IS_NAMES else "intl"] += s
        if c != "(not set)":
            by_c[c][p] += s
    months = sorted(monthly)
    last = months[-1]
    ly, lm = int(last[:4]), int(last[5:])
    def ytd(c, y):
        return sum(v for p, v in by_c[c].items() if int(p[:4]) == y and int(p[5:]) <= lm)
    markets = []
    for c in by_c:
        a, b = ytd(c, ly), ytd(c, ly - 1)
        if b >= 1500 or a >= 1500:
            markets.append({"country": NAME_IS.get(c, c), "en": c, "ytd": a, "ytd_prev": b, "ch": (a / b - 1) if b else None})
    markets.sort(key=lambda m: -m["ytd"])
    tot = lambda y, k: sum(monthly[p][k] for p in months if int(p[:4]) == y and int(p[5:]) <= lm)
    return {"source": "Google Analytics 4 – nordurland.is (um Windsor.ai)", "last": last, "months_ytd": lm,
            "monthly": [{"p": p, **monthly[p]} for p in months], "markets": markets[:15],
            "ytd": {"is": tot(ly, "is"), "intl": tot(ly, "intl"), "is_prev": tot(ly - 1, "is"), "intl_prev": tot(ly - 1, "intl")},
            "bot_rule": "Land-mánuður með ≥500 heimsóknir og virka notendur ≥97% heimsókna telst líkleg vélmennaumferð og er tekinn út.",
            "notes": ["Heimsóknir á vefinn eru vísbending um áhuga, ekki bókanir eða komur.",
                      "Breytingar á auglýsingum (t.d. borðaauglýsingar frá des. 2025) og leitarvélum hafa áhrif á heimsóknir óháð eftirspurn.",
                      "Mælingar hófust í maí 2023; sá mánuður er ekki með."]}
