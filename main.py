import os
import sqlite3
from contextlib import closing

from fastapi import FastAPI, HTTPException, status
from pydantic import BaseModel, StrictInt

DB_PATH = os.getenv("WALLET_DB_PATH", "wallet.db")
MAX_SQLITE_INTEGER = 2**63 - 1
app = FastAPI(title="Wallet API")


class AmountRequest(BaseModel):
    amount: StrictInt


class TransferRequest(BaseModel):
    from_account_id: StrictInt
    to_account_id: StrictInt
    amount: StrictInt


def get_connection() -> sqlite3.Connection:
    connection = sqlite3.connect(DB_PATH, timeout=30, isolation_level=None)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def init_db() -> None:
    with closing(get_connection()) as connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS accounts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                balance INTEGER NOT NULL CHECK (balance >= 0)
            )
            """
        )


def require_positive_amount(amount: int) -> None:
    if amount <= 0:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="amount must be a positive integer",
        )
    if amount > MAX_SQLITE_INTEGER:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="amount is too large",
        )


def account_or_404(connection: sqlite3.Connection, account_id: int) -> sqlite3.Row:
    account = connection.execute(
        "SELECT id, balance FROM accounts WHERE id = ?", (account_id,)
    ).fetchone()
    if account is None:
        raise HTTPException(status_code=404, detail="account not found")
    return account


@app.post("/accounts", status_code=status.HTTP_201_CREATED)
def create_account() -> dict[str, int]:
    with closing(get_connection()) as connection:
        cursor = connection.execute("INSERT INTO accounts (balance) VALUES (0)")
        return {"id": cursor.lastrowid, "balance": 0}


@app.post("/accounts/{account_id}/deposit")
def deposit(account_id: int, request: AmountRequest) -> dict[str, int]:
    require_positive_amount(request.amount)
    with closing(get_connection()) as connection:
        account_or_404(connection, account_id)
        updated = connection.execute(
            """
            UPDATE accounts
            SET balance = balance + ?
            WHERE id = ? AND balance <= ?
            """,
            (request.amount, account_id, MAX_SQLITE_INTEGER - request.amount),
        )
        if updated.rowcount != 1:
            raise HTTPException(status_code=422, detail="balance is too large")
        account = account_or_404(connection, account_id)
        return {"id": account["id"], "balance": account["balance"]}


@app.post("/transfers")
def transfer(request: TransferRequest) -> dict[str, int | str]:
    require_positive_amount(request.amount)
    if request.from_account_id == request.to_account_id:
        raise HTTPException(status_code=400, detail="self-transfers are not allowed")

    connection = get_connection()
    try:
        connection.execute("BEGIN IMMEDIATE")
        source = account_or_404(connection, request.from_account_id)
        destination = account_or_404(connection, request.to_account_id)
        if source["balance"] < request.amount:
            raise HTTPException(status_code=409, detail="insufficient funds")
        if destination["balance"] > MAX_SQLITE_INTEGER - request.amount:
            raise HTTPException(status_code=422, detail="balance is too large")

        connection.execute(
            "UPDATE accounts SET balance = balance - ? WHERE id = ?",
            (request.amount, request.from_account_id),
        )
        connection.execute(
            "UPDATE accounts SET balance = balance + ? WHERE id = ?",
            (request.amount, request.to_account_id),
        )
        connection.commit()
        return {
            "status": "transferred",
            "from_account_id": request.from_account_id,
            "to_account_id": request.to_account_id,
            "amount": request.amount,
        }
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


@app.get("/accounts/{account_id}")
def get_account(account_id: int) -> dict[str, int]:
    with closing(get_connection()) as connection:
        account = account_or_404(connection, account_id)
        return {"id": account["id"], "balance": account["balance"]}


init_db()
