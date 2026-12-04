"""Vistun: óbreytt hrágögn á disk + hleðsla í PostgreSQL (eða CSV ef enginn gagnagrunnur er stilltur)."""
from __future__ import annotations

import csv
import datetime as dt
import hashlib
import json
import os
from pathlib import Path

from .config import DATA, ROOT, GeoRegistry
from .model import IngestResult


def save_raw(res: IngestResult) -> tuple[str, str]:
    """Vistar hrá svör; skilar (slóð, sha256 yfir öll svör)."""
    h = hashlib.sha256()
    for _, b in res.raw_files:
        h.update(b)
    sha = h.hexdigest()
    ts = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    folder = DATA / "raw" / res.dataset_id / f"{ts}_{sha[:12]}"
    folder.mkdir(parents=True, exist_ok=True)
    for i, (ext, b) in enumerate(res.raw_files):
        (folder / f"part{i:03d}{ext}").write_bytes(b)
    (folder / "manifest.json").write_text(json.dumps({
        "dataset_id": res.dataset_id, "retrieved_at": ts, "sha256": sha,
        "publisher_updated_at": res.publisher_updated_at, "files": len(res.raw_files),
        "observations": len(res.observations), "warnings": res.warnings}, ensure_ascii=False, indent=2))
    return str(folder.relative_to(DATA)), sha


def export_csv(res: IngestResult, geo: GeoRegistry) -> Path:
    out = DATA / "core" / f"{res.dataset_id}.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["dataset_id", "measure", "unit", "dims", "geo_id", "geo_name", "geo_level",
                    "in_north", "period", "grain", "value", "status"])
        for o in res.observations:
            g = geo.items.get(o.geo_id)
            w.writerow([o.series.dataset_id, o.series.measure, o.series.unit, o.series.dims, o.geo_id,
                        g.name_is if g else "", g.level if g else "", int(bool(g and g.in_north)),
                        o.period.isoformat(), o.grain, "" if o.value is None else o.value, o.status])
    return out


