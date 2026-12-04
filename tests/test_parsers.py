"""Einfaldar prófanir: python -m pytest tests/  (keyrðar án nets)."""
import datetime as dt
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ingest"))

from nit_ingest.config import load_geo, load_north_stations, load_sources  # noqa: E402
from nit_ingest.model import month_index, parse_yearmonth  # noqa: E402


def test_months():
    assert month_index("Janúar") == 1 and month_index("Desember") == 12
    assert month_index("Allir") is None and month_index("Alls") is None
    assert parse_yearmonth("2015M07") == dt.date(2015, 7, 1)


def test_geo_has_15_north_municipalities():
    geo = load_geo()
    muns = [g for g in geo.items.values() if g.level == "municipality" and g.in_north]
    assert len(muns) == 15
    assert sum(g.parent == "nv" for g in muns) == 4 and sum(g.parent == "ne" for g in muns) == 11


def test_aliases():
    geo = load_geo()
    assert geo.resolve("Akureyri", "hagstofa") == "mun.akureyri"
    assert geo.resolve("Akureyri", "isavia") == "airport.AEY"
    assert geo.resolve("Höfuðborgarsvæði") == "hofudborg"


def test_sources_parse_and_ids_unique():
    ids = [d["id"] for d in load_sources()["datasets"]]
    assert len(ids) == len(set(ids))


def test_north_stations():
    st = load_north_stations()
    assert st[5047]["region"] == "ne" and st[38]["region"] == "nv"


def test_isavia_pdf_if_present():
    pdf = Path(__file__).resolve().parents[1] / "data/inbox/isavia/2026-07.pdf"
    if not pdf.exists():
        return
    from nit_ingest.connectors.isavia_pdf import parse_pdf
    month, rows = parse_pdf(pdf)
    assert month == dt.date(2026, 7, 1)
    aey = {(r[0], r[3]): r[4] for r in rows if r[2] == "airport.AEY"}
    assert aey[("passengers", dt.date(2026, 7, 1))] == 17215
    assert aey[("passengers", dt.date(2025, 7, 1))] == 17352
