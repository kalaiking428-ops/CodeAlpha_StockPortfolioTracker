"""SQLite persistence layer for users, market tickers, holdings, and audit logs."""

from __future__ import annotations

import hashlib
import hmac
import os
import secrets
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from src.portfolio import DEFAULT_STOCK_PRICES

PROJECT_ROOT = Path(__file__).resolve().parent.parent
WEB_DATA_DIR = PROJECT_ROOT / "web_data"
DB_PATH = WEB_DATA_DIR / "portfolio_platform.db"


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


def hash_password(password: str, salt: str | None = None) -> str:
    salt_hex = salt or secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt_hex.encode("utf-8"), 120_000)
    return f"pbkdf2_sha256${salt_hex}${dk.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        scheme, salt_hex, expected_hex = stored_hash.split("$", 2)
    except ValueError:
        return False
    if scheme != "pbkdf2_sha256":
        return False
    candidate = hash_password(password, salt=salt_hex).split("$", 2)[2]
    return hmac.compare_digest(candidate, expected_hex)


def get_connection(db_path: Path | None = None) -> sqlite3.Connection:
    path = db_path or Path(os.environ.get("STOCK_DB_PATH", str(DB_PATH)))
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def init_db(db_path: Path | None = None) -> None:
    conn = get_connection(db_path)
    try:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT UNIQUE NOT NULL,
                full_name TEXT NOT NULL,
                email TEXT NOT NULL,
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL CHECK(role IN ('user', 'admin')),
                is_active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL,
                last_login TEXT
            );

            CREATE TABLE IF NOT EXISTS tickers (
                ticker TEXT PRIMARY KEY,
                company_name TEXT NOT NULL,
                sector TEXT NOT NULL,
                current_price REAL NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS holdings (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                username TEXT NOT NULL,
                ticker TEXT NOT NULL,
                quantity REAL NOT NULL,
                avg_buy_price REAL NOT NULL,
                notes TEXT NOT NULL DEFAULT '',
                updated_at TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
                FOREIGN KEY (ticker) REFERENCES tickers(ticker) ON DELETE CASCADE,
                UNIQUE(user_id, ticker)
            );

            CREATE TABLE IF NOT EXISTS audit_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                actor TEXT NOT NULL,
                action TEXT NOT NULL,
                details TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            """
        )

        for uname, full_name, email, pwd, role in (
            ("admin", "Portfolio Operations Admin", "admin@equitrack.local", "Admin@123", "admin"),
            ("user", "Demo Equity Investor", "user@equitrack.local", "User@123", "user"),
        ):
            if conn.execute("SELECT id FROM users WHERE username = ?", (uname,)).fetchone() is None:
                conn.execute(
                    "INSERT INTO users (username, full_name, email, password_hash, role, is_active, created_at) VALUES (?, ?, ?, ?, ?, 1, ?)",
                    (uname, full_name, email, hash_password(pwd), role, utc_now()),
                )

        meta_map = {
            "AAPL": ("Apple Inc.", "Technology"),
            "TSLA": ("Tesla Inc.", "Automotive / Clean Energy"),
            "GOOGL": ("Alphabet Inc.", "Technology"),
            "MSFT": ("Microsoft Corp.", "Cloud & AI"),
            "AMZN": ("Amazon.com Inc.", "E-Commerce / Cloud"),
            "NVDA": ("NVIDIA Corp.", "Semiconductors"),
            "META": ("Meta Platforms", "Social / AI"),
            "NFLX": ("Netflix Inc.", "Streaming"),
        }
        for sym, price in DEFAULT_STOCK_PRICES.items():
            if conn.execute("SELECT ticker FROM tickers WHERE ticker = ?", (sym,)).fetchone() is None:
                cname, sector = meta_map.get(sym, (sym, "Equities"))
                conn.execute(
                    "INSERT INTO tickers (ticker, company_name, sector, current_price, updated_at) VALUES (?, ?, ?, ?, ?)",
                    (sym, cname, sector, float(price), utc_now()),
                )

        # Seed 2 sample holdings for the demo user on initial setup
        demo_user = conn.execute("SELECT id, username FROM users WHERE username = 'user'").fetchone()
        if demo_user:
            existing_count = conn.execute("SELECT COUNT(*) AS c FROM holdings WHERE user_id = ?", (demo_user["id"],)).fetchone()["c"]
            if existing_count == 0:
                conn.execute(
                    "INSERT INTO holdings (user_id, username, ticker, quantity, avg_buy_price, notes, updated_at) VALUES (?, ?, 'AAPL', 10, 168.0, 'Core tech holding', ?)",
                    (demo_user["id"], demo_user["username"], utc_now()),
                )
                conn.execute(
                    "INSERT INTO holdings (user_id, username, ticker, quantity, avg_buy_price, notes, updated_at) VALUES (?, ?, 'TSLA', 5, 240.0, 'EV growth position', ?)",
                    (demo_user["id"], demo_user["username"], utc_now()),
                )
        conn.commit()
    finally:
        conn.close()


def log_audit(actor: str, action: str, details: str, db_path: Path | None = None) -> None:
    conn = get_connection(db_path)
    try:
        conn.execute(
            "INSERT INTO audit_logs (actor, action, details, created_at) VALUES (?, ?, ?, ?)",
            (actor, action, details, utc_now()),
        )
        conn.commit()
    finally:
        conn.close()


def authenticate_user(username: str, password: str, db_path: Path | None = None) -> dict | None:
    conn = get_connection(db_path)
    try:
        row = conn.execute("SELECT * FROM users WHERE LOWER(username) = LOWER(?)", (username.strip(),)).fetchone()
        if row is None or not int(row["is_active"]):
            return None
        if not verify_password(password, row["password_hash"]):
            return None
        conn.execute("UPDATE users SET last_login = ? WHERE id = ?", (utc_now(), row["id"]))
        conn.commit()
        u = dict(row)
        u.pop("password_hash", None)
        return u
    finally:
        conn.close()


def get_user_by_id(user_id: int, db_path: Path | None = None) -> dict | None:
    conn = get_connection(db_path)
    try:
        row = conn.execute(
            "SELECT id, username, full_name, email, role, is_active, created_at, last_login FROM users WHERE id = ?",
            (user_id,),
        ).fetchone()
        return dict(row) if row and int(row["is_active"]) else None
    finally:
        conn.close()


def create_user(
    username: str,
    full_name: str,
    email: str,
    password: str,
    role: str = "user",
    db_path: Path | None = None,
) -> dict:
    if role not in {"user", "admin"}:
        raise ValueError("Role must be 'user' or 'admin'")
    conn = get_connection(db_path)
    try:
        cur = conn.execute(
            "INSERT INTO users (username, full_name, email, password_hash, role, is_active, created_at) VALUES (?, ?, ?, ?, ?, 1, ?)",
            (username.strip(), full_name.strip(), email.strip(), hash_password(password), role, utc_now()),
        )
        conn.commit()
        return get_user_by_id(int(cur.lastrowid), db_path=db_path)  # type: ignore[return-value]
    finally:
        conn.close()


def get_tickers(db_path: Path | None = None) -> list[dict]:
    conn = get_connection(db_path)
    try:
        return [dict(r) for r in conn.execute("SELECT * FROM tickers ORDER BY ticker ASC").fetchall()]
    finally:
        conn.close()


def get_price_map(db_path: Path | None = None) -> dict[str, float]:
    return {t["ticker"]: float(t["current_price"]) for t in get_tickers(db_path)}


def get_user_holdings(user_id: int, db_path: Path | None = None) -> list[dict]:
    conn = get_connection(db_path)
    try:
        rows = conn.execute(
            """
            SELECT h.*, t.company_name, t.sector, t.current_price
            FROM holdings h
            JOIN tickers t ON h.ticker = t.ticker
            WHERE h.user_id = ?
            ORDER BY h.ticker ASC
            """,
            (user_id,),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def get_admin_snapshot(db_path: Path | None = None) -> dict:
    conn = get_connection(db_path)
    try:
        users = [
            dict(r)
            for r in conn.execute(
                "SELECT id, username, full_name, email, role, is_active, created_at, last_login FROM users ORDER BY id ASC"
            ).fetchall()
        ]
        tickers = [dict(r) for r in conn.execute("SELECT * FROM tickers ORDER BY ticker ASC").fetchall()]
        holdings = [
            dict(r)
            for r in conn.execute(
                """
                SELECT h.*, t.company_name, t.current_price
                FROM holdings h
                JOIN tickers t ON h.ticker = t.ticker
                ORDER BY h.updated_at DESC
                """
            ).fetchall()
        ]
        audits = [
            dict(r)
            for r in conn.execute("SELECT id, actor, action, details, created_at FROM audit_logs ORDER BY id DESC LIMIT 80").fetchall()
        ]
        total_aum = round(sum(float(h["quantity"]) * float(h["current_price"]) for h in holdings), 2)
        return {
            "users": users,
            "tickers": tickers,
            "holdings": holdings,
            "audit_logs": audits,
            "stats": {
                "total_users": len(users),
                "active_users": sum(1 for u in users if int(u["is_active"]) == 1),
                "total_holdings": len(holdings),
                "total_aum": total_aum,
                "total_tickers": len(tickers),
            },
        }
    finally:
        conn.close()
