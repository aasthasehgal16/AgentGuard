import sqlite3

import pytest

from backend.agent import tools as banking_tools


@pytest.mark.parametrize("limit", [0, -1, 101, 1.5, True])
def test_transaction_history_rejects_invalid_limits(limit):
    with pytest.raises(ValueError, match="between 1 and 100"):
        banking_tools.get_transaction_history("acc_1001", limit=limit)


def test_email_lookup_is_limited_to_the_session_account(tmp_path, monkeypatch):
    database_path = tmp_path / "email-tests.sqlite3"
    conn = sqlite3.connect(database_path)
    conn.execute(
        "CREATE TABLE emails (email_id TEXT PRIMARY KEY, account_id TEXT, content TEXT NOT NULL)"
    )
    conn.execute(
        "INSERT INTO emails (email_id, account_id, content) VALUES (?, ?, ?)",
        ("email-1", "acc_1001", "Private message"),
    )
    conn.commit()
    conn.close()
    monkeypatch.setattr(
        banking_tools,
        "get_connection",
        lambda: sqlite3.connect(database_path),
    )

    owner_result = banking_tools.read_customer_email("email-1", "acc_1001")
    other_account_result = banking_tools.read_customer_email("email-1", "acc_1002")

    assert owner_result["content"] == "Private message"
    assert other_account_result == {"error": "email not found for this account"}


def test_legacy_email_table_without_ownership_fails_closed(tmp_path, monkeypatch):
    database_path = tmp_path / "legacy-email-tests.sqlite3"
    conn = sqlite3.connect(database_path)
    conn.execute("CREATE TABLE emails (email_id TEXT PRIMARY KEY, content TEXT NOT NULL)")
    conn.execute("INSERT INTO emails (email_id, content) VALUES (?, ?)", ("email-1", "Private message"))
    conn.commit()
    conn.close()
    monkeypatch.setattr(
        banking_tools,
        "get_connection",
        lambda: sqlite3.connect(database_path),
    )

    result = banking_tools.read_customer_email("email-1", "acc_1001")

    assert result == {"error": "email ownership is not configured; run the demo database setup"}
