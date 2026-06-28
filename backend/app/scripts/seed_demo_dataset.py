from __future__ import annotations

import json

from ..core.mongo import initialize_database
from ..services.demo_dataset import seed_demo_dataset


def main() -> None:
    """Seed the local MongoDB with the V-Kallpa demo dataset."""
    initialize_database()
    summary = seed_demo_dataset()
    print(json.dumps(summary, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
