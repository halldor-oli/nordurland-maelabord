"""Gæðaprófanir sem keyra eftir hverja innsöfnun. Villa stöðvar ekki hleðslu en er skráð og tilkynnt."""
from __future__ import annotations

from collections import defaultdict

from .config import GeoRegistry
from .model import IngestResult


NON_ADDITIVE = {"employers", "room_occupancy", "bed_occupancy"}
LUMPY = {"grant_amount", "grant_count"}  # styrkir sveiflast eðlilega milli ára


def check(res: IngestResult, geo: GeoRegistry, tol: float = 0.005) -> list[str]:
    issues: list[str] = []
    if not res.observations:
        return [f"{res.dataset_id}: engin gildi – snið gæti hafa breyst"]

    # 1) Summa sveitarfélaga = landshluti (þar sem bæði eru í sama gagnasafni)
    sums: dict = defaultdict(float)
    counts: dict = defaultdict(int)
    regions: dict = {}
    for o in res.observations:
        g = geo.items.get(o.geo_id)
        if g is None or o.value is None or o.series.measure in NON_ADDITIVE:
            continue
        k = (o.series, o.period, o.grain)
        if g.level == "municipality" and g.parent in ("nv", "ne"):
            sums[k + (g.parent,)] += o.value
            counts[k + (g.parent,)] += 1
        elif g.level == "region" and o.geo_id in ("nv", "ne"):
            regions[k + (o.geo_id,)] = o.value
    expected = {"nv": 4, "ne": 11}
    for k, total in regions.items():
        if k in sums and counts[k] == expected[k[-1]] and total:
            if abs(sums[k] - total) > max(tol * abs(total), 3):  # námundun í birtum tölum
                issues.append(f"{res.dataset_id}: summa sveitarfélaga {sums[k]:.0f} ≠ {k[-1]} {total:.0f} ({k[1]})")

    # 2) Neikvæð gildi þar sem þau eiga ekki heima
    neg = [o for o in res.observations if o.value is not None and o.value < 0 and o.series.unit in ("count", "vehicles_per_day")]
    if neg:
        issues.append(f"{res.dataset_id}: {len(neg)} neikvæð gildi")

    # 3) Óeðlileg stökk milli ára (>300%) á stærri röðum – til skoðunar, ekki villa
    by = defaultdict(dict)
    for o in res.observations:
        if o.series.measure in LUMPY:
            continue
        if o.grain == "year" and o.value and ('"Alls"' in o.series.dims or o.series.dims == "{}"):
            by[(o.series, o.geo_id)][o.period.year] = o.value
    for (s, g), ys in by.items():
        for y, v in ys.items():
            p = ys.get(y - 1)
            if p and p > 10_000 and (v / p > 4 or v / p < 0.25) and y not in (2020, 2021, 2022):
                issues.append(f"{res.dataset_id}: stökk {g} {s.measure} {y - 1}->{y}: {p:.0f}->{v:.0f}")
    return issues[:50]
