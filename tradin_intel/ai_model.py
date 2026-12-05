from __future__ import annotations

import json
import math
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from .config import ROOT

FEATURES = [
    "directional_score", "agreement_index", "conviction_index",
    "return_30s_bps", "return_180s_bps", "ema_gap_bps", "rsi_14",
    "volatility_60s_bps", "active_groups", "quote_age_ms", "quote_event_age_ms",
    "price_divergence_bps", "spread_bps",
]
CLASSES = (-1, 0, 1)
FEATURE_VERSION = 2


def _feature_vector(row: dict[str, Any]) -> list[float]:
    values = []
    for name in FEATURES:
        value = row.get(name)
        try:
            number = float(value)
            if not math.isfinite(number):
                number = 0.0
        except (TypeError, ValueError):
            number = 0.0
        values.append(number)
    return values


def build_training_rows(db_path: str | Path, symbol: str, horizon_seconds: int,
                        cost_bps: float = 0.0, min_edge_bps: float = 0.5,
                        max_future_lag_seconds: float = 8.0) -> tuple[np.ndarray, np.ndarray, list[float]]:
    """Build chronological labels using the same broker feed and executable Bid/Ask sides."""
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    try:
        columns = {r[1] for r in conn.execute("PRAGMA table_info(signal_history)").fetchall()}
        if "features_json" not in columns:
            raise RuntimeError("Database schema is old. Restart the updated engine to migrate feature history.")
        rows = conn.execute(
            "SELECT updated_ts, reference_bid, reference_ask, reference_source, features_json "
            "FROM signal_history WHERE symbol=? AND reference_source='mt5' "
            "AND reference_bid>0 AND reference_ask>=reference_bid AND features_json IS NOT NULL "
            "ORDER BY updated_ts", (symbol.upper(),)
        ).fetchall()
        future_ticks = conn.execute(
            "SELECT received_ts,bid,ask FROM ticks WHERE symbol=? AND source='mt5' "
            "AND bid>0 AND ask>=bid ORDER BY received_ts", (symbol.upper(),)
        ).fetchall()
    finally:
        conn.close()

    if not rows or not future_ticks:
        return np.empty((0, len(FEATURES))), np.empty((0,), dtype=int), []

    tick_times = [float(t["received_ts"]) for t in future_ticks]
    import bisect

    X: list[list[float]] = []
    y: list[int] = []
    times: list[float] = []
    next_allowed = -float("inf")
    for row in rows:
        ts = float(row["updated_ts"])
        if ts < next_allowed:
            continue
        target = ts + int(horizon_seconds)
        idx = bisect.bisect_left(tick_times, target)
        if idx >= len(future_ticks):
            continue
        future = future_ticks[idx]
        if float(future["received_ts"]) - target > max_future_lag_seconds:
            continue
        try:
            features = json.loads(row["features_json"])
        except (TypeError, json.JSONDecodeError):
            continue
        if not isinstance(features, dict):
            continue
        entry_bid, entry_ask = float(row["reference_bid"]), float(row["reference_ask"])
        exit_bid, exit_ask = float(future["bid"]), float(future["ask"])
        if min(entry_bid, entry_ask, exit_bid, exit_ask) <= 0:
            continue
        long_net_bps = (exit_bid / entry_ask - 1.0) * 10_000.0 - cost_bps
        short_net_bps = (entry_bid / exit_ask - 1.0) * 10_000.0 - cost_bps
        if long_net_bps >= min_edge_bps and long_net_bps > short_net_bps:
            label = 1
        elif short_net_bps >= min_edge_bps and short_net_bps > long_net_bps:
            label = -1
        else:
            label = 0
        X.append(_feature_vector(features))
        y.append(label)
        times.append(ts)
        next_allowed = ts + horizon_seconds

    return np.asarray(X, dtype=float), np.asarray(y, dtype=int), times


@dataclass
class TrainingResult:
    symbol: str
    horizon_seconds: int
    status: str
    samples: int
    train_samples: int
    holdout_samples: int
    brier_model: float | None = None
    brier_baseline: float | None = None
    holdout_ece: float | None = None
    holdout_accuracy: float | None = None
    majority_baseline_accuracy: float | None = None
    directional_samples: int = 0
    directional_precision: float | None = None
    approved: bool = False
    message: str = ""
    feature_version: int = FEATURE_VERSION

    def to_dict(self) -> dict[str, Any]:
        return self.__dict__.copy()


