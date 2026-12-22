"""FastAPI server providing Auth, Investor Portfolio Dashboard, and Admin Market Controls."""

from __future__ import annotations

import csv
import io
import sqlite3
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response, status
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field

from src.portfolio import compute_portfolio_summary, render_portfolio_csv, render_portfolio_txt
from web.auth import (
    SESSION_COOKIE_NAME,
    SESSION_MAX_AGE_SECONDS,
    create_session_token,
    get_optional_user,
    require_admin,
    require_user,
)
from web.db import (
    authenticate_user,
    create_user,
    get_admin_snapshot,
    get_connection,
    get_price_map,
    get_tickers,
    get_user_holdings,
    init_db,
    log_audit,
    utc_now,
)

WEB_DIR = Path(__file__).resolve().parent
templates = Jinja2Templates(directory=str(WEB_DIR / "templates"))


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    yield


app = FastAPI(title="EquiTrack AI — Stock Portfolio Tracker", version="2.0.0", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=str(WEB_DIR / "static")), name="static")


class LoginPayload(BaseModel):
    username: str = Field(..., min_length=1, max_length=64)
    password: str = Field(..., min_length=1, max_length=128)


class RegisterPayload(BaseModel):
    username: str = Field(..., min_length=3, max_length=32, pattern=r"^[A-Za-z0-9_.-]+$")
    full_name: str = Field(..., min_length=2, max_length=80)
    email: str = Field(..., min_length=5, max_length=120)
    password: str = Field(..., min_length=6, max_length=128)


class HoldingPayload(BaseModel):
    ticker: str = Field(..., min_length=1, max_length=10, pattern=r"^[A-Za-z]+$")
    quantity: float = Field(..., gt=0)
    avg_buy_price: float | None = Field(default=None, gt=0)
    notes: str = Field(default="", max_length=120)


class TickerPayload(BaseModel):
    ticker: str = Field(..., min_length=1, max_length=10, pattern=r"^[A-Za-z]+$")
    company_name: str = Field(..., min_length=2, max_length=80)
    sector: str = Field(default="Equities", min_length=2, max_length=40)
    current_price: float = Field(..., gt=0)


class TickerPriceUpdate(BaseModel):
    current_price: float = Field(..., gt=0)


class AdminCreateUserPayload(RegisterPayload):
    role: str = Field(default="user", pattern=r"^(user|admin)$")


class AdminUpdateUserPayload(BaseModel):
    role: str | None = Field(default=None, pattern=r"^(user|admin)$")
    is_active: bool | None = None


def _set_auth_cookie(response: Response, user: dict) -> None:
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=create_session_token(user),
        httponly=True,
        samesite="lax",
        max_age=SESSION_MAX_AGE_SECONDS,
        path="/",
    )


@app.get("/", response_class=HTMLResponse)
def index_page(request: Request):
    user = get_optional_user(request)
    dest = ("/admin" if user["role"] == "admin" else "/dashboard") if user else "/login"
    return RedirectResponse(url=dest, status_code=status.HTTP_302_FOUND)


@app.get("/login", response_class=HTMLResponse)
def login_page(request: Request):
    user = get_optional_user(request)
    if user:
        return RedirectResponse(
            url="/admin" if user["role"] == "admin" else "/dashboard",
            status_code=status.HTTP_302_FOUND,
        )
    return templates.TemplateResponse(request=request, name="login.html", context={})


@app.get("/dashboard", response_class=HTMLResponse)
def dashboard_page(request: Request):
    user = get_optional_user(request)
    if not user:
        return RedirectResponse(url="/login", status_code=status.HTTP_302_FOUND)
    return templates.TemplateResponse(request=request, name="dashboard.html", context={"user": user})


@app.get("/admin", response_class=HTMLResponse)
def admin_page(request: Request):
    user = get_optional_user(request)
    if not user:
        return RedirectResponse(url="/login", status_code=status.HTTP_302_FOUND)
    if user["role"] != "admin":
        return RedirectResponse(url="/dashboard", status_code=status.HTTP_302_FOUND)
    return templates.TemplateResponse(request=request, name="admin.html", context={"user": user})


@app.get("/api/health")
def api_health():
    return {"status": "ok"}


