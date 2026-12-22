"""Console Stock Portfolio Tracker (CodeAlpha Python Task 2 Simplified Scope)."""

from pathlib import Path

from src.portfolio import DEFAULT_STOCK_PRICES, compute_portfolio_summary, render_portfolio_csv, render_portfolio_txt


def run_console_tracker() -> None:
    print("=== CodeAlpha Stock Portfolio Tracker ===")
    print("Available Stocks & Reference Prices:")
    for ticker, price in DEFAULT_STOCK_PRICES.items():
        print(f"  {ticker:<6} : ${price:.2f}")

    entries: list[dict] = []
    while True:
        ticker = input("\nEnter stock ticker (or 'done' to finish): ").strip().upper()
        if ticker == "DONE":
            break
        if ticker not in DEFAULT_STOCK_PRICES:
            print(f"Unknown ticker '{ticker}'. Choose from {list(DEFAULT_STOCK_PRICES.keys())}.")
            continue
        try:
            qty = float(input(f"Enter quantity for {ticker}: ").strip())
            if qty <= 0:
                raise ValueError
        except ValueError:
            print("Please enter a valid positive number for quantity.")
            continue

        entries.append({"ticker": ticker, "quantity": qty, "avg_buy_price": DEFAULT_STOCK_PRICES[ticker]})

    if not entries:
        print("No stocks entered. Exiting.")
        return

    summary = compute_portfolio_summary(entries, DEFAULT_STOCK_PRICES)
    txt_report = render_portfolio_txt(summary, owner="Console User")
    print("\n" + txt_report)

    choice = input("Save report? Enter 'csv', 'txt', or 'no': ").strip().lower()
    if choice in {"csv", "txt"}:
        out_dir = Path("exports")
        out_dir.mkdir(exist_ok=True)
        out_file = out_dir / f"portfolio_summary.{choice}"
        content = render_portfolio_csv(summary) if choice == "csv" else txt_report
        out_file.write_text(content, encoding="utf-8")
        print(f"Saved report to {out_file.resolve()}")


if __name__ == "__main__":
    run_console_tracker()
