"""Upload parsing, schema inference, reference statistics, feature importance.

Security posture: only CSV/Parquet by extension, size/row/column
caps from settings, server-generated storage filenames (client filenames are
never used as paths), and column names are treated as untrusted labels.
"""

import contextlib
import hashlib
import io
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from modeldriftwatch.app.config import Settings
from modeldriftwatch.app.services.drift.numerical import quantile_bin_edges

ALLOWED_EXTENSIONS = {".csv", ".parquet"}
PREDICTION_NAMES = {"prediction", "predictions", "predicted", "prediction_proba"}
PROBA_NAMES = {"prediction_proba", "proba", "probability"}
TARGET_NAMES = {"target", "label", "y_true", "actual"}
ID_NAMES = {"row_key", "id", "prediction_id"}

# Roles stored in feature_schema JSON: numerical | categorical | target | prediction | id | datetime


class IngestionError(ValueError):
    """Raised for any invalid upload; routers map it to a 422 envelope."""


def content_hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


async def read_upload_capped(upload: Any, settings: Settings) -> tuple[bytes, str]:
    """Read an UploadFile in chunks, aborting as soon as the size cap is hit.

    Enforces CL size when declared and streams with a hard byte cap so an
    oversized/chunked body is rejected during transfer, not after being
    fully buffered and parsed.
    """
    max_bytes = settings.max_upload_mb * 1024 * 1024
    filename = str(getattr(upload, "filename", "") or "")
    size = getattr(upload, "size", None)
    if size is not None and int(size) > max_bytes:
        raise IngestionError(f"Upload exceeds {settings.max_upload_mb} MB limit.")
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await upload.read(1024 * 1024)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise IngestionError(f"Upload exceeds {settings.max_upload_mb} MB limit.")
        chunks.append(chunk)
    return b"".join(chunks), filename


def read_upload_capped_sync(upload: Any, settings: Settings) -> tuple[bytes, str]:
    """Synchronous twin of read_upload_capped for threadpool (def) endpoints."""
    max_bytes = settings.max_upload_mb * 1024 * 1024
    filename = str(getattr(upload, "filename", "") or "")
    size = getattr(upload, "size", None)
    if size is not None and int(size) > max_bytes:
        raise IngestionError(f"Upload exceeds {settings.max_upload_mb} MB limit.")
    handle = upload.file
    with contextlib.suppress(OSError, ValueError):
        handle.seek(0)
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = handle.read(1024 * 1024)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise IngestionError(f"Upload exceeds {settings.max_upload_mb} MB limit.")
        chunks.append(chunk)
    return b"".join(chunks), filename


def read_upload(data: bytes, filename: str, settings: Settings) -> pd.DataFrame:
    if len(data) == 0:
        raise IngestionError("Uploaded file is empty.")
    if len(data) > settings.max_upload_mb * 1024 * 1024:
        raise IngestionError(f"Upload exceeds {settings.max_upload_mb} MB limit.")
    suffix = Path(filename).suffix.lower()
    if suffix not in ALLOWED_EXTENSIONS:
        raise IngestionError(f"Unsupported file type '{suffix or '(none)'}'. Use CSV or Parquet.")
    try:
        if suffix == ".csv":
            # Row cap enforced during parsing (read one past the limit so the
            # post-parse check below can reject instead of silently truncating).
            frame = pd.read_csv(io.BytesIO(data), nrows=settings.max_rows + 1)
        else:
            import pyarrow.parquet as pq

            pf = pq.ParquetFile(io.BytesIO(data))
            meta = pf.metadata
            if meta.num_rows > settings.max_rows:
                raise IngestionError(
                    f"Row count {meta.num_rows} exceeds limit {settings.max_rows}."
                )
            if len(meta.schema.names) > settings.max_columns:
                raise IngestionError(
                    f"Column count {len(meta.schema.names)} exceeds limit {settings.max_columns}."
                )
            if meta.num_rows * len(meta.schema.names) > settings.max_cells:
                raise IngestionError(
                    f"Cell count {meta.num_rows * len(meta.schema.names)} exceeds limit {settings.max_cells}."
                )
            frame = pf.read().to_pandas()
    except IngestionError:
        raise
    except Exception as exc:
        raise IngestionError(f"Could not parse file as {suffix[1:].upper()}: {exc}") from exc
    if frame.empty:
        raise IngestionError("Uploaded file contains no rows.")
    if len(frame) > settings.max_rows:
        raise IngestionError(f"Row count {len(frame)} exceeds limit {settings.max_rows}.")
    if frame.shape[1] > settings.max_columns:
        raise IngestionError(f"Column count {frame.shape[1]} exceeds limit {settings.max_columns}.")
    if len(frame) * frame.shape[1] > settings.max_cells:
        raise IngestionError(
            f"Cell count {len(frame) * frame.shape[1]} exceeds limit {settings.max_cells}."
        )
    frame.columns = [str(c) for c in frame.columns]
    if len(set(frame.columns)) != len(frame.columns):
        raise IngestionError("Duplicate column names are not allowed.")
    return frame