@app.post("/api/auth/login")
def api_login(payload: LoginPayload):
    user = authenticate_user(payload.username, payload.password)
    if not user:
        log_audit(payload.username, "LOGIN_FAILED", "Invalid credentials or disabled account.")
        raise HTTPException(status_code=401, detail="Invalid username or password.")
    log_audit(user["username"], "LOGIN_SUCCESS", f"Signed in as '{user['role']}'.")
    resp = JSONResponse({"user": user, "redirect_to": "/admin" if user["role"] == "admin" else "/dashboard"})
    _set_auth_cookie(resp, user)
    return resp


@app.post("/api/auth/register", status_code=201)
def api_register(payload: RegisterPayload):
    try:
        user = create_user(payload.username, payload.full_name, payload.email, payload.password, role="user")
    except sqlite3.IntegrityError:
        raise HTTPException(status_code=409, detail="Username is already taken.")
    log_audit(user["username"], "USER_REGISTERED", "Created investor account.")
    resp = JSONResponse({"user": user, "redirect_to": "/dashboard"}, status_code=201)
    _set_auth_cookie(resp, user)
    return resp


@app.post("/api/auth/logout")
def api_logout(request: Request):
    user = get_optional_user(request)
    if user:
        log_audit(user["username"], "LOGOUT", "User signed out.")
    resp = JSONResponse({"ok": True, "redirect_to": "/login"})
    resp.delete_cookie(SESSION_COOKIE_NAME, path="/")
    return resp


@app.get("/api/market")
def api_market(_user: dict = Depends(require_user)):
    return {"tickers": get_tickers()}


@app.get("/api/portfolio")
def api_get_portfolio(user: dict = Depends(require_user)):
    holdings = get_user_holdings(int(user["id"]))
    summary = compute_portfolio_summary(holdings, get_price_map())
    return {"summary": summary, "tickers": get_tickers()}


@app.post("/api/portfolio/holdings")
def api_upsert_holding(payload: HoldingPayload, user: dict = Depends(require_user)):
    sym = payload.ticker.strip().upper()
    conn = get_connection()
    try:
        t_row = conn.execute("SELECT current_price FROM tickers WHERE ticker = ?", (sym,)).fetchone()
        if not t_row:
            raise HTTPException(status_code=404, detail=f"Ticker '{sym}' is not in the market catalog.")
        buy_price = float(payload.avg_buy_price or t_row["current_price"])
        conn.execute(
            """
            INSERT INTO holdings (user_id, username, ticker, quantity, avg_buy_price, notes, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(user_id, ticker) DO UPDATE SET
                quantity = excluded.quantity,
                avg_buy_price = excluded.avg_buy_price,
                notes = excluded.notes,
                updated_at = excluded.updated_at
            """,
            (int(user["id"]), user["username"], sym, float(payload.quantity), buy_price, payload.notes.strip(), utc_now()),
        )
        conn.commit()
        return {"summary": compute_portfolio_summary(get_user_holdings(int(user["id"])), get_price_map())}
    finally:
        conn.close()


@app.delete("/api/portfolio/holdings/{holding_id}")
def api_delete_holding(holding_id: int, user: dict = Depends(require_user)):
    conn = get_connection()
    try:
        cur = conn.execute("DELETE FROM holdings WHERE id = ? AND user_id = ?", (holding_id, int(user["id"])))
        conn.commit()
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Holding not found.")
        return {"deleted": holding_id}
    finally:
        conn.close()


@app.get("/api/portfolio/export")
def api_export_my_portfolio(fmt: str = Query(default="csv", pattern=r"^(csv|txt)$"), user: dict = Depends(require_user)):
    summary = compute_portfolio_summary(get_user_holdings(int(user["id"])), get_price_map())
    if fmt == "csv":
        content = render_portfolio_csv(summary)
        return StreamingResponse(
            iter([content]),
            media_type="text/csv",
            headers={"Content-Disposition": f"attachment; filename={user['username']}_portfolio.csv"},
        )
    content = render_portfolio_txt(summary, owner=user["full_name"])
    return StreamingResponse(
        iter([content]),
        media_type="text/plain",
        headers={"Content-Disposition": f"attachment; filename={user['username']}_portfolio.txt"},
    )


@app.get("/api/admin/overview")
def api_admin_overview(_admin: dict = Depends(require_admin)):
    return get_admin_snapshot()


