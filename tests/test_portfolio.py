"""Unit and FastAPI integration tests for CodeAlpha Python Task 2: Stock Portfolio Tracker."""

from fastapi.testclient import TestClient

from src.portfolio import DEFAULT_STOCK_PRICES, compute_portfolio_summary, render_portfolio_csv
from web.server import app


def test_portfolio_valuation_and_csv() -> None:
    holdings = [
        {"ticker": "AAPL", "quantity": 2, "avg_buy_price": 170.0},
        {"ticker": "TSLA", "quantity": 1, "avg_buy_price": 250.0},
    ]
    summary = compute_portfolio_summary(holdings, DEFAULT_STOCK_PRICES)
    assert summary["total_value"] == 610.0
    assert summary["total_cost"] == 590.0
    assert summary["total_pnl"] == 20.0
    csv_text = render_portfolio_csv(summary)
    assert "AAPL" in csv_text and "610.00" in csv_text


def test_webapp_user_and_admin_flows(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("STOCK_DB_PATH", str(tmp_path / "test_stock.db"))
    monkeypatch.setenv("STOCK_SECRET_KEY", "test-stock-secret")

    with TestClient(app) as client:
        assert client.get("/api/portfolio").status_code == 401
        assert client.get("/api/admin/overview").status_code == 401

        assert client.post("/api/auth/login", json={"username": "user", "password": "User@123"}).status_code == 200
        assert client.get("/api/admin/overview").status_code == 403

        add_res = client.post("/api/portfolio/holdings", json={"ticker": "NVDA", "quantity": 4, "avg_buy_price": 120.0})
        assert add_res.status_code == 200
        assert any(h["ticker"] == "NVDA" for h in add_res.json()["summary"]["holdings"])
        assert client.get("/api/portfolio/export?fmt=csv").status_code == 200

        client.post("/api/auth/logout")
        assert client.post("/api/auth/login", json={"username": "admin", "password": "Admin@123"}).status_code == 200
        assert client.patch("/api/admin/tickers/NVDA", json={"current_price": 150.0}).status_code == 200
        assert client.get("/api/admin/overview").status_code == 200
