"""Dataset construction, purged walk-forward evaluation, final fit and inference.

Leakage controls
----------------
* Features are trailing (``features.builder``); targets are forward-looking and only used as labels.
* Splits are chronological on the pooled session dates — never shuffled.
* Expanding-window walk-forward: fold k trains on dates strictly before its test block *minus a purge gap of
  ``horizon`` sessions*, so no training label's forward window overlaps the test period.
* Scalers / transforms are fitted inside each model on training rows only.
* Deep models early-stop on the chronological tail (last 15%) of each training window, never on test data.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd
from sklearn.metrics import brier_score_loss, f1_score, log_loss, precision_score, recall_score, roc_auc_score

from app.features.builder import FEATURES, build_features, build_targets
from app.forecasting.models import SEQUENCE_MODELS, make_model

WARMUP_ROWS = 130  # longest feature lookback (mom_120) + margin
MIN_TEST_ROWS = 20


@dataclass
class Dataset:
    X: np.ndarray  # (n, F)
    X_seq: np.ndarray | None  # (n, L, F)
    y: np.ndarray
    dates: np.ndarray  # datetime64[ns]
    inst: np.ndarray
    trailing_vol: np.ndarray
    ewma_vol: np.ndarray
    regime_up: np.ndarray  # benchmark 60-session trend at t (known at t)


def task_for(target: str) -> str:
    return "classification" if target == "direction" else "regression"


def _clean_features(f: pd.DataFrame) -> pd.DataFrame:
    f = f.iloc[WARMUP_ROWS:].copy()
    f["volume_z"] = f["volume_z"].fillna(0.0)  # zero / missing volume (common for indices) → neutral
    return f


def build_dataset(
    frames: dict[int, pd.DataFrame], bench_close: pd.Series | None, target: str, horizon: int, ppy: float, seq_len: int | None
) -> tuple[Dataset, dict[int, tuple[np.ndarray, np.ndarray | None, pd.Timestamp]]]:
    """Returns the labelled dataset and, per instrument, the latest feature row/sequence for live inference."""
    Xs, Ss, ys, ds, ins, tv, ev, rg = [], [], [], [], [], [], [], []
    latest: dict[int, tuple[np.ndarray, np.ndarray | None, pd.Timestamp]] = {}
    if bench_close is not None and len(bench_close):
        b = np.log(bench_close / bench_close.shift(1)).rolling(60, min_periods=60).sum()
    else:
        b = None
    for iid, bars in frames.items():
        feats = _clean_features(build_features(bars, bench_close))
        tg = build_targets(bars, horizon, ppy).reindex(feats.index)
        valid_feat = feats.notna().all(axis=1).to_numpy()
        F = feats.to_numpy(dtype=np.float64)
        n = len(feats)
        seq = None
        seq_ok = np.ones(n, dtype=bool)
        if seq_len:
            seq = np.full((n, seq_len, F.shape[1]), np.nan)
            for t in range(n):
                lo = t - seq_len + 1
                if lo < 0:
                    seq_ok[t] = False
                    continue
                window = F[lo : t + 1]
                if np.isnan(window).any():
                    seq_ok[t] = False
                    continue
                seq[t] = window
        y = tg[target].to_numpy(dtype=np.float64)
        ok_x = valid_feat & seq_ok
        if ok_x.any():
            last = int(np.where(ok_x)[0][-1])
            latest[iid] = (F[last], seq[last] if seq is not None else None, feats.index[last])
        ok = ok_x & np.isfinite(y)
        if target == "volatility":
            ok &= np.isfinite(tg["trailing_vol"].to_numpy())
        idx = np.where(ok)[0]
        Xs.append(F[idx])
        if seq is not None:
            Ss.append(seq[idx])
        ys.append(y[idx])
        ds.append(feats.index.to_numpy()[idx])
        ins.append(np.full(len(idx), iid))
        tv.append(tg["trailing_vol"].to_numpy()[idx])
        ev.append(tg["ewma_vol"].to_numpy()[idx])
        if b is not None:
            rg.append((b.reindex(b.index.union(feats.index)).ffill().reindex(feats.index).to_numpy()[idx] > 0))
        else:
            rg.append(np.ones(len(idx), dtype=bool))
    order = np.argsort(np.concatenate(ds), kind="stable")
    cat = lambda parts: np.concatenate(parts)[order]  # noqa: E731
    ds_ = Dataset(
        X=cat(Xs),
        X_seq=cat(Ss) if seq_len else None,
        y=cat(ys),
        dates=cat(ds),
        inst=cat(ins),
        trailing_vol=cat(tv),
        ewma_vol=cat(ev),
        regime_up=cat(rg),
    )
    return ds_, latest


def walk_forward_splits(dates: np.ndarray, n_folds: int, horizon: int, min_train_frac: float = 0.5) -> list[dict]:
    u = np.unique(dates)
    if len(u) < 200:
        raise ValueError(f"Not enough history for walk-forward evaluation ({len(u)} labelled sessions, need >= 200)")
    start = int(len(u) * min_train_frac)
    blocks = np.array_split(u[start:], n_folds)
    folds = []
    for k, blk in enumerate(blocks):
        if len(blk) < MIN_TEST_ROWS:
            continue
        test_start = blk[0]
        train_dates = u[u < test_start]
        if len(train_dates) <= horizon + 50:
            continue
        train_end = train_dates[-(horizon + 1)]  # purge: drop the last `horizon` sessions before the test block
        folds.append(
            {
                "fold": k + 1,
                "train_idx": np.where(dates <= train_end)[0],
                "test_idx": np.where((dates >= blk[0]) & (dates <= blk[-1]))[0],
                "train_start": str(pd.Timestamp(u[0]).date()),
                "train_end": str(pd.Timestamp(train_end).date()),
                "test_start": str(pd.Timestamp(blk[0]).date()),
                "test_end": str(pd.Timestamp(blk[-1]).date()),
                "purge_sessions": horizon,
            }
        )
    if not folds:
        raise ValueError("Could not form any walk-forward fold with the requested settings")
    return folds


# ---------------------------------------------------------------- metrics
def regression_metrics(y: np.ndarray, p: np.ndarray, directional: bool) -> dict:
    err = p - y
    out = {"n": int(len(y)), "mae": float(np.mean(np.abs(err))), "rmse": float(np.sqrt(np.mean(err**2)))}
    if len(y) > 2 and np.std(p) > 0 and np.std(y) > 0:
        out["correlation"] = float(np.corrcoef(p, y)[0, 1])
    if directional:
        nz = y != 0
        out["directional_accuracy"] = float(np.mean(np.sign(p[nz]) == np.sign(y[nz]))) if nz.any() else None
    return out


def classification_metrics(y: np.ndarray, prob: np.ndarray) -> dict:
    yi = y.astype(int)
    pred = (prob >= 0.5).astype(int)
    out = {
        "n": int(len(y)),
        "accuracy": float(np.mean(pred == yi)),
        "precision": float(precision_score(yi, pred, zero_division=0)),
        "recall": float(recall_score(yi, pred, zero_division=0)),
        "f1": float(f1_score(yi, pred, zero_division=0)),
        "brier": float(brier_score_loss(yi, np.clip(prob, 0, 1))),
        "log_loss": float(log_loss(yi, np.clip(prob, 1e-6, 1 - 1e-6), labels=[0, 1])),
        "base_rate_up": float(np.mean(yi)),
    }
    out["roc_auc"] = float(roc_auc_score(yi, prob)) if len(np.unique(yi)) == 2 and np.std(prob) > 0 else None
    return out


def calibration_table(y: np.ndarray, prob: np.ndarray, bins: int = 10) -> list[dict]:
    edges = np.linspace(0, 1, bins + 1)
    out = []
    for lo, hi in zip(edges[:-1], edges[1:], strict=True):
        m = (prob >= lo) & (prob < hi if hi < 1 else prob <= hi)
        if m.sum() >= 5:
            out.append({"bin": f"{lo:.1f}-{hi:.1f}", "mean_predicted": float(prob[m].mean()), "observed_frequency": float(y[m].mean()), "count": int(m.sum())})
    return out


def _predict(model, X, task):
    if task == "classification":
        return model.predict_proba(X)[:, 1]
    return model.predict(X)


def evaluate(ds: Dataset, model_type: str, target: str, horizon: int, hp: dict, seed: int, n_folds: int, progress=None) -> dict:
    task = task_for(target)
    X = ds.X_seq if model_type in SEQUENCE_MODELS else ds.X
    folds = walk_forward_splits(ds.dates, n_folds, horizon)
    oos_pred, oos_y, oos_idx = [], [], []
    base = {"zero": [], "historical_mean": [], "base_rate": [], "trailing_vol": [], "ewma_vol": []}
    fold_out = []
    last_model = None
    for k, fd in enumerate(folds):
        tr, te = fd["train_idx"], fd["test_idx"]
        model = make_model(model_type, task, hp, seed)
        model.fit(X[tr], ds.y[tr])
        p = _predict(model, X[te], task)
        y = ds.y[te]
        oos_pred.append(p)
        oos_y.append(y)
        oos_idx.append(te)
        train_mean = float(np.mean(ds.y[tr]))
        if target == "return":
            base["zero"].append(np.zeros(len(te)))
            base["historical_mean"].append(np.full(len(te), train_mean))
            m = regression_metrics(y, p, directional=True)
        elif target == "direction":
            base["base_rate"].append(np.full(len(te), train_mean))
            m = classification_metrics(y, p)
        else:
            base["trailing_vol"].append(ds.trailing_vol[te])
            base["ewma_vol"].append(ds.ewma_vol[te])
            m = regression_metrics(y, p, directional=False)
        fold_out.append({k2: v for k2, v in fd.items() if not k2.endswith("_idx")} | {"train_rows": int(len(tr)), "test_rows": int(len(te)), "metrics": m})
        if hasattr(model, "history"):
            fold_out[-1]["training_curve"] = model.history[-40:]
        last_model, last_te = model, te
        if progress:
            progress(0.15 + 0.6 * (k + 1) / len(folds), f"Walk-forward fold {k + 1}/{len(folds)}")

    P, Y, I = np.concatenate(oos_pred), np.concatenate(oos_y), np.concatenate(oos_idx)
    result: dict = {"folds": fold_out, "n_folds": len(fold_out), "task": task, "oos_rows": int(len(Y))}
    if target == "return":
        result["model"] = regression_metrics(Y, P, True)
        result["baselines"] = {
            "zero_return": regression_metrics(Y, np.concatenate(base["zero"]), True),
            "historical_mean": regression_metrics(Y, np.concatenate(base["historical_mean"]), True),
        }
        always_up = float(np.mean(Y[Y != 0] > 0)) if (Y != 0).any() else None
        result["baselines"]["zero_return"]["directional_accuracy"] = None
        result["baselines"]["always_up_directional_accuracy"] = always_up
    elif target == "direction":
        result["model"] = classification_metrics(Y, P)
        result["baselines"] = {"base_rate": classification_metrics(Y, np.concatenate(base["base_rate"]))}
        result["calibration"] = calibration_table(Y, P)
    else:
        result["model"] = regression_metrics(Y, P, False)
        result["baselines"] = {
            "trailing_realized_vol": regression_metrics(Y, np.concatenate(base["trailing_vol"]), False),
            "ewma_vol_riskmetrics": regression_metrics(Y, np.concatenate(base["ewma_vol"]), False),
        }

    # Breakdown by instrument and by benchmark regime (only where sample size permits).
    by_inst, by_regime = {}, {}
    for iid in np.unique(ds.inst[I]):
        m = ds.inst[I] == iid
        if m.sum() >= 50:
            by_inst[str(int(iid))] = classification_metrics(Y[m], P[m]) if task == "classification" else regression_metrics(Y[m], P[m], target == "return")
    for label, flag in (("benchmark_uptrend", True), ("benchmark_downtrend", False)):
        m = ds.regime_up[I] == flag
        if m.sum() >= 50:
            by_regime[label] = classification_metrics(Y[m], P[m]) if task == "classification" else regression_metrics(Y[m], P[m], target == "return")
    result["by_instrument"] = by_inst
    result["by_regime"] = by_regime

    # Residual quantiles for empirical prediction intervals (regression targets).
    if task == "regression":
        resid = Y - P
        result["residual_quantiles"] = {"q05": float(np.quantile(resid, 0.05)), "q95": float(np.quantile(resid, 0.95)), "level": 0.90}

    # Sample of OOS predictions vs outcomes (most recent 400) for charts.
    tail = np.argsort(ds.dates[I])[-400:]
    result["oos_sample"] = [
        {"date": str(pd.Timestamp(ds.dates[I][j]).date()), "instrument_id": int(ds.inst[I][j]), "predicted": float(P[j]), "actual": float(Y[j])}
        for j in tail
    ]
    result["permutation_importance"] = permutation_importance(last_model, X[last_te], ds.y[last_te], task, seed)
    result["promotion"] = promotion_decision(target, result)
    return result


def permutation_importance(model, X, y, task: str, seed: int) -> list[dict]:
    if model is None or len(y) < 30:
        return []
    rng = np.random.default_rng(seed)
    base_p = _predict(model, X, task)

    def score(p):
        if task == "classification":
            return float(brier_score_loss(y.astype(int), np.clip(p, 0, 1)))
        return float(np.sqrt(np.mean((p - y) ** 2)))

    base = score(base_p)
    out = []
    for j, name in enumerate(FEATURES):
        Xp = X.copy()
        perm = rng.permutation(len(Xp))
        if Xp.ndim == 3:
            Xp[:, :, j] = Xp[perm, :, j]
        else:
            Xp[:, j] = Xp[perm, j]
        out.append({"feature": name, "importance": score(_predict(model, Xp, task)) - base, "method": "permutation (last fold, error increase)"})
    return sorted(out, key=lambda d: d["importance"], reverse=True)


def promotion_decision(target: str, r: dict) -> dict:
    """Documented promotion criteria (docs/model-evaluation.md). Models that fail are recorded, not promoted."""
    m, b = r["model"], r["baselines"]
    checks = []
    if r["n_folds"] < 3:
        checks.append(("at least 3 walk-forward folds", False))
    else:
        checks.append(("at least 3 walk-forward folds", True))
    if target == "return":
        checks.append(("OOS RMSE below zero-return baseline", m["rmse"] < b["zero_return"]["rmse"]))
        au = b.get("always_up_directional_accuracy") or 0.5
        da = m.get("directional_accuracy") or 0
        checks.append((f"directional accuracy above max(0.5, always-up {au:.3f})", da > max(0.5, au)))
    elif target == "direction":
        auc = m.get("roc_auc") or 0
        checks.append(("OOS ROC-AUC >= 0.52", auc >= 0.52))
        checks.append(("Brier score below base-rate baseline", m["brier"] < b["base_rate"]["brier"]))
    else:
        checks.append(("OOS RMSE below trailing realized-vol baseline", m["rmse"] < b["trailing_realized_vol"]["rmse"]))
        checks.append(("OOS RMSE below EWMA (RiskMetrics) baseline", m["rmse"] < b["ewma_vol_riskmetrics"]["rmse"]))
    passed = all(ok for _, ok in checks)
    return {"promoted": passed, "checks": [{"criterion": c, "passed": bool(ok)} for c, ok in checks]}