def infer_feature_schema(frame: pd.DataFrame) -> dict[str, str]:
    """Name-convention + dtype inference. Explicit schemas from clients win."""
    schema: dict[str, str] = {}
    for col in frame.columns:
        lower = col.strip().lower()
        if lower in PROBA_NAMES or lower in PREDICTION_NAMES:
            schema[col] = "prediction"
        elif lower in TARGET_NAMES:
            schema[col] = "target"
        elif lower in ID_NAMES:
            schema[col] = "id"
        elif pd.api.types.is_datetime64_any_dtype(frame[col]):
            schema[col] = "datetime"
        elif pd.api.types.is_numeric_dtype(frame[col]):
            schema[col] = "numerical"
        else:
            schema[col] = "categorical"
    return schema


def validate_schema(schema: dict[str, str]) -> dict[str, str]:
    allowed = {"numerical", "categorical", "target", "prediction", "id", "datetime"}
    bad = {k: v for k, v in schema.items() if v not in allowed}
    if bad:
        raise IngestionError(f"Invalid feature roles: {bad}. Allowed: {sorted(allowed)}.")
    return schema


def features_of_role(schema: dict[str, str], role: str) -> list[str]:
    return [c for c, r in schema.items() if r == role and c]


def compute_reference_stats(
    frame: pd.DataFrame, schema: dict[str, str], n_bins: int = 10, max_categories: int = 500
) -> dict[str, object]:
    """Per-feature cached stats: quantile bin edges (numerical), category
    frequencies (categorical), min/max/mean/std, missing rate, nunique."""
    stats: dict[str, object] = {}
    for col, role in schema.items():
        if col not in frame.columns:
            continue
        series = frame[col]
        entry: dict[str, object] = {
            "role": role,
            "dtype": str(series.dtype),
            "missing_rate": float(series.isna().mean()),
            "n_unique": int(series.dropna().nunique()),
        }
        if role == "numerical" or (
            role in {"target", "prediction"} and pd.api.types.is_numeric_dtype(series)
        ):
            numeric = pd.to_numeric(series, errors="coerce").dropna()
            if not numeric.empty:
                entry.update(
                    {
                        "min": float(numeric.min()),
                        "max": float(numeric.max()),
                        "mean": float(numeric.mean()),
                        "std": float(numeric.std(ddof=1)) if len(numeric) > 1 else 0.0,
                        "bin_edges": [
                            float(v)
                            for v in quantile_bin_edges(numeric.to_numpy(dtype=float), n_bins)
                        ],
                    }
                )
        if role == "categorical" or not pd.api.types.is_numeric_dtype(series):
            counts = series.dropna().value_counts(normalize=True)
            entry["category_frequencies"] = {
                str(k): float(v) for k, v in counts.head(max_categories).items()
            }
        stats[col] = entry
    return stats


@dataclass(frozen=True)
class ImportanceResult:
    weights: dict[str, float]
    method: str


