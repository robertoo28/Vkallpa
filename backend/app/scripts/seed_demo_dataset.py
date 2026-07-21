from __future__ import annotations

import argparse
import json
from collections.abc import Sequence

from ..core.mongo import initialize_database, sync_bootstrap_admin
from ..services.demo_dataset import reset_demo_dataset, seed_demo_dataset


def _parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Seed the V-Kallpa demo dataset.")
    parser.add_argument(
        "--data-only",
        action="store_true",
        help="Seed tenants, sites, energy, and anomalies without demo accounts.",
    )
    parser.add_argument(
        "--reset",
        action="store_true",
        help="Delete and recreate only the two deterministic demo tenants.",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> None:
    """Seed the configured MongoDB database with deterministic demo data."""
    args = _parse_args(argv)
    initialize_database()
    sync_bootstrap_admin()
    reset_summary = reset_demo_dataset() if args.reset else None
    summary = seed_demo_dataset(include_users=not args.data_only)
    if reset_summary is not None:
        summary["reset"] = reset_summary
    print(json.dumps(summary, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
