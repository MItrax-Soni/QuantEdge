"""API integration: auth, ownership, data provenance, strategy → backtest persistence and reproducibility."""

from datetime import date, timedelta

from tests.conftest import FAKE, days_ago, register

API = "/api/v1"


def test_health(client):
    assert client.get(f"{API}/health").json()["database"] == "ok"
    providers = client.get(f"{API}/health/data-providers").json()
    assert any(p["provider"] == "yfinance" for p in providers)


def test_auth_flow_and_errors(client):
    h = register(client)
    me = client.get(f"{API}/auth/me", headers=h).json()
    assert me["email"] == "alice@example.com"
    client.cookies.clear()
    assert client.get(f"{API}/auth/me").status_code == 401
    dup = client.post(f"{API}/auth/register", json={"email": "alice@example.com", "password": "password-123", "display_name": "x"})
    assert dup.status_code == 409 and dup.json()["error"]["code"] == "conflict"
    bad = client.post(f"{API}/auth/login", json={"email": "alice@example.com", "password": "wrong-pass"})
    assert bad.status_code == 401
    ok = client.post(f"{API}/auth/login", json={"email": "alice@example.com", "password": "password-123"})
    assert ok.status_code == 200 and ok.cookies.get("qe_session")
    short = client.post(f"{API}/auth/register", json={"email": "b@example.com", "password": "short", "display_name": "b"})
    assert short.status_code == 422 and short.json()["error"]["code"] == "validation_failed"


def test_history_has_provenance_and_validation(client, us_universe):
    h = register(client)
    a = us_universe["a"]
    r = client.get(f"{API}/instruments/{a.id}/history", headers=h, params={"start": str(days_ago(120))})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["freshness"]["provider"] == "fake"
    assert body["freshness"]["is_stale"] is False
    assert body["bars"] and all(b["high"] >= max(b["open"], b["close"]) for b in body["bars"])
    ind = client.get(f"{API}/instruments/{a.id}/indicators", headers=h, params={"names": "sma:20,rsi:14,macd"}).json()
    assert {i["key"] for i in ind["indicators"]} == {"sma_20", "rsi_14", "macd_12_26_9"}


def test_provider_outage_without_cache_is_reported(client, us_universe):
    h = register(client)
    FAKE.fail_symbols.add("BBB")
    r = client.get(f"{API}/instruments/{us_universe['b'].id}/history", headers=h)
    assert r.status_code == 502
    assert r.json()["error"]["code"] == "provider_error"
    assert "simulated outage" in r.json()["error"]["details"]["provider_error"]
    health = {p["provider"]: p for p in client.get(f"{API}/health/data-providers").json()}
    assert health["fake"]["status"] in {"degraded", "down"} and health["fake"]["consecutive_failures"] >= 1


def test_watchlist_crud(client, us_universe):
    h = register(client)
    wls = client.get(f"{API}/watchlists", headers=h).json()
    assert wls[0]["name"] == "My Watchlist"
    wid = wls[0]["id"]
    assert client.post(f"{API}/watchlists/{wid}/items", headers=h, json={"instrument_id": us_universe["a"].id}).status_code == 201
    assert client.post(f"{API}/watchlists/{wid}/items", headers=h, json={"instrument_id": us_universe["a"].id}).status_code == 409
    assert client.delete(f"{API}/watchlists/{wid}/items/{us_universe['a'].id}", headers=h).status_code == 204


def _strategy(client, h, name="SMA"):
    r = client.post(f"{API}/strategies", headers=h, json={"name": name, "strategy_type": "sma_crossover", "config": {"params": {"fast": 10, "slow": 30}}})
    assert r.status_code == 201, r.text
    return r.json()


def test_strategy_versioning(client):
    h = register(client)
    s = _strategy(client, h)
    assert s["version"] == 1
    u = client.put(f"{API}/strategies/{s['id']}", headers=h, json={"config": {"params": {"fast": 5, "slow": 30}}}).json()
    assert u["version"] == 2
    same = client.put(f"{API}/strategies/{s['id']}", headers=h, json={"config": {"params": {"fast": 5, "slow": 30}}}).json()
    assert same["version"] == 2  # unchanged config does not create a version
    detail = client.get(f"{API}/strategies/{s['id']}", headers=h).json()
    assert [v["version"] for v in detail["versions"]] == [2, 1]
    bad = client.post(f"{API}/strategies", headers=h, json={"name": "bad", "strategy_type": "sma_crossover", "config": {"params": {"fast": 40, "slow": 20}}})
    assert bad.status_code == 422
    clone = client.post(f"{API}/strategies/{s['id']}/clone", headers=h).json()
    assert clone["name"] == "SMA (copy)"


