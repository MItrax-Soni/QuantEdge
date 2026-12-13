"""Feature causality, purged walk-forward splits, model training → artifact → inference."""

import numpy as np
import pandas as pd
import pytest

from app.features.builder import build_features, build_targets
from app.forecasting.pipeline import walk_forward_splits
from app.market_data import service as md
from tests.conftest import register

API = "/api/v1"


def _bars(db, inst):
    md.ensure_history(db, inst)
    return md.load_bars(db, inst.id)


def test_features_are_point_in_time(db, us_universe):
    bars = _bars(db, us_universe["a"])
    bench = _bars(db, us_universe["bench"])["adj_close"]
    full = build_features(bars, bench)
    cut = bars.index[-300]
    part = build_features(bars.loc[:cut], bench.loc[:cut])
    pd.testing.assert_frame_equal(full.loc[:cut], part, check_freq=False)


def test_targets_look_forward_exactly_horizon(db, us_universe):
    bars = _bars(db, us_universe["a"])
    t = build_targets(bars, 5, 252)
    c = bars["adj_close"]
    i = 100
    assert t["return"].iloc[i] == pytest.approx(np.log(c.iloc[i + 5] / c.iloc[i]))
    assert t["return"].iloc[-5:].isna().all()
    lr = np.log(c / c.shift(1))
    assert t["volatility"].iloc[i] == pytest.approx(lr.iloc[i + 1 : i + 6].std(ddof=1) * np.sqrt(252))


def test_walk_forward_purge_prevents_label_overlap():
    dates = np.array(pd.bdate_range("2015-01-01", periods=1000).to_numpy())
    h = 20
    folds = walk_forward_splits(dates, 4, h)
    u = np.unique(dates)
    for f in folds:
        last_train = dates[f["train_idx"]].max()
        first_test = dates[f["test_idx"]].min()
        assert last_train < first_test
        gap = np.searchsorted(u, first_test) - np.searchsorted(u, last_train)
        assert gap > h  # label window of the last training row ends before the test block


def _train(client, h, ids, model_type, target="return", horizon=5, **extra):
    body = {"model_type": model_type, "target": target, "horizon": horizon, "instrument_ids": ids, "n_folds": 3, **extra}
    r = client.post(f"{API}/models/train", headers=h, json=body)
    assert r.status_code == 202, r.text
    m = client.get(f"{API}/models/{r.json()['entity_id']}", headers=h).json()
    assert m["status"] == "ready", m["error"]
    return m


@pytest.mark.parametrize("model_type", ["baseline_mean", "random_forest", "xgboost"])
def test_train_evaluate_predict_tabular(client, us_universe, model_type):
    h = register(client)
    m = _train(client, h, [us_universe["a"].id, us_universe["b"].id], model_type,
               hyperparams={"n_estimators": 40} if model_type != "baseline_mean" else None)
    metrics = client.get(f"{API}/models/{m['id']}/metrics", headers=h).json()
    met = metrics["metrics"]
    assert met["n_folds"] == 3 and "zero_return" in met["baselines"]
    assert all(f["train_end"] < f["test_start"] for f in met["folds"])
    assert "promoted" in met["promotion"]
    assert m["is_promoted"] == met["promotion"]["promoted"]
    p = client.post(f"{API}/models/{m['id']}/predict", headers=h, json={"instrument_id": us_universe["a"].id})
    assert p.status_code == 200, p.text
    pred = p.json()
    assert pred["predicted_return"] is not None and pred["interval_low"] < pred["interval_high"]
    assert "artifact_path" not in m  # private storage path never exposed


def test_direction_classifier_metrics(client, us_universe):
    h = register(client)
    m = _train(client, h, [us_universe["a"].id], "random_forest", target="direction", hyperparams={"n_estimators": 30})
    met = client.get(f"{API}/models/{m['id']}/metrics", headers=h).json()["metrics"]
    for k in ("precision", "recall", "f1", "roc_auc", "brier"):
        assert k in met["model"]
    pred = client.post(f"{API}/models/{m['id']}/predict", headers=h, json={"instrument_id": us_universe["a"].id}).json()
    assert 0 <= pred["probability_up"] <= 1


@pytest.mark.parametrize("model_type", ["lstm", "tcn"])
def test_sequence_models_train_and_predict(client, us_universe, model_type):
    h = register(client)
    m = _train(client, h, [us_universe["a"].id], model_type, target="volatility", horizon=20,
               hyperparams={"epochs": 2, "seq_len": 10})
    met = client.get(f"{API}/models/{m['id']}/metrics", headers=h).json()["metrics"]
    assert "trailing_realized_vol" in met["baselines"]
    pred = client.post(f"{API}/models/{m['id']}/predict", headers=h, json={"instrument_id": us_universe["a"].id}).json()
    assert pred["predicted_volatility"] >= 0


def test_train_validation(client, us_universe):
    h = register(client)
    r = client.post(f"{API}/models/train", headers=h, json={"model_type": "xgboost", "target": "volatility", "horizon": 1,
                                                            "instrument_ids": [us_universe["a"].id]})
    assert r.status_code == 422
