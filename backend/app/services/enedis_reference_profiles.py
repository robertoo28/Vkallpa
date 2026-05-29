from __future__ import annotations

import hashlib
import math
import re
import unicodedata
from dataclasses import dataclass
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

import pandas as pd

ReferenceSegment = Literal["C3", "C4", "C5"]

FIXTURE_DIR = Path(__file__).resolve().parent / "fixtures" / "enedis_open_data"
REFERENCE_FILES = (
    "conso_sup36_sample.xlsx",
    "conso_inf36_sample.xlsx",
)
SLOT_COUNT = 48
MIN_LOAD_RATIO = 0.015
MAX_LOAD_RATIO = 0.92


@dataclass(frozen=True)
class EnedisReferenceCurve:
    """Reference load curve extracted from public Enedis aggregates."""

    name: str
    archetype: str
    profile: str
    power_range: str
    sector: str | None
    subscribed_power_kva: float
    segment: ReferenceSegment
    load_ratios: tuple[float, ...]
    source_file: str


def _seed_int(*parts: object) -> int:
    raw = "|".join(str(part) for part in parts).encode("utf-8")
    return int(hashlib.sha256(raw).hexdigest()[:16], 16)


def _normalize_label(value: str) -> str:
    normalized = unicodedata.normalize("NFKD", value)
    ascii_value = normalized.encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-z0-9]+", "_", ascii_value.lower()).strip("_")


def _find_column(
    columns: list[str],
    needles: tuple[str, ...],
    *,
    required: bool = True,
) -> str | None:
    normalized_columns = {column: _normalize_label(column) for column in columns}
    for column, normalized in normalized_columns.items():
        if all(needle in normalized for needle in needles):
            return column
    if required:
        joined = ", ".join(columns)
        raise ValueError(f"Missing Enedis reference column: {needles} in {joined}")
    return None


def _parse_power_range(label: str) -> float:
    normalized = _normalize_label(label)
    if "total_36_250" in normalized:
        return 120.0
    if "total_250" in normalized:
        return 650.0
    if "2000" in normalized and "total" not in normalized:
        return 2400.0
    if "total_36_kva" in normalized or "total_36" in normalized:
        return 30.0

    numbers = [float(match) for match in re.findall(r"\d+(?:\.\d+)?", label)]
    if len(numbers) >= 2:
        return (numbers[-2] + numbers[-1]) / 2
    if numbers:
        return numbers[-1]
    return 36.0


def _segment_for_power(subscribed_power_kva: float) -> ReferenceSegment:
    if subscribed_power_kva <= 36:
        return "C5"
    if subscribed_power_kva <= 250:
        return "C4"
    return "C3"


def _infer_archetype(profile: str, sector: str | None) -> str:
    normalized = _normalize_label(f"{profile} {sector or ''}")
    if "industrie" in normalized:
        return "industrial"
    if "tertiaire" in normalized or "ent1" in normalized:
        return "office"
    if "ent3" in normalized:
        return "industrial"
    if "pro" in normalized:
        return "campus"
    return "campus"


def _safe_float(value: Any) -> float | None:
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(result):
        return None
    return result


def _build_curve(
    source_file: str,
    group_values: tuple[Any, ...],
    group: pd.DataFrame,
    group_columns: list[str],
) -> EnedisReferenceCurve | None:
    profile = str(group_values[group_columns.index("profile")])
    power_range = str(group_values[group_columns.index("power_range")])
    sector = None
    if "sector" in group_columns:
        raw_sector = group_values[group_columns.index("sector")]
        sector = str(raw_sector) if not pd.isna(raw_sector) else None

    subscribed_power_kva = _parse_power_range(power_range)
    if subscribed_power_kva <= 0:
        return None

    slot_rows: Any = group.groupby("slot", as_index=False)["power_kw"].mean()
    slot_means = {
        int(row["slot"]): float(row["power_kw"]) for row in slot_rows.to_dict("records")
    }
    if not slot_means:
        return None

    fallback = sum(slot_means.values()) / len(slot_means)
    if fallback <= 0:
        return None

    load_ratios: list[float] = []
    for slot in range(SLOT_COUNT):
        power_kw = slot_means.get(slot, fallback)
        ratio = power_kw / subscribed_power_kva
        load_ratios.append(max(MIN_LOAD_RATIO, min(MAX_LOAD_RATIO, ratio)))

    archetype = _infer_archetype(profile, sector)
    name_parts = [archetype, _normalize_label(profile), _normalize_label(power_range)]
    if sector is not None:
        name_parts.append(_normalize_label(sector))

    return EnedisReferenceCurve(
        name=":".join(name_parts),
        archetype=archetype,
        profile=profile,
        power_range=power_range,
        sector=sector,
        subscribed_power_kva=subscribed_power_kva,
        segment=_segment_for_power(subscribed_power_kva),
        load_ratios=tuple(load_ratios),
        source_file=source_file,
    )


