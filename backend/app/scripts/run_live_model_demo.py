from __future__ import annotations

import argparse
import json
import time
from pathlib import Path
from typing import Any

from ..core.mongo import initialize_database
from ..services.file_storage import LocalModelStorage
from ..services.live_model_demo import DemoEventEmitter, run_live_model_demo
from ..services.ml_training import ModelStorage, get_model_storage


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=("Run the V-Kallpa ETL, anomaly notification, and forecasting demo")
    )
    parser.add_argument("tenant_id", help="Existing tenant id or Mongo company id")
    parser.add_argument(
        "--recipient",
        help="Notification email; defaults to the first active tenant user",
    )
    parser.add_argument(
        "--horizon-hours",
        type=int,
        default=24,
        choices=range(1, 169),
        metavar="1-168",
    )
    parser.add_argument(
        "--spike-multiplier",
        type=float,
        default=100.0,
        help="Multiplier applied to the tenant historical peak",
    )
    parser.add_argument(
        "--model-dir",
        type=Path,
        help="Use local model files instead of the configured Azure container",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Print only the final machine-readable JSON summary",
    )
    parser.add_argument(
        "--pause-seconds",
        type=float,
        default=0.0,
        help="Pause after each visible stage during a presentation",
    )
    return parser


def _build_storage(model_dir: Path | None) -> ModelStorage:
    if model_dir is not None:
        return LocalModelStorage(model_dir)
    return get_model_storage()


def _build_stage_printer(pause_seconds: float) -> DemoEventEmitter:
    def print_stage(stage: str, details: dict[str, Any]) -> None:
        label = stage.replace("_", " ").upper()
        print(f"\n[{label}]")
        print(json.dumps(details, indent=2, default=str, ensure_ascii=False))
        if pause_seconds > 0:
            time.sleep(pause_seconds)

    return print_stage


def _build_human_summary(result: dict[str, Any]) -> dict[str, Any]:
    forecast = dict(result["forecast"])
    points = list(forecast.pop("points"))
    forecast["first_prediction"] = points[0]
    forecast["last_prediction"] = points[-1]
    return {**result, "forecast": forecast}


def main() -> None:
    """Run the tenant-scoped live model demonstration."""
    args = _build_parser().parse_args()
    if args.spike_multiplier <= 1:
        raise SystemExit("--spike-multiplier must be greater than 1")
    if args.pause_seconds < 0:
        raise SystemExit("--pause-seconds cannot be negative")

    initialize_database()
    result = run_live_model_demo(
        args.tenant_id,
        _build_storage(args.model_dir),
        recipient=args.recipient,
        horizon_hours=args.horizon_hours,
        spike_multiplier=args.spike_multiplier,
        emit=None if args.json else _build_stage_printer(args.pause_seconds),
    )
    if args.json:
        print(json.dumps(result, indent=2, default=str, ensure_ascii=False))
        return

    print("\n[DEMO COMPLETADA]")
    print(
        json.dumps(
            _build_human_summary(result),
            indent=2,
            default=str,
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
