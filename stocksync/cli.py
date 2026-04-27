"""argparse entrypoint: ``python -m stocksync sync ...``"""
from __future__ import annotations

import argparse
import logging
import sys

from . import config as config_mod
from . import db as db_mod
from . import sync as sync_mod


def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="stocksync")
    sub = p.add_subparsers(dest="command", required=True)

    s = sub.add_parser("sync", help="Run a sync against one or more stores")
    s.add_argument(
        "--store", default="all",
        help="Store name from .env (e.g. 'store1') or 'all' (default).",
    )
    s.add_argument(
        "--trigger", default="manual", choices=("manual", "cron"),
        help="What invoked this run (recorded in sync_runs).",
    )
    dry = s.add_mutually_exclusive_group()
    dry.add_argument(
        "--dry-run", dest="dry_run", action="store_true", default=None,
        help="Force dry run (no Shopify writes). Overrides .env.",
    )
    dry.add_argument(
        "--no-dry-run", dest="dry_run", action="store_false",
        help="Force a real run. Overrides .env.",
    )

    sub.add_parser("init-db", help="Create the SQLite schema and exit")
    return p


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
    )
    args = _build_parser().parse_args(argv)

    cfg = config_mod.load()
    conn = db_mod.connect(cfg.db_path)
    config_mod.ensure_stores_seeded(conn, list(cfg.stores))

    if args.command == "init-db":
        print(f"DB initialized at {cfg.db_path}")
        return 0

    if args.command == "sync":
        store_configs = config_mod.load_store_configs(conn, list(cfg.stores))
        if args.store != "all":
            store_configs = [s for s in store_configs if s.name == args.store]
            if not store_configs:
                print(f"No enabled store named {args.store!r}", file=sys.stderr)
                return 2

        dry_run = cfg.dry_run if args.dry_run is None else args.dry_run

        if not store_configs:
            msg = (
                "No stores configured. Set STORE1_DOMAIN/TOKEN/LOCATION_ID "
                "(and STORE2_*) in the environment or .env."
            )
            print(msg, file=sys.stderr)
            return 2

        run_id = sync_mod.run(
            conn=conn,
            source_url=cfg.source_url,
            stores=store_configs,
            api_version=cfg.api_version,
            dry_run=dry_run,
            trigger=args.trigger,
        )
        print(f"Run {run_id} complete.")
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