def compute_feature_importance(
    frame: pd.DataFrame, schema: dict[str, str], task_type: str = "regression"
) -> ImportanceResult:
    """Feature importance for ranking drift severity.

    With a target column: RandomForest impurity importance on encoded features
    (method recorded honestly). Without one: equal weights (method recorded) —
    model-less datasets with no labels cannot yield true importance.
    """
    feature_cols = features_of_role(schema, "numerical") + features_of_role(schema, "categorical")
    target_cols = features_of_role(schema, "target")
    if not feature_cols:
        return ImportanceResult({}, "none")
    equal = {c: 1.0 / len(feature_cols) for c in feature_cols}
    if not target_cols or len(frame) < 50:
        return ImportanceResult(equal, "equal (no usable target column)")

    target_col = target_cols[0]
    try:
        from sklearn.compose import ColumnTransformer
        from sklearn.ensemble import RandomForestClassifier, RandomForestRegressor
        from sklearn.impute import SimpleImputer
        from sklearn.pipeline import Pipeline
        from sklearn.preprocessing import OneHotEncoder

        numeric_cols = features_of_role(schema, "numerical")
        cat_cols = features_of_role(schema, "categorical")
        transformers = []
        if numeric_cols:
            transformers.append(("num", SimpleImputer(strategy="median"), numeric_cols))
        if cat_cols:
            transformers.append(
                (
                    "cat",
                    Pipeline(
                        [
                            ("imp", SimpleImputer(strategy="most_frequent")),
                            ("oh", OneHotEncoder(handle_unknown="ignore")),
                        ]
                    ),
                    cat_cols,
                )
            )
        pre = ColumnTransformer(transformers)
        if task_type == "regression":
            y = pd.to_numeric(frame[target_col], errors="coerce")
            model = RandomForestRegressor(n_estimators=100, random_state=42, n_jobs=-1)
        else:
            y = frame[target_col].astype(str)
            model = RandomForestClassifier(n_estimators=100, random_state=42, n_jobs=-1)
        mask = (
            y.notna()
            if task_type == "regression"
            else pd.Series([v not in ("nan", "None") for v in y], index=frame.index)
        )
        if int(mask.sum()) < 50 or y[mask].nunique() < 2:
            return ImportanceResult(equal, "equal (target not usable for importance)")
        # Importance is a ranking aid: train on a deterministic ≤20k subsample (documented
        # in method string) so reference registration stays fast on 100k-row uploads.
        usable_idx = np.flatnonzero(mask.to_numpy())
        if usable_idx.size > 20_000:
            rng = np.random.default_rng(42)
            usable_idx = np.sort(rng.choice(usable_idx, size=20_000, replace=False))
        pipe = Pipeline([("pre", pre), ("model", model)])
        pipe.fit(frame.iloc[usable_idx][feature_cols], y.iloc[usable_idx])
        names = list(pipe.named_steps["pre"].get_feature_names_out())
        importances = pipe.named_steps["model"].feature_importances_
        weights = {c: 0.0 for c in feature_cols}
        for name, imp in zip(names, importances, strict=True):
            # Names look like "num__temperature" / "cat__region_N": strip transformer prefix.
            base_name = name.split("__", 1)[-1]
            for col in feature_cols:
                if base_name.startswith(f"{col}_") or base_name == col:
                    weights[col] += float(imp)
                    break
        total = sum(weights.values())
        if total <= 0:
            return ImportanceResult(equal, "equal (zero total importance)")
        weights = {k: v / total for k, v in weights.items()}
        return ImportanceResult(
            weights, "random_forest_impurity (reference target, ≤20k subsample)"
        )
    except Exception:
        return ImportanceResult(equal, "equal (importance computation failed)")


def storage_path_for(settings: Settings, *parts: str) -> Path:
    path = settings.storage_dir.joinpath(*parts)
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def write_parquet(frame: pd.DataFrame, path: Path) -> None:
    frame.to_parquet(path, index=False)


def read_parquet(path: str | Path) -> pd.DataFrame:
    return pd.read_parquet(path)


def numpy_nan_to_none(value: float) -> float | None:
    return None if not np.isfinite(value) else float(value)
