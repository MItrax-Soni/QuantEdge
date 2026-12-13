"""Model wrappers with a uniform fit / predict interface.

Tabular models (baseline, random forest, XGBoost) consume a 2-D feature matrix. Sequence models (LSTM, TCN) consume
windows of the last ``seq_len`` feature rows per instrument. Every wrapper fits its scaler on training data only.
"""

from __future__ import annotations

import copy
import math
from dataclasses import dataclass, field

import numpy as np
from sklearn.ensemble import RandomForestClassifier, RandomForestRegressor
from sklearn.preprocessing import StandardScaler

MODEL_TYPES = ["baseline_mean", "random_forest", "xgboost", "lstm", "tcn"]
SEQUENCE_MODELS = {"lstm", "tcn"}

DEFAULT_HYPERPARAMS: dict[str, dict] = {
    "baseline_mean": {},
    "random_forest": {"n_estimators": 300, "max_depth": 6, "min_samples_leaf": 50, "max_features": 0.5},
    "xgboost": {"n_estimators": 300, "max_depth": 3, "learning_rate": 0.03, "subsample": 0.8, "colsample_bytree": 0.8, "reg_lambda": 1.0},
    "lstm": {"seq_len": 30, "hidden": 32, "layers": 1, "dropout": 0.1, "epochs": 30, "patience": 5, "lr": 1e-3, "batch_size": 256},
    "tcn": {"seq_len": 30, "channels": 32, "kernel": 3, "levels": 4, "dropout": 0.1, "epochs": 30, "patience": 5, "lr": 1e-3, "batch_size": 256},
}


@dataclass
class FitResult:
    model: object
    info: dict = field(default_factory=dict)


class BaselineMean:
    """Historical mean of the training target (return / volatility) or base rate (direction)."""

    def __init__(self, task: str):
        self.task = task
        self.value = 0.0

    def fit(self, X, y, **_):
        self.value = float(np.nanmean(y)) if len(y) else 0.0
        return self

    def predict(self, X):
        return np.full(len(X), self.value)

    def predict_proba(self, X):
        p = np.full(len(X), self.value)
        return np.column_stack([1 - p, p])


class TabularModel:
    def __init__(self, model_type: str, task: str, hp: dict, seed: int):
        self.model_type, self.task, self.hp, self.seed = model_type, task, hp, seed
        self.scaler = StandardScaler()
        self.est = None

    def _make(self):
        hp = self.hp
        if self.model_type == "random_forest":
            cls = RandomForestClassifier if self.task == "classification" else RandomForestRegressor
            return cls(n_estimators=int(hp["n_estimators"]), max_depth=int(hp["max_depth"]), min_samples_leaf=int(hp["min_samples_leaf"]),
                       max_features=hp["max_features"], n_jobs=-1, random_state=self.seed)
        from xgboost import XGBClassifier, XGBRegressor

        common = dict(n_estimators=int(hp["n_estimators"]), max_depth=int(hp["max_depth"]), learning_rate=float(hp["learning_rate"]),
                      subsample=float(hp["subsample"]), colsample_bytree=float(hp["colsample_bytree"]), reg_lambda=float(hp["reg_lambda"]),
                      random_state=self.seed, n_jobs=4, tree_method="hist")
        return XGBClassifier(**common, eval_metric="logloss") if self.task == "classification" else XGBRegressor(**common)

    def fit(self, X, y, **_):
        Xs = self.scaler.fit_transform(X)
        self.est = self._make()
        self.est.fit(Xs, y.astype(int) if self.task == "classification" else y)
        return self

    def predict(self, X):
        return self.est.predict(self.scaler.transform(X))

    def predict_proba(self, X):
        return self.est.predict_proba(self.scaler.transform(X))

    def importance(self, names: list[str]) -> list[dict]:
        imp = getattr(self.est, "feature_importances_", None)
        if imp is None:
            return []
        kind = "impurity_decrease" if self.model_type == "random_forest" else "gain"
        order = np.argsort(imp)[::-1]
        return [{"feature": names[i], "importance": float(imp[i]), "method": kind} for i in order]


# ---------------------------------------------------------------- sequence models (PyTorch)
def _torch():
    import torch
    from torch import nn

    return torch, nn


def _build_net(model_type: str, n_features: int, hp: dict, out_dim: int = 1):
    torch, nn = _torch()

    if model_type == "lstm":

        class LSTMNet(nn.Module):
            def __init__(self):
                super().__init__()
                self.lstm = nn.LSTM(n_features, int(hp["hidden"]), num_layers=int(hp["layers"]), batch_first=True,
                                    dropout=float(hp["dropout"]) if int(hp["layers"]) > 1 else 0.0)
                self.drop = nn.Dropout(float(hp["dropout"]))
                self.head = nn.Linear(int(hp["hidden"]), out_dim)

            def forward(self, x):
                out, _ = self.lstm(x)
                return self.head(self.drop(out[:, -1, :])).squeeze(-1)

        return LSTMNet()

    class CausalBlock(nn.Module):
        def __init__(self, cin, cout, k, d, p):
            super().__init__()
            self.pad = (k - 1) * d
            self.conv1 = nn.Conv1d(cin, cout, k, dilation=d)
            self.conv2 = nn.Conv1d(cout, cout, k, dilation=d)
            self.drop = nn.Dropout(p)
            self.down = nn.Conv1d(cin, cout, 1) if cin != cout else nn.Identity()
            self.act = nn.ReLU()

        def forward(self, x):
            y = self.act(self.conv1(nn.functional.pad(x, (self.pad, 0))))
            y = self.drop(y)
            y = self.act(self.conv2(nn.functional.pad(y, (self.pad, 0))))
            y = self.drop(y)
            return self.act(y + self.down(x))

    class TCNNet(nn.Module):
        def __init__(self):
            super().__init__()
            ch, k = int(hp["channels"]), int(hp["kernel"])
            layers, cin = [], n_features
            for lvl in range(int(hp["levels"])):
                layers.append(CausalBlock(cin, ch, k, 2**lvl, float(hp["dropout"])))
                cin = ch
            self.net = nn.Sequential(*layers)
            self.head = nn.Linear(ch, out_dim)

        def forward(self, x):  # x: (B, T, F)
            y = self.net(x.transpose(1, 2))
            return self.head(y[:, :, -1]).squeeze(-1)

    return TCNNet()