def train_one(db_path: str | Path, symbol: str, horizon_seconds: int,
              model_dir: str | Path | None = None, cost_bps: float = 0.0,
              min_samples: int = 500, min_edge_bps: float = 0.5) -> TrainingResult:
    X, y, times = build_training_rows(db_path, symbol, horizon_seconds,
                                      cost_bps=cost_bps, min_edge_bps=min_edge_bps)
    n = len(y)
    split = int(n * 0.80)
    result = TrainingResult(symbol.upper(), horizon_seconds, "INSUFFICIENT_DATA", n,
                            split, n - split, message="Need at least 500 non-overlapping MT5-labelled samples.")
    if n < min_samples or split < 300 or n - split < 100:
        return result
    holdout_start = times[split]
    train_indices = [i for i in range(split) if times[i] + horizon_seconds <= holdout_start]
    result.train_samples = len(train_indices)
    if len(train_indices) < 300:
        result.status = "INSUFFICIENT_PURGED_TRAIN_DATA"
        result.message = "Purging the label horizon leaves fewer than 300 training samples."
        return result
    if set(np.unique(y[train_indices]).tolist()) != set(CLASSES):
        result.status = "INSUFFICIENT_CLASSES"
        result.message = "Training period must contain SELL, HOLD and BUY labels."
        return result
    if set(np.unique(y[split:]).tolist()) != set(CLASSES):
        result.status = "INVALID_HOLDOUT_CLASSES"
        result.message = "Chronological holdout must contain all three classes; collect more varied data."
        return result

    try:
        from sklearn.calibration import CalibratedClassifierCV
        from sklearn.ensemble import HistGradientBoostingClassifier
        from sklearn.model_selection import TimeSeriesSplit
        from sklearn.metrics import accuracy_score
        import joblib
    except ImportError as exc:
        result.status = "DEPENDENCY_MISSING"
        result.message = f"Install scikit-learn and joblib: {exc}"
        return result

    X_train, y_train = X[train_indices], y[train_indices]
    X_test, y_test = X[split:], y[split:]
    base = HistGradientBoostingClassifier(
        max_iter=160, learning_rate=0.045, max_leaf_nodes=15,
        l2_regularization=2.0, min_samples_leaf=25, random_state=31,
    )
    try:
        model = CalibratedClassifierCV(
            estimator=base, method="sigmoid", cv=TimeSeriesSplit(n_splits=3)
        )
        model.fit(X_train, y_train)
        prob = model.predict_proba(X_test)
        model_classes = list(model.classes_)
        class_index = {int(c): i for i, c in enumerate(model_classes)}
        y_onehot = np.zeros((len(y_test), len(CLASSES)), dtype=float)
        p_matrix = np.zeros_like(y_onehot)
        for j, label in enumerate(CLASSES):
            y_onehot[:, j] = (y_test == label).astype(float)
            if label in class_index:
                p_matrix[:, j] = prob[:, class_index[label]]
        brier_model = float(np.mean(np.sum((p_matrix - y_onehot) ** 2, axis=1)) / 2.0)
        priors = np.asarray([(y_train == c).mean() for c in CLASSES], dtype=float)
        brier_baseline = float(np.mean(np.sum((y_onehot - priors[None, :]) ** 2, axis=1)) / 2.0)
        pred = np.asarray(model.predict(X_test), dtype=int)
        accuracy = float(accuracy_score(y_test, pred))
        max_confidence = np.max(p_matrix, axis=1)
        correctness = (pred == y_test).astype(float)
        ece = 0.0
        for lower in np.linspace(0.0, 0.9, 10):
            upper = lower + 0.1
            mask = (max_confidence >= lower) & (max_confidence < upper if upper < 1.0 else max_confidence <= 1.0)
            if np.any(mask):
                ece += float(np.mean(mask)) * abs(float(np.mean(max_confidence[mask])) - float(np.mean(correctness[mask])))
        majority = int(np.argmax(priors))
        majority_accuracy = float(np.mean(y_test == CLASSES[majority]))
        confident_idx = []
        for i, row in enumerate(prob):
            best_class_idx = int(np.argmax(row))
            best_class = int(model_classes[best_class_idx])
            if best_class in (-1, 1) and float(row[best_class_idx]) >= 0.60:
                confident_idx.append(i)
        dir_precision = (float(np.mean(pred[confident_idx] == y_test[confident_idx]))
                         if confident_idx else None)

        result.status = "EVALUATED"
        result.brier_model = round(brier_model, 5)
        result.brier_baseline = round(brier_baseline, 5)
        result.holdout_ece = round(ece, 4)
        result.holdout_accuracy = round(accuracy, 4)
        result.majority_baseline_accuracy = round(majority_accuracy, 4)
        result.directional_samples = len(confident_idx)
        result.directional_precision = round(dir_precision, 4) if dir_precision is not None else None
        result.approved = bool(
            brier_model < brier_baseline * 0.97
            and ece <= 0.12
            and dir_precision is not None
            and len(confident_idx) >= max(30, int(0.15 * len(y_test)))
            and dir_precision >= 0.53
        )
        result.status = "APPROVED" if result.approved else "REJECTED"
        result.message = (
            "Passed chronological holdout gates; not a guarantee of future performance."
            if result.approved else
            "Did not beat conservative holdout gates. Do not use this model for trade plans."
        )
        out = Path(model_dir) if model_dir else ROOT / "trained_models"
        out.mkdir(parents=True, exist_ok=True)
        stem = f"{symbol.upper()}_{horizon_seconds}s"
        if result.approved:
            joblib.dump({"model": model, "features": FEATURES, "classes": CLASSES,
                         "feature_version": FEATURE_VERSION}, out / f"{stem}.joblib")
        else:
            stale = out / f"{stem}.joblib"
            if stale.exists():
                stale.unlink()
        (out / f"{stem}.json").write_text(json.dumps(result.to_dict(), indent=2), encoding="utf-8")
    except Exception as exc:
        result.status = "TRAINING_ERROR"
        result.message = f"{type(exc).__name__}: {exc}"
    return result