@app.post("/api/admin/tickers", status_code=201)
def api_admin_add_ticker(payload: TickerPayload, admin: dict = Depends(require_admin)):
    sym = payload.ticker.strip().upper()
    conn = get_connection()
    try:
        conn.execute(
            "INSERT INTO tickers (ticker, company_name, sector, current_price, updated_at) VALUES (?, ?, ?, ?, ?)",
            (sym, payload.company_name.strip(), payload.sector.strip(), float(payload.current_price), utc_now()),
        )
        conn.commit()
        log_audit(admin["username"], "ADMIN_ADD_TICKER", f"Added ticker {sym} at ${payload.current_price:.2f}.")
        return dict(conn.execute("SELECT * FROM tickers WHERE ticker = ?", (sym,)).fetchone())
    except sqlite3.IntegrityError:
        raise HTTPException(status_code=409, detail="Ticker already exists.")
    finally:
        conn.close()


@app.patch("/api/admin/tickers/{ticker}")
def api_admin_update_ticker(ticker: str, payload: TickerPriceUpdate, admin: dict = Depends(require_admin)):
    sym = ticker.strip().upper()
    conn = get_connection()
    try:
        cur = conn.execute(
            "UPDATE tickers SET current_price = ?, updated_at = ? WHERE ticker = ?",
            (float(payload.current_price), utc_now(), sym),
        )
        conn.commit()
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Ticker not found.")
        log_audit(admin["username"], "ADMIN_PRICE_UPDATE", f"Updated {sym} price to ${payload.current_price:.2f}.")
        return {"ticker": sym, "current_price": float(payload.current_price)}
    finally:
        conn.close()


@app.post("/api/admin/users", status_code=201)
def api_admin_create_user(payload: AdminCreateUserPayload, admin: dict = Depends(require_admin)):
    try:
        created = create_user(payload.username, payload.full_name, payload.email, payload.password, role=payload.role)
    except sqlite3.IntegrityError:
        raise HTTPException(status_code=409, detail="Username already exists.")
    log_audit(admin["username"], "ADMIN_CREATE_USER", f"Created {payload.role} '{payload.username}'.")
    return {"user": created}


@app.patch("/api/admin/users/{user_id}")
def api_admin_update_user(user_id: int, payload: AdminUpdateUserPayload, admin: dict = Depends(require_admin)):
    if user_id == int(admin["id"]) and (payload.is_active is False or payload.role == "user"):
        raise HTTPException(status_code=400, detail="Cannot deactivate or demote your own admin account.")
    conn = get_connection()
    try:
        row = conn.execute("SELECT id, username, role, is_active FROM users WHERE id = ?", (user_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="User not found.")
        new_role = payload.role if payload.role is not None else row["role"]
        new_active = int(payload.is_active) if payload.is_active is not None else int(row["is_active"])
        conn.execute("UPDATE users SET role = ?, is_active = ? WHERE id = ?", (new_role, new_active, user_id))
        conn.commit()
        log_audit(admin["username"], "ADMIN_UPDATE_USER", f"Updated '{row['username']}': role={new_role}, active={bool(new_active)}.")
        return {"ok": True}
    finally:
        conn.close()


@app.delete("/api/admin/users/{user_id}")
def api_admin_delete_user(user_id: int, admin: dict = Depends(require_admin)):
    if user_id == int(admin["id"]):
        raise HTTPException(status_code=400, detail="Cannot delete your own admin account.")
    conn = get_connection()
    try:
        row = conn.execute("SELECT username FROM users WHERE id = ?", (user_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="User not found.")
        conn.execute("DELETE FROM users WHERE id = ?", (user_id,))
        conn.commit()
        log_audit(admin["username"], "ADMIN_DELETE_USER", f"Deleted user '{row['username']}'.")
        return {"deleted": user_id}
    finally:
        conn.close()


@app.get("/api/admin/export-csv")
def api_admin_export_csv(admin: dict = Depends(require_admin)):
    snapshot = get_admin_snapshot()
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["ID", "Investor", "Ticker", "Company", "Quantity", "Buy Price ($)", "Current Price ($)", "Market Value ($)", "Updated"])
    for h in snapshot["holdings"]:
        mv = round(float(h["quantity"]) * float(h["current_price"]), 2)
        writer.writerow([h["id"], h["username"], h["ticker"], h["company_name"], h["quantity"], f"{h['avg_buy_price']:.2f}", f"{h['current_price']:.2f}", f"{mv:.2f}", h["updated_at"]])
    log_audit(admin["username"], "ADMIN_EXPORT_CSV", "Exported global holdings CSV.")
    buf.seek(0)
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv", headers={"Content-Disposition": "attachment; filename=global_portfolios.csv"})