class SequenceModel:
    """LSTM / TCN trained with chronological early stopping on the tail of the training window."""

    def __init__(self, model_type: str, task: str, hp: dict, seed: int):
        self.model_type, self.task, self.hp, self.seed = model_type, task, hp, seed
        self.scaler = StandardScaler()
        self.y_mu, self.y_sd = 0.0, 1.0
        self.net = None
        self.n_features = 0
        self.history: list[dict] = []

    def fit(self, X3, y, **_):
        torch, nn = _torch()
        torch.manual_seed(self.seed)
        np.random.seed(self.seed)
        n, t, f = X3.shape
        self.n_features = f
        self.scaler.fit(X3.reshape(-1, f))
        Xs = self.scaler.transform(X3.reshape(-1, f)).reshape(n, t, f).astype(np.float32)
        yv = y.astype(np.float32)
        if self.task == "regression":
            self.y_mu, self.y_sd = float(np.mean(yv)), float(np.std(yv) or 1.0)
            yv = (yv - self.y_mu) / self.y_sd
        cut = max(int(n * 0.85), 1)  # chronological validation split (samples are time-ordered)
        Xtr, ytr, Xva, yva = Xs[:cut], yv[:cut], Xs[cut:], yv[cut:]
        self.net = _build_net(self.model_type, f, self.hp)
        opt = torch.optim.Adam(self.net.parameters(), lr=float(self.hp["lr"]))
        loss_fn = nn.BCEWithLogitsLoss() if self.task == "classification" else nn.MSELoss()
        bs = int(self.hp["batch_size"])
        g = torch.Generator().manual_seed(self.seed)
        Xtr_t, ytr_t = torch.from_numpy(Xtr), torch.from_numpy(ytr)
        Xva_t, yva_t = torch.from_numpy(Xva), torch.from_numpy(yva)
        best, best_state, bad = math.inf, None, 0
        for epoch in range(int(self.hp["epochs"])):
            self.net.train()
            perm = torch.randperm(len(Xtr_t), generator=g)  # shuffling *within* the training window only
            tot = 0.0
            for i in range(0, len(perm), bs):
                idx = perm[i : i + bs]
                opt.zero_grad()
                loss = loss_fn(self.net(Xtr_t[idx]), ytr_t[idx])
                loss.backward()
                torch.nn.utils.clip_grad_norm_(self.net.parameters(), 1.0)
                opt.step()
                tot += float(loss) * len(idx)
            self.net.eval()
            with torch.no_grad():
                vl = float(loss_fn(self.net(Xva_t), yva_t)) if len(Xva_t) else tot / max(len(perm), 1)
            self.history.append({"epoch": epoch + 1, "train_loss": tot / max(len(perm), 1), "val_loss": vl})
            if vl < best - 1e-6:
                best, best_state, bad = vl, copy.deepcopy(self.net.state_dict()), 0
            else:
                bad += 1
                if bad >= int(self.hp["patience"]):
                    break
        if best_state is not None:
            self.net.load_state_dict(best_state)
        return self

    def _raw(self, X3):
        torch, _ = _torch()
        n, t, f = X3.shape
        Xs = self.scaler.transform(X3.reshape(-1, f)).reshape(n, t, f).astype(np.float32)
        self.net.eval()
        with torch.no_grad():
            return self.net(torch.from_numpy(Xs)).numpy()

    def predict(self, X3):
        raw = self._raw(X3)
        if self.task == "classification":
            return (1 / (1 + np.exp(-raw)) > 0.5).astype(float)
        return raw * self.y_sd + self.y_mu

    def predict_proba(self, X3):
        p = 1 / (1 + np.exp(-self._raw(X3)))
        return np.column_stack([1 - p, p])

    # -- persistence helpers (state dict instead of pickling the module class)
    def __getstate__(self):
        torch, _ = _torch()
        state = self.__dict__.copy()
        state["net"] = {k: v.cpu() for k, v in self.net.state_dict().items()} if self.net is not None else None
        return state

    def __setstate__(self, state):
        sd = state.pop("net")
        self.__dict__.update(state)
        self.net = None
        if sd is not None:
            self.net = _build_net(self.model_type, self.n_features, self.hp)
            self.net.load_state_dict(sd)
            self.net.eval()


def make_model(model_type: str, task: str, hp: dict, seed: int):
    if model_type == "baseline_mean":
        return BaselineMean(task)
    if model_type in {"random_forest", "xgboost"}:
        return TabularModel(model_type, task, hp, seed)
    if model_type in SEQUENCE_MODELS:
        return SequenceModel(model_type, task, hp, seed)
    raise ValueError(f"unknown model type {model_type}")
