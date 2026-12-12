"""Data-quality checks (docs/methodology.md §3) — deliberately separate from drift.

A unit change (°C→°F), a broken upstream column, or a missing-value spike must
surface as a *quality* finding ("fix the pipeline"), not as concept drift.
Checks: schema mismatch (missing/extra columns, dtype changes), missing-rate
change, out-of-range share (reference min/max and 0.5–99.5 percentile envelope),
constant columns, duplicate-row rate change.
"""

from dataclasses import dataclass, field

import pandas as pd

from modeldriftwatch.app.services.drift.numerical import DriftConfig


@dataclass(frozen=True)
class QualityFinding:
    check: str
    feature: str | None
    severity: str  # "warning" | "critical"
    message: str
    details: dict[str, object] = field(default_factory=dict)


def _missing_rate(s: pd.Series) -> float:
    return float(s.isna().mean()) if len(s) else 0.0


def _duplicate_rate(df: pd.DataFrame) -> float:
    return float(df.duplicated().mean()) if len(df) else 0.0


def quality_checks(
    reference: pd.DataFrame,
    current: pd.DataFrame,
    config: DriftConfig,
    excluded_columns: frozenset[str] = frozenset(),
) -> list[QualityFinding]:
    """Quality findings over feature columns only.

    ``excluded_columns`` carries non-feature roles (target/prediction/id):
    a scored batch legitimately has no ``target`` column until delayed labels
    arrive, and ``row_key`` values legitimately fall outside the reference
    envelope — neither is a pipeline break (issue #10: such findings fired
    R3_quality_critical on every Elec2 batch and masked RETRAIN).
    """
    findings: list[QualityFinding] = []
    ref_cols = [c for c in reference.columns if c not in excluded_columns]
    cur_cols = [c for c in current.columns if c not in excluded_columns]

    missing_cols = [c for c in ref_cols if c not in cur_cols]
    extra_cols = [c for c in cur_cols if c not in ref_cols]
    if missing_cols:
        findings.append(
            QualityFinding(
                "schema_missing_columns",
                None,
                "critical",
                f"Current batch is missing {len(missing_cols)} reference column(s).",
                {"columns": missing_cols},
            )
        )
    if extra_cols:
        findings.append(
            QualityFinding(
                "schema_extra_columns",
                None,
                "warning",
                f"Current batch has {len(extra_cols)} column(s) not in the reference.",
                {"columns": extra_cols},
            )
        )

    for col in ref_cols:
        if col not in cur_cols:
            continue
        ref_s, cur_s = reference[col], current[col]
        if str(ref_s.dtype) != str(cur_s.dtype):
            findings.append(
                QualityFinding(
                    "dtype_change",
                    col,
                    "warning",
                    f"Dtype of '{col}' changed from {ref_s.dtype} to {cur_s.dtype}.",
                    {"reference_dtype": str(ref_s.dtype), "current_dtype": str(cur_s.dtype)},
                )
            )

        ref_missing, cur_missing = _missing_rate(ref_s), _missing_rate(cur_s)
        if abs(cur_missing - ref_missing) > config.missing_rate_delta:
            findings.append(
                QualityFinding(
                    "missing_rate_change",
                    col,
                    "warning",
                    f"Missing rate of '{col}' changed from {ref_missing:.1%} to {cur_missing:.1%}.",
                    {"reference_missing_rate": ref_missing, "current_missing_rate": cur_missing},
                )
            )

        if pd.api.types.is_numeric_dtype(ref_s) and pd.api.types.is_numeric_dtype(cur_s):
            ref_num = pd.to_numeric(ref_s, errors="coerce").dropna()
            cur_num = pd.to_numeric(cur_s, errors="coerce").dropna()
            if not ref_num.empty and not cur_num.empty:
                ref_min, ref_max = float(ref_num.min()), float(ref_num.max())
                lo, hi = (float(v) for v in ref_num.quantile([0.005, 0.995]))
                outside_minmax = float(((cur_num < ref_min) | (cur_num > ref_max)).mean())
                outside_envelope = float(((cur_num < lo) | (cur_num > hi)).mean())
                if outside_envelope > config.out_of_range_share_threshold:
                    findings.append(
                        QualityFinding(
                            "out_of_range_share",
                            col,
                            "warning",
                            f"{outside_envelope:.1%} of '{col}' values fall outside the reference "
                            f"0.5–99.5 percentile envelope [{lo:.4g}, {hi:.4g}] "
                            f"({outside_minmax:.1%} outside reference min/max).",
                            {
                                "outside_envelope_share": outside_envelope,
                                "outside_minmax_share": outside_minmax,
                                "reference_min": ref_min,
                                "reference_max": ref_max,
                            },
                        )
                    )

        ref_nunique = int(ref_s.dropna().nunique())
        cur_nunique = int(cur_s.dropna().nunique())
        if cur_nunique <= 1 and ref_nunique > 1:
            findings.append(
                QualityFinding(
                    "constant_column",
                    col,
                    "warning",
                    f"'{col}' is constant in the current batch but varied in the reference.",
                    {"reference_nunique": ref_nunique, "current_nunique": cur_nunique},
                )
            )

    ref_dup, cur_dup = _duplicate_rate(reference[ref_cols]), _duplicate_rate(current[cur_cols])
    if abs(cur_dup - ref_dup) > config.missing_rate_delta:
        findings.append(
            QualityFinding(
                "duplicate_rate_change",
                None,
                "warning",
                f"Duplicate-row rate changed from {ref_dup:.1%} to {cur_dup:.1%}.",
                {"reference_duplicate_rate": ref_dup, "current_duplicate_rate": cur_dup},
            )
        )

    return findings