def _load_curves_from_file(path: Path) -> list[EnedisReferenceCurve]:
    df = pd.read_excel(path)
    columns = [str(column) for column in df.columns]
    date_col = _find_column(columns, ("horodate",))
    profile_col = _find_column(columns, ("profil",))
    range_col = _find_column(columns, ("plage", "puissance"))
    power_col = _find_column(columns, ("courbe", "moyenne", "n1", "n2", "wh"))
    sector_col = _find_column(columns, ("secteur",), required=False)
    if date_col is None or profile_col is None or range_col is None:
        return []
    if power_col is None:
        return []

    timestamps: Any = pd.to_datetime(df[date_col], errors="coerce")
    power_wh: Any = pd.to_numeric(df[power_col], errors="coerce")
    normalized = pd.DataFrame(
        {
            "profile": df[profile_col],
            "power_range": df[range_col],
            "slot": timestamps.dt.hour * 2 + timestamps.dt.minute // 30,
            "power_kw": power_wh / 500.0,
        }
    )
    group_columns = ["profile", "power_range"]
    if sector_col is not None:
        normalized["sector"] = df[sector_col]
        group_columns.append("sector")

    normalized = normalized.dropna(subset=[*group_columns, "slot", "power_kw"])
    curves: list[EnedisReferenceCurve] = []
    for group_values, group in normalized.groupby(group_columns):
        values = group_values if isinstance(group_values, tuple) else (group_values,)
        curve = _build_curve(path.name, values, group, group_columns)
        if curve is not None:
            curves.append(curve)
    return curves


@lru_cache(maxsize=1)
def load_reference_curves() -> tuple[EnedisReferenceCurve, ...]:
    """Load Enedis public Excel samples as reusable reference curves."""
    curves: list[EnedisReferenceCurve] = []
    for file_name in REFERENCE_FILES:
        path = FIXTURE_DIR / file_name
        if path.exists():
            curves.extend(_load_curves_from_file(path))
    return tuple(curves)


def select_reference_curve(
    archetype: str,
    subscribed_power_kva: float | None,
    *seed_parts: object,
) -> EnedisReferenceCurve | None:
    """Select a stable Enedis reference curve for a building."""
    curves = load_reference_curves()
    if not curves:
        return None

    candidates = [curve for curve in curves if curve.archetype == archetype]
    if not candidates:
        candidates = list(curves)

    if subscribed_power_kva is None:
        index = _seed_int(archetype, *seed_parts) % len(candidates)
        return candidates[index]

    preferred_power = max(float(subscribed_power_kva), 1.0)

    def score(curve: EnedisReferenceCurve) -> float:
        power_gap = abs(
            math.log(max(curve.subscribed_power_kva, 1.0) / preferred_power)
        )
        tie_breaker = _seed_int(curve.name, *seed_parts) / float(16**16)
        return power_gap + tie_breaker * 0.15

    ranked = sorted(candidates, key=score)
    candidate_count = min(3, len(ranked))
    index = _seed_int("curve-choice", *seed_parts) % candidate_count
    return ranked[index]


def get_reference_load_ratio(
    point: dict[str, Any],
    timestamp: datetime,
    archetype: str,
) -> float | None:
    """Return the reference load ratio for a point and timestamp."""
    subscribed_power_kva = _safe_float(point.get("subscribed_power_kva"))
    curve = select_reference_curve(
        archetype,
        subscribed_power_kva,
        point.get("prm", ""),
        point.get("building_id", ""),
    )
    if curve is None:
        return None

    slot = timestamp.hour * 2 + timestamp.minute // 30
    return curve.load_ratios[slot % SLOT_COUNT]
