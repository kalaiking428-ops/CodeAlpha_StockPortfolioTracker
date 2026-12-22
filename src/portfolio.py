"""Stock price dictionary, valuation arithmetic, and CSV/TXT export helpers."""

from __future__ import annotations

import csv
import io

DEFAULT_STOCK_PRICES: dict[str, float] = {
    "AAPL": 180.0,
    "TSLA": 250.0,
    "GOOGL": 140.0,
    "MSFT": 415.0,
    "AMZN": 185.0,
    "NVDA": 135.0,
    "META": 510.0,
    "NFLX": 680.0,
}


def compute_portfolio_summary(
    holdings: list[dict],
    price_map: dict[str, float],
) -> dict[str, object]:
    """Calculate per-holding valuation, P&L, and allocation percentages."""
    enriched: list[dict] = []
    total_value = 0.0
    total_cost = 0.0

    for h in holdings:
        ticker = str(h["ticker"]).upper()
        qty = float(h["quantity"])
        current_price = float(price_map.get(ticker, h.get("current_price", 0.0)))
        buy_price = float(h.get("avg_buy_price") or current_price)

        market_value = round(qty * current_price, 2)
        cost_basis = round(qty * buy_price, 2)
        pnl = round(market_value - cost_basis, 2)
        pnl_pct = round((pnl / cost_basis) * 100.0, 2) if cost_basis > 0 else 0.0

        total_value += market_value
        total_cost += cost_basis
        enriched.append(
            {
                **h,
                "ticker": ticker,
                "quantity": qty,
                "current_price": current_price,
                "avg_buy_price": buy_price,
                "market_value": market_value,
                "cost_basis": cost_basis,
                "pnl": pnl,
                "pnl_pct": pnl_pct,
            }
        )

    for item in enriched:
        item["allocation_pct"] = round((item["market_value"] / total_value) * 100.0, 2) if total_value > 0 else 0.0

    total_pnl = round(total_value - total_cost, 2)
    total_pnl_pct = round((total_pnl / total_cost) * 100.0, 2) if total_cost > 0 else 0.0

    return {
        "holdings": enriched,
        "total_value": round(total_value, 2),
        "total_cost": round(total_cost, 2),
        "total_pnl": total_pnl,
        "total_pnl_pct": total_pnl_pct,
        "positions": len(enriched),
    }


def render_portfolio_csv(summary: dict[str, object]) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["Ticker", "Quantity", "Avg Buy ($)", "Current Price ($)", "Market Value ($)", "P&L ($)", "Allocation (%)"])
    for row in summary["holdings"]:  # type: ignore[attr-defined]
        writer.writerow(
            [
                row["ticker"],
                row["quantity"],
                f"{row['avg_buy_price']:.2f}",
                f"{row['current_price']:.2f}",
                f"{row['market_value']:.2f}",
                f"{row['pnl']:.2f}",
                f"{row['allocation_pct']:.2f}",
            ]
        )
    writer.writerow([])
    writer.writerow(["TOTAL", "", f"{summary['total_cost']:.2f}", "", f"{summary['total_value']:.2f}", f"{summary['total_pnl']:.2f}", "100.00"])
    return buf.getvalue()


def render_portfolio_txt(summary: dict[str, object], owner: str = "Investor") -> str:
    lines = [
        f"CodeAlpha Stock Portfolio Report — {owner}",
        "=" * 56,
        f"{'Ticker':<8} {'Qty':>8} {'Price':>10} {'Value':>12} {'P&L':>12}",
        "-" * 56,
    ]
    for row in summary["holdings"]:  # type: ignore[attr-defined]
        lines.append(
            f"{row['ticker']:<8} {row['quantity']:>8.2f} "
            f"${row['current_price']:>9.2f} ${row['market_value']:>11.2f} ${row['pnl']:>11.2f}"
        )
    lines.extend(
        [
            "-" * 56,
            f"Total Cost Basis : ${summary['total_cost']:,.2f}",
            f"Total Investment : ${summary['total_value']:,.2f}",
            f"Net Unrealized   : ${summary['total_pnl']:,.2f} ({summary['total_pnl_pct']}%)",
        ]
    )
    return "\n".join(lines) + "\n"
