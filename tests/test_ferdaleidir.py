"""Prófanir á skilgreiningu ferðaleiða (án nets)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ingest"))

from nit_ingest import ferdaleidir as fl  # noqa: E402


def test_expand_numeric_and_letters():
    assert fl.expand("711:0-2") == [("711", "00"), ("711", "01"), ("711", "02")]
    assert fl.expand("1:k6-k8") == [("1", "k6"), ("1", "k7"), ("1", "k8")]
    assert fl.expand("91:1") == [("91", "01")]


def test_routes_config_loads_without_duplicate_sections_within_route():
    cfg = fl.load_routes()
    ids = {r["id"] for r in cfg["routes"]}
    assert {"nordurstrandarleid", "demantshringurinn"} <= ids
    for r in cfg["routes"]:
        keys = [k for leg in r["legs"] + r.get("links", []) for k in leg["keys"]]
        assert len(keys) == len(set(keys)), r["id"]


def test_series_chain_index_skips_jumps():
    secs = [{"role": "main", "ring": False, "l": 10, "a": {"2018": [100, 150, 50], "2019": [100, 150, 50], "2023": [110, 160, 55]}},
            {"role": "main", "ring": False, "l": 10, "a": {"2018": [300, 400, 200], "2019": [300, 400, 200], "2023": [600, 800, 400]}}]
    out = fl._series(secs, [2018, 2019, 2023], "all")
    assert out["2019"]["idx_aadt"] == 100.0
    # Seinni kaflinn tvöfaldast (stökk) og er undanskilinn – vísitalan fylgir aðeins fyrri kaflanum
    assert out["2023"]["idx_aadt"] == 110.0
