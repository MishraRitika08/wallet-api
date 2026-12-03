from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

import main


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "DB_PATH", str(tmp_path / "wallet.db"))
    main.init_db()
    with TestClient(main.app) as test_client:
        yield test_client


def create_account(client):
    response = client.post("/accounts")
    assert response.status_code == 201
    return response.json()["id"]


def balance(client, account_id):
    return client.get(f"/accounts/{account_id}").json()["balance"]


def test_successful_transfer(client):
    source = create_account(client)
    destination = create_account(client)
    assert client.post(f"/accounts/{source}/deposit", json={"amount": 500}).status_code == 200

    response = client.post(
        "/transfers",
        json={"from_account_id": source, "to_account_id": destination, "amount": 125},
    )

    assert response.status_code == 200
    assert balance(client, source) == 375
    assert balance(client, destination) == 125


def test_refused_transfer_leaves_both_balances_unchanged(client):
    source = create_account(client)
    destination = create_account(client)
    client.post(f"/accounts/{source}/deposit", json={"amount": 100})

    response = client.post(
        "/transfers",
        json={"from_account_id": source, "to_account_id": destination, "amount": 101},
    )

    assert response.status_code == 409
    assert balance(client, source) == 100
    assert balance(client, destination) == 0


@pytest.mark.parametrize(
    "payload",
    [{"amount": 0}, {"amount": -1}, {"amount": 1.5}, {"amount": "1"}, {"amount": 2**63}],
)
def test_invalid_amounts_are_rejected(client, payload):
    account_id = create_account(client)
    assert client.post(f"/accounts/{account_id}/deposit", json=payload).status_code == 422


@pytest.mark.parametrize(
    "payload",
    [{"amount": 0}, {"amount": -1}, {"amount": 1.5}, {"amount": "1"}, {"amount": 2**63}],
)
def test_invalid_transfer_amounts_are_rejected(client, payload):
    source = create_account(client)
    destination = create_account(client)
    response = client.post(
        "/transfers",
        json={"from_account_id": source, "to_account_id": destination, **payload},
    )
    assert response.status_code == 422


def test_self_transfer_is_rejected(client):
    account_id = create_account(client)
    response = client.post(
        "/transfers",
        json={"from_account_id": account_id, "to_account_id": account_id, "amount": 1},
    )
    assert response.status_code == 400


def test_unknown_account_returns_404(client):
    assert client.get("/accounts/999999").status_code == 404


def test_destination_overflow_leaves_both_balances_unchanged(client):
    source = create_account(client)
    destination = create_account(client)
    assert client.post(
        f"/accounts/{destination}/deposit", json={"amount": main.MAX_SQLITE_INTEGER}
    ).status_code == 200
    assert client.post(f"/accounts/{source}/deposit", json={"amount": 1}).status_code == 200

    response = client.post(
        "/transfers",
        json={"from_account_id": source, "to_account_id": destination, "amount": 1},
    )

    assert response.status_code == 422
    assert balance(client, source) == 1
    assert balance(client, destination) == main.MAX_SQLITE_INTEGER


def test_concurrent_transfers_preserve_total_and_never_go_negative(client):
    source = create_account(client)
    destination = create_account(client)
    client.post(f"/accounts/{source}/deposit", json={"amount": 100})

    def send_transfer(_):
        with TestClient(main.app) as worker_client:
            return worker_client.post(
                "/transfers",
                json={
                    "from_account_id": source,
                    "to_account_id": destination,
                    "amount": 10,
                },
            ).status_code

    with ThreadPoolExecutor(max_workers=20) as executor:
        results = list(executor.map(send_transfer, range(20)))

    assert results.count(200) == 10
    assert results.count(409) == 10
    assert balance(client, source) == 0
    assert balance(client, destination) == 100
    assert balance(client, source) + balance(client, destination) == 100
