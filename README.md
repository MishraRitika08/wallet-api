# Wallet API

Minimal FastAPI + SQLite wallet. Amounts and balances are integer paise.

## Setup

```bash
python -m pip install -r requirements.txt
```

Run the API with one command:

```bash
python -m uvicorn main:app --reload
```

Test it with:

```bash
python -m pytest
```

Set `WALLET_DB_PATH` to choose the SQLite file.

## Endpoints

- `POST /accounts` - create an empty account.
- `POST /accounts/{id}/deposit` - deposit a positive integer amount.
- `POST /transfers` - atomically transfer between two different accounts.
- `GET /accounts/{id}` - read an account balance.

Unknown accounts return `404`; insufficient funds return `409`. Transfers use `BEGIN IMMEDIATE` and roll back on failure. SQLite integer bounds are enforced to avoid overflow.
Rollback after an unexpected database failure is not covered by the current tests.

Ran pytest locally: 16 passed.

## Scope

Built with Codex, run as an agent through GitHub Copilot in VS Code, because I couldn't redeem the free Codex plan.

Done: the core (account creation, deposits, transfers, balance reads), plus two stretches: a concurrent-transfer test and SQLite persistence across restarts. Also strict amount validation and self-transfer rejection. Not done: idempotency keys. No auth, ORM or deployment setup.

One change I'd make next is adding idempotency keys to deposits and transfers, so a retried request can't move or add money twice.