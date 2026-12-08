"""Skipanalína: python -m nit_ingest.cli [migrate|ingest|list] ...

Dæmi:
  python -m nit_ingest.cli list
  python -m nit_ingest.cli ingest --all
  python -m nit_ingest.cli ingest hagstofa.SAM01603 vegagerdin.umferdvika
Ef DATABASE_URL er stillt er hlaðið í PostgreSQL; annars eru CSV-skrár skrifaðar í data/core/.
"""
from __future__ import annotations

import argparse
import sys
import traceback

from . import quality
from .config import load_geo, load_sources
from .connectors import (csv_manual, dokk, eurostat, fms_teljarar, framkvaemdasjodur, landsaaetlun, isavia_pdf, pxweb_conn, teljarar_rmf_pdf, vegagerdin_adu,
                         vegagerdin_hringvegur, vegagerdin_wfs)
from .store import export_csv, get_store, save_raw

CONNECTORS = {"pxweb": pxweb_conn.run, "vegagerdin_wfs": vegagerdin_wfs.run, "isavia_pdf": isavia_pdf.run,
              "csv_manual": csv_manual.run, "dokk": dokk.run,
              "vegagerdin_adu": vegagerdin_adu.run, "vegagerdin_hringvegur": vegagerdin_hringvegur.run,
              "teljarar_rmf_pdf": teljarar_rmf_pdf.run, "fms_teljarar": fms_teljarar.run,
              "eurostat": eurostat.run, "framkvaemdasjodur": framkvaemdasjodur.run, "landsaaetlun": landsaaetlun.run}


def runnable(ds: dict) -> str | None:
    if "ingest" not in ds:
        return None
    return ds["ingest"].get("connector") or ("pxweb" if ds["access"] == "pxweb" else None)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="nit")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("migrate")
    sub.add_parser("list")
    sub.add_parser("forecast", help="reikna spá um gistinætur á Norðurlandi")
    ing = sub.add_parser("ingest")
    ing.add_argument("datasets", nargs="*")
    ing.add_argument("--all", action="store_true")
    ing.add_argument("--force", action="store_true", help="ný útgáfa þó hrágögn séu óbreytt (eftir breytingu á þáttara)")
    args = ap.parse_args(argv)

    sources = load_sources()
    geo = load_geo()
    store = get_store()

    if args.cmd == "migrate":
        if not store:
            print("DATABASE_URL vantar", file=sys.stderr)
            return 2
        store.migrate()
        store.sync_registry(sources, geo)
        print("Skema uppfært og skrá samstillt.")
        return 0

    if args.cmd == "forecast":
        from . import forecast
        res = forecast.run(store.conn)
        print(f"Spá: þjálfað til {res['trained_to']}, {res['horizon']} mánuðir, afturvirk MAPE {res['mape']:.1%}, skekkja {res['bias']:+.1%}")
        return 0

    if args.cmd == "list":
        for d in sources["datasets"]:
            print(f"{d['id']:32s} {d['access']:10s} {'sjálfvirkt' if runnable(d) else '—':10s} {d['title']}")
        return 0

    todo = [d for d in sources["datasets"] if runnable(d) and (args.all or d["id"] in args.datasets)]
    if not todo:
        print("Ekkert gagnasafn valið (notaðu --all eða nefndu id).", file=sys.stderr)
        return 2
    if store:
        store.sync_registry(sources, geo)
    failures = 0
    for ds in todo:
        try:
            res = CONNECTORS[runnable(ds)](ds, geo, ds["source"])
            for g in res.new_geos:
                geo.add(g)
            raw_path, sha = save_raw(res)
            issues = quality.check(res, geo)
            if store:
                status, n = store.load(res, raw_path, sha, force=args.force)
            else:
                status, n = "csv", len(res.observations)
                export_csv(res, geo)
            print(f"[{status:9s}] {ds['id']:28s} {n:>8d} gildi  sha={sha[:10]}")
            for w in res.warnings + issues:
                print(f"            ! {w}")
        except Exception as e:  # noqa: BLE001 – ein bilun á ekki að stöðva aðrar veitur
            failures += 1
            print(f"[failed   ] {ds['id']}: {e}", file=sys.stderr)
            traceback.print_exc(limit=2)
            if store:
                store.fail(ds["id"], str(e))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