def _run(client, h, sid, inst_ids, bench_id=None):
    body = {"strategy_id": sid, "instrument_ids": inst_ids, "start_date": str(date.today() - timedelta(days=900)),
            "end_date": str(date.today() - timedelta(days=5)), "initial_capital": 100000, "fee_bps": 5, "slippage_bps": 5}
    if bench_id:
        body["benchmark_instrument_id"] = bench_id
    r = client.post(f"{API}/backtests/run", headers=h, json=body)
    assert r.status_code == 202, r.text
    return r.json()


def test_backtest_end_to_end_persisted_and_reproducible(client, us_universe):
    h = register(client)
    s = _strategy(client, h)
    acc = _run(client, h, s["id"], [us_universe["a"].id, us_universe["b"].id], us_universe["bench"].id)
    run = client.get(f"{API}/backtests/{acc['entity_id']}", headers=h).json()
    assert run["status"] == "succeeded", run["error"]
    m = run["metrics"]
    for k in ("cagr", "sharpe", "sortino", "max_drawdown", "win_rate", "turnover_annualized", "trade_count"):
        assert k in m
    assert run["benchmark_metrics"]["symbol"] == "SPX"
    assert "next session's open" in run["assumptions"]["execution"]
    trades = client.get(f"{API}/backtests/{run['id']}/trades", headers=h, params={"limit": 500}).json()
    assert len(trades) == m["trade_count"]
    assert all(t["executed_date"] > t["signal_date"] for t in trades)
    curve = client.get(f"{API}/backtests/{run['id']}/equity-curve", headers=h).json()
    assert curve["points"][-1]["equity"] == round(m["final_equity"], 4)
    csv = client.get(f"{API}/backtests/{run['id']}/export.csv", headers=h)
    assert csv.status_code == 200 and csv.text.startswith("run_id,symbol")
    # Reproducibility: same inputs and data → identical metrics and data fingerprints.
    acc2 = _run(client, h, s["id"], [us_universe["a"].id, us_universe["b"].id], us_universe["bench"].id)
    run2 = client.get(f"{API}/backtests/{acc2['entity_id']}", headers=h).json()
    assert run2["metrics"] == run["metrics"]
    assert [i["sha256"] for i in run2["data_reference"]["instruments"]] == [i["sha256"] for i in run["data_reference"]["instruments"]]


def test_backtest_validation_rules(client, db, us_universe):
    from tests.conftest import make_instrument

    h = register(client)
    s = _strategy(client, h)
    inr = make_instrument(db, "RRR", exchange="NSE", country="IN", currency="INR", provider_symbol="RRR.NS")
    r = client.post(f"{API}/backtests/run", headers=h, json={"strategy_id": s["id"], "instrument_ids": [us_universe["a"].id, inr.id],
                                                             "start_date": "2022-01-01", "end_date": "2023-01-01", "initial_capital": 1000})
    assert r.status_code == 422 and "currency" in r.json()["error"]["message"].lower()
    r = client.post(f"{API}/backtests/run", headers=h, json={"strategy_id": s["id"], "instrument_ids": [us_universe["bench"].id],
                                                             "start_date": "2022-01-01", "end_date": "2023-01-01", "initial_capital": 1000})
    assert r.status_code == 422


def test_ownership_isolation(client, us_universe):
    alice = register(client, "alice@example.com")
    bob = register(client, "bob@example.com")
    s = _strategy(client, alice)
    acc = _run(client, alice, s["id"], [us_universe["a"].id])
    assert client.get(f"{API}/strategies/{s['id']}", headers=bob).status_code == 404
    assert client.get(f"{API}/backtests/{acc['entity_id']}", headers=bob).status_code == 404
    assert client.get(f"{API}/backtests/{acc['entity_id']}/trades", headers=bob).status_code == 404
    assert client.post(f"{API}/backtests/run", headers=bob, json={"strategy_id": s["id"], "instrument_ids": [us_universe["a"].id],
                                                                 "start_date": "2022-01-01", "end_date": "2023-01-01", "initial_capital": 1}).status_code == 404
    assert client.get(f"{API}/jobs/{acc['job_id']}", headers=bob).status_code == 404
    acct = client.post(f"{API}/paper/accounts", headers=alice, json={"name": "A", "base_currency": "USD", "initial_capital": 1000}).json()
    assert client.get(f"{API}/paper/accounts/{acct['id']}", headers=bob).status_code == 404
    assert client.post(f"{API}/paper/orders", headers=bob, json={"account_id": acct["id"], "instrument_id": us_universe["a"].id,
                                                                "side": "BUY", "quantity": 1}).status_code == 404
    wl = client.get(f"{API}/watchlists", headers=alice).json()[0]
    assert client.delete(f"{API}/watchlists/{wl['id']}", headers=bob).status_code == 404