class PgStore:
    def __init__(self, dsn: str):
        import psycopg
        self.conn = psycopg.connect(dsn, autocommit=False)

    def migrate(self) -> None:
        for f in sorted((ROOT / "db" / "migrations").glob("*.sql")):
            with self.conn.cursor() as cur:
                cur.execute(f.read_text(encoding="utf-8"))
        self.conn.commit()

    def sync_registry(self, sources: dict, geo: GeoRegistry) -> None:
        with self.conn.cursor() as cur:
            for sid, s in sources["sources"].items():
                cur.execute("""INSERT INTO core.source(id,name,owner,homepage,license) VALUES (%s,%s,%s,%s,%s)
                               ON CONFLICT (id) DO UPDATE SET name=EXCLUDED.name, owner=EXCLUDED.owner,
                               homepage=EXCLUDED.homepage, license=EXCLUDED.license""",
                            (sid, s["name"], s["owner"], s.get("homepage"), s.get("license")))
            for d in sources["datasets"]:
                cur.execute("""INSERT INTO core.dataset(id,source_id,native_id,title,url,access_method,geo_level,
                               time_grain,update_freq,automated,definition,limitations)
                               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                               ON CONFLICT (id) DO UPDATE SET title=EXCLUDED.title, url=EXCLUDED.url,
                               access_method=EXCLUDED.access_method, geo_level=EXCLUDED.geo_level,
                               time_grain=EXCLUDED.time_grain, update_freq=EXCLUDED.update_freq,
                               automated=EXCLUDED.automated, definition=EXCLUDED.definition,
                               limitations=EXCLUDED.limitations""",
                            (d["id"], d["source"], d["id"].split(".", 1)[-1], d["title"], d["url"], d["access"],
                             d.get("geo_level"), d.get("time_grain"), d.get("update_freq"), d.get("automated", False),
                             d.get("definition"), d.get("limitations")))
            self._upsert_geos(cur, geo.items.values())
        self.conn.commit()

    def _upsert_geos(self, cur, geos) -> None:
        pending = list(geos)
        done = set()
        cur.execute("SELECT id FROM core.geo")
        done.update(r[0] for r in cur.fetchall())
        # foreldrar fyrst
        for _ in range(6):
            rest = []
            for g in pending:
                if g.parent and g.parent not in done and g.parent != g.id:
                    rest.append(g)
                    continue
                cur.execute("""INSERT INTO core.geo(id,level,name_is,name_en,parent_id,in_north,valid_from,valid_to,lat,lon,notes)
                               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                               ON CONFLICT (id) DO UPDATE SET level=EXCLUDED.level, name_is=EXCLUDED.name_is,
                               name_en=EXCLUDED.name_en, parent_id=EXCLUDED.parent_id, in_north=EXCLUDED.in_north,
                               valid_from=EXCLUDED.valid_from, valid_to=EXCLUDED.valid_to, notes=EXCLUDED.notes""",
                            (g.id, g.level, g.name_is, g.name_en, g.parent, g.in_north, g.valid_from, g.valid_to,
                             g.lat, g.lon, g.notes))
                for src, names in (g.aliases or {}).items():
                    for n in names:
                        cur.execute("""INSERT INTO core.geo_alias(geo_id,source_id,alias) VALUES (%s,%s,%s)
                                       ON CONFLICT DO NOTHING""", (g.id, src, n))
                done.add(g.id)
            pending = rest
            if not pending:
                break

    def load(self, res: IngestResult, raw_path: str, sha: str, force: bool = False) -> tuple[str, int]:
        cur = self.conn.cursor()
        cur.execute("INSERT INTO core.ingest_run(dataset_id, raw_path, raw_sha256, publisher_updated_at) "
                    "VALUES (%s,%s,%s,%s) RETURNING id", (res.dataset_id, raw_path, sha, res.publisher_updated_at))
        run_id = cur.fetchone()[0]
        if force:
            # Þáttari breyttist en hrágögn ekki: ný útgáfa með sérmerktu fingrafari
            sha = f"{sha}:reparse:{run_id}"
        cur.execute("SELECT id FROM core.vintage WHERE dataset_id=%s AND raw_sha256=%s", (res.dataset_id, sha))
        if cur.fetchone():
            cur.execute("UPDATE core.ingest_run SET status='unchanged', finished_at=now(), rows_loaded=0 WHERE id=%s",
                        (run_id,))
            self.conn.commit()
            return "unchanged", 0
        self._upsert_geos(cur, res.new_geos)
        cur.execute("INSERT INTO core.vintage(dataset_id, ingest_run_id, retrieved_at, publisher_updated_at, raw_sha256) "
                    "VALUES (%s,%s,now(),%s,%s) RETURNING id", (res.dataset_id, run_id, res.publisher_updated_at, sha))
        vintage_id = cur.fetchone()[0]
        series_ids: dict = {}
        for key in {o.series for o in res.observations}:
            cur.execute("""INSERT INTO core.series(dataset_id, measure, unit, dims) VALUES (%s,%s,%s,%s::jsonb)
                           ON CONFLICT (dataset_id, measure, dims_key) DO UPDATE SET unit=EXCLUDED.unit RETURNING id""",
                        (key.dataset_id, key.measure, key.unit, key.dims))
            series_ids[key] = cur.fetchone()[0]
        with cur.copy("COPY core.observation (series_id, geo_id, period, grain, value, status, vintage_id) FROM STDIN") as cp:
            for o in res.observations:
                cp.write_row((series_ids[o.series], o.geo_id, o.period, o.grain, o.value, o.status, vintage_id))
        n = len(res.observations)
        cur.execute("UPDATE core.ingest_run SET status='ok', finished_at=now(), rows_loaded=%s, message=%s WHERE id=%s",
                    (n, "; ".join(res.warnings) or None, run_id))
        self.conn.commit()
        return "ok", n

    def fail(self, dataset_id: str, message: str) -> None:
        self.conn.rollback()
        with self.conn.cursor() as cur:
            cur.execute("INSERT INTO core.ingest_run(dataset_id,status,finished_at,message) VALUES (%s,'failed',now(),%s)",
                        (dataset_id, message[:2000]))
        self.conn.commit()


def get_store() -> PgStore | None:
    dsn = os.environ.get("DATABASE_URL")
    return PgStore(dsn) if dsn else None
