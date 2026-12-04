"""Hleður stillingum (sources.yaml, geo.yaml, north_stations.yaml) og leysir heiti í landfræðieiningar."""
from __future__ import annotations

import os
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

import yaml

ROOT = Path(os.environ.get("NIT_ROOT", Path(__file__).resolve().parents[2]))
CONFIG = ROOT / "config"
DATA = Path(os.environ.get("NIT_DATA", ROOT / "data"))


def _norm(s: str) -> str:
    return unicodedata.normalize("NFC", str(s)).strip().casefold()


@dataclass
class Geo:
    id: str
    level: str
    name_is: str
    name_en: str | None = None
    parent: str | None = None
    in_north: bool = False
    valid_from: str | None = None
    valid_to: str | None = None
    lat: float | None = None
    lon: float | None = None
    notes: str | None = None
    aliases: dict = field(default_factory=dict)


class GeoRegistry:
    def __init__(self, items: list[Geo]):
        self.items = {g.id: g for g in items}
        self._alias: dict[tuple[str, str], str] = {}
        for g in items:
            self._alias[("*", _norm(g.name_is))] = g.id
            for src, names in (g.aliases or {}).items():
                for n in names:
                    self._alias[(src, _norm(n))] = g.id

    def resolve(self, label: str, source: str = "*") -> str | None:
        key = _norm(label)
        return self._alias.get((source, key)) or self._alias.get(("*", key))

    def add(self, g: Geo) -> None:
        if g.id not in self.items:
            self.items[g.id] = g


def load_geo() -> GeoRegistry:
    raw = yaml.safe_load((CONFIG / "geo.yaml").read_text(encoding="utf-8"))
    items = []
    for r in raw:
        r = dict(r)
        for k in ("valid_from", "valid_to"):
            if r.get(k) is not None:
                r[k] = str(r[k])
        items.append(Geo(**r))
    return GeoRegistry(items)


def load_sources() -> dict:
    return yaml.safe_load((CONFIG / "sources.yaml").read_text(encoding="utf-8"))


def load_north_stations() -> dict[int, dict]:
    raw = yaml.safe_load((CONFIG / "north_stations.yaml").read_text(encoding="utf-8"))
    out = {}
    for region, stations in raw.items():
        for sid, meta in stations.items():
            out[int(sid)] = {**meta, "region": region}
    return out