def test_paper_api_flow(client, us_universe):
    h = register(client)
    acct = client.post(f"{API}/paper/accounts", headers=h, json={"name": "Sim", "base_currency": "USD", "initial_capital": 50000}).json()
    assert acct["simulation"] is True and "SIMULATION" in acct["notice"]
    o = client.post(f"{API}/paper/orders", headers=h, json={"account_id": acct["id"], "instrument_id": us_universe["a"].id, "side": "BUY",
                                                            "order_type": "LIMIT", "quantity": 3, "limit_price": 1.0}).json()
    assert o["status"] == "PENDING"
    assert client.delete(f"{API}/paper/orders/{o['id']}", headers=h).json()["status"] == "CANCELLED"
    rec = client.get(f"{API}/paper/accounts/{acct['id']}/reconcile", headers=h).json()
    assert rec["ok"]
    assert client.post(f"{API}/paper/accounts/{acct['id']}/reset", headers=h, json={"confirm_name": "nope"}).status_code == 422


def test_optimizer_and_risk_api(client, us_universe):
    h = register(client)
    ids = [us_universe[k].id for k in ("a", "b", "c")]
    r = client.post(f"{API}/portfolios/optimize", headers=h, json={"instrument_ids": ids, "objective": "max_sharpe", "max_weight": 0.5,
                                                                   "bootstrap_draws": 10, "frontier_points": 5})
    assert r.status_code == 200, r.text
    w = [a["weight"] for a in r.json()["assets"]]
    assert abs(sum(w) - 1) < 1e-6 and max(w) <= 0.5 + 1e-6 and min(w) >= -1e-9
    inf = client.post(f"{API}/portfolios/optimize", headers=h, json={"instrument_ids": ids, "max_weight": 0.2})
    assert inf.status_code == 422 and "infeasible" in inf.json()["error"]["message"].lower()
    risk = client.post(f"{API}/risk/analyze", headers=h, json={"weights": {str(ids[0]): 0.6, str(ids[1]): 0.4}})
    assert risk.status_code == 200, risk.text
    body = risk.json()
    assert body["var"]["historical"] > 0 and body["cvar"]["historical"] >= body["var"]["historical"]
    assert "not the maximum" in body["assumptions"]["var_note"]
    p = client.post(f"{API}/portfolios", headers=h, json={"name": "P", "base_currency": "USD",
                                                          "positions": [{"instrument_id": ids[0], "quantity": 10}, {"instrument_id": ids[1], "quantity": 5}]}).json()
    alloc = client.get(f"{API}/portfolios/{p['id']}/allocation", headers=h).json()
    assert abs(sum(x["weight"] for x in alloc["positions"]) - 1) < 1e-9
    pr = client.get(f"{API}/portfolios/{p['id']}/risk", headers=h).json()
    assert pr["portfolio_value"] > 0 and pr["var"]["historical_amount"] > 0


def test_rate_limit_on_expensive_endpoint(client, us_universe, monkeypatch):
    from app.core.config import get_settings

    h = register(client)
    monkeypatch.setattr(get_settings(), "expensive_rate_limit_per_minute", 2)
    for _ in range(2):
        client.post(f"{API}/markets/refresh", headers=h, params={"market": "US", "indices_only": True})
    r = client.post(f"{API}/markets/refresh", headers=h, params={"market": "US", "indices_only": True})
    assert r.status_code == 429


def test_universe_and_instrument_batch(client, us_universe):
    h = register(client)
    r = client.get("/api/v1/markets/universe", params={"market": "US", "asset_type": "equity"}, headers=h)
    assert r.status_code == 200, r.text
    symbols = {row["instrument"]["symbol"] for row in r.json()}
    assert {"AAA", "BBB", "CCC"} <= symbols and "SPX" not in symbols
    assert all("snapshot" in row for row in r.json())

    ids = f"{us_universe['a'].id},{us_universe['bench'].id}"
    r = client.get("/api/v1/instruments/batch", params={"ids": ids}, headers=h)
    assert r.status_code == 200, r.text
    assert sorted(i["symbol"] for i in r.json()) == ["AAA", "SPX"]
    # Malformed id lists are rejected, and the route is not shadowed by /instruments/{id}.
    assert client.get("/api/v1/instruments/batch", params={"ids": "1;DROP"}, headers=h).status_code == 422
    client.cookies.clear()  # registration set a session cookie on the test client
    assert client.get("/api/v1/markets/universe").status_code == 401