class ModelRegistry:
    def __init__(self, model_dir: str | Path | None = None):
        self.model_dir = Path(model_dir) if model_dir else ROOT / "trained_models"
        self.models: dict[tuple[str, int], dict[str, Any]] = {}
        self.status: dict[str, Any] = {}
        self.reload()

    def reload(self) -> None:
        self.models.clear()
        self.status.clear()
        if not self.model_dir.exists():
            return
        try:
            import joblib
        except ImportError:
            return
        for meta_path in self.model_dir.glob("*_*.json"):
            try:
                meta = json.loads(meta_path.read_text(encoding="utf-8"))
                symbol = str(meta["symbol"]).upper()
                horizon = int(meta["horizon_seconds"])
                key_name = f"{symbol}:{horizon}"
                self.status[key_name] = meta
                model_path = self.model_dir / f"{symbol}_{horizon}s.joblib"
                if not meta.get("approved") or not model_path.exists():
                    continue
                package = joblib.load(model_path)
                if (meta.get("feature_version") != FEATURE_VERSION
                        or package.get("feature_version") != FEATURE_VERSION
                        or package.get("features") != FEATURES):
                    self.status[key_name] = {**meta, "runtime_status": "STALE_FEATURE_VERSION"}
                    continue
                self.models[(symbol, horizon)] = package["model"]
            except Exception:
                continue

    def predict(self, snapshot: dict[str, Any]) -> dict[int, dict[str, Any]]:
        symbol = str(snapshot.get("symbol", "")).upper()
        x = np.asarray([_feature_vector(snapshot)], dtype=float)
        output: dict[int, dict[str, Any]] = {}
        for (model_symbol, horizon), model in self.models.items():
            if model_symbol != symbol:
                continue
            try:
                probs = model.predict_proba(x)[0]
                mapping = {int(c): float(p) for c, p in zip(model.classes_, probs)}
                output[horizon] = {
                    "horizon_seconds": horizon,
                    "sell_probability": mapping.get(-1, 0.0),
                    "hold_probability": mapping.get(0, 0.0),
                    "buy_probability": mapping.get(1, 0.0),
                    "model_status": "APPROVED",
                    "holdout_brier": self.status.get(f"{symbol}:{horizon}", {}).get("brier_model"),
                    "holdout_brier_baseline": self.status.get(f"{symbol}:{horizon}", {}).get("brier_baseline"),
                    "holdout_ece": self.status.get(f"{symbol}:{horizon}", {}).get("holdout_ece"),
                    "directional_precision": self.status.get(f"{symbol}:{horizon}", {}).get("directional_precision"),
                }
            except Exception as exc:
                output[horizon] = {"horizon_seconds": horizon, "model_status": "PREDICTION_ERROR", "error": str(exc)}
        return output
