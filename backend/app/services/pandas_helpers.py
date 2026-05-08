from __future__ import annotations

from typing import Any, cast

import numpy as np
import pandas as pd
from scipy import stats


def as_any(value: object) -> Any:
    """Cast pandas/numpy values at dynamic dataframe boundaries."""
    return cast(Any, value)


def datetime_index(df: pd.DataFrame) -> pd.DatetimeIndex:
    """Return a dataframe index that is known to contain datetimes."""
    return cast(pd.DatetimeIndex, df.index)


def min_date_iso(df: pd.DataFrame) -> str:
    """Return the minimum dataframe index date as an ISO string."""
    return as_any(datetime_index(df).min()).date().isoformat()


def max_date_iso(df: pd.DataFrame) -> str:
    """Return the maximum dataframe index date as an ISO string."""
    return as_any(datetime_index(df).max()).date().isoformat()


def numeric_sum(value: object) -> float:
    """Coerce a pandas-like series to numeric values and return its sum."""
    return float(as_any(pd.to_numeric(value, errors="coerce")).sum())


def replace_outliers_with_mean(
    df: pd.DataFrame,
    threshold: int = 50,
) -> pd.DataFrame:
    """Replace numeric outliers with each column mean."""
    df_cleaned = df.copy()
    numeric_cols = df_cleaned.select_dtypes(include=[np.number]).columns

    for col in numeric_cols:
        series = as_any(df_cleaned[col])
        col_mean = series.mean()
        z_scores = as_any(np.abs(as_any(stats.zscore(series))))
        df_cleaned[col] = series.mask(z_scores > threshold, col_mean)

    return df_cleaned
