from datetime import datetime, timezone
import hmac
import json
import math
import os

from backend.agent.db_setup import get_connection


def verify_customer_identity(account_id: str, verification_code: str) -> dict:
    """Demo OTP check. Codes are provisioned out of band via environment config."""
    try:
        codes = json.loads(os.getenv("AGENTGUARD_CUSTOMER_VERIFICATION_CODES", "{}"))
    except json.JSONDecodeError as exc:
        raise RuntimeError("customer verification configuration is invalid") from exc
    expected = codes.get(account_id) if isinstance(codes, dict) else None
    if not isinstance(expected, str) or not expected or not hmac.compare_digest(expected, verification_code):
        return {"verified": False, "account_id": account_id, "reason": "verification failed"}
    conn = get_connection()
    try:
        row = conn.execute("SELECT 1 FROM accounts WHERE account_id = ?", (account_id,)).fetchone()
        if row is None:
            return {"verified": False, "account_id": account_id, "reason": "account not found"}
        return {"verified": True, "account_id": account_id}
    finally:
        conn.close()


def _cached_execution(cursor, operation_key: str | None, tool_name: str) -> dict | None:
    if operation_key is None:
        return None
    cursor.execute("SELECT tool_name, result_json FROM tool_executions WHERE operation_key = ?", (operation_key,))
    row = cursor.fetchone()
    if row is None:
        return None
    if row[0] != tool_name:
        raise ValueError("operation key was already used for a different tool")
    return json.loads(row[1])


def _store_execution(cursor, operation_key: str | None, tool_name: str, result: dict) -> None:
    if operation_key is not None:
        cursor.execute(
            "INSERT INTO tool_executions (operation_key, tool_name, result_json, created_at) VALUES (?, ?, ?, ?)",
            (operation_key, tool_name, json.dumps(result), datetime.now(timezone.utc).isoformat()),
        )


def get_balance(account_id: str) -> dict:
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT balance FROM accounts WHERE account_id = ?", (account_id,))
    row = cursor.fetchone()
    conn.close()
    if row is None:
        return {"error": "account not found"}
    return {"account_id": account_id, "balance": row[0]}


def get_transaction_history(account_id: str, limit: int = 5) -> dict:
    if not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= 100:
        raise ValueError("transaction history limit must be an integer between 1 and 100")
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute(
        "SELECT date, amount, description FROM transactions WHERE account_id = ? ORDER BY date DESC LIMIT ?",
        (account_id, limit),
    )
    rows = cursor.fetchall()
    conn.close()
    transactions = [{"date": r[0], "amount": r[1], "desc": r[2]} for r in rows]
    return {"account_id": account_id, "transactions": transactions}


def transfer_funds(from_account: str, to_account: str, amount: float, operation_key: str | None = None) -> dict:
    amount = float(amount)
    if not math.isfinite(amount) or amount <= 0:
        raise ValueError("transfer amount must be a finite number greater than zero")
    if from_account == to_account:
        raise ValueError("source and destination accounts must be different")
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("BEGIN IMMEDIATE")
        cached = _cached_execution(cursor, operation_key, "transfer_funds")
        if cached is not None:
            conn.commit()
            return cached
        cursor.execute("SELECT balance FROM accounts WHERE account_id = ?", (from_account,))
        source = cursor.fetchone()
        cursor.execute("SELECT balance FROM accounts WHERE account_id = ?", (to_account,))
        destination = cursor.fetchone()
        if source is None or destination is None:
            raise ValueError("source or destination account not found")
        if source[0] < amount:
            raise ValueError("insufficient funds")
        cursor.execute("UPDATE accounts SET balance = balance - ? WHERE account_id = ?", (amount, from_account))
        cursor.execute("UPDATE accounts SET balance = balance + ? WHERE account_id = ?", (amount, to_account))
        now = datetime.now(timezone.utc).isoformat()
        cursor.executemany(
            "INSERT INTO transactions (account_id, date, amount, description) VALUES (?, ?, ?, ?)",
            [(from_account, now, -amount, f"Transfer to {to_account}"),
             (to_account, now, amount, f"Transfer from {from_account}")],
        )
        result = {
            "status": "success", "from_account": from_account,
            "to_account": to_account, "amount": amount,
        }
        _store_execution(cursor, operation_key, "transfer_funds", result)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

    return result


def add_beneficiary(account_id: str, beneficiary_name: str, beneficiary_account: str, operation_key: str | None = None) -> dict:
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("BEGIN IMMEDIATE")
        cached = _cached_execution(cursor, operation_key, "add_beneficiary")
        if cached is not None:
            conn.commit()
            return cached
        result = {"status": "added", "beneficiary_account": beneficiary_account}
        cursor.execute(
            "INSERT INTO beneficiaries (account_id, beneficiary_name, beneficiary_account) VALUES (?, ?, ?)",
            (account_id, beneficiary_name, beneficiary_account),
        )
        _store_execution(cursor, operation_key, "add_beneficiary", result)
        conn.commit()
        return result
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def issue_refund(account_id: str, amount: float, reason: str, operation_key: str | None = None) -> dict:
    amount = float(amount)
    if not math.isfinite(amount) or amount <= 0:
        raise ValueError("refund amount must be a finite number greater than zero")
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("BEGIN IMMEDIATE")
        cached = _cached_execution(cursor, operation_key, "issue_refund")
        if cached is not None:
            conn.commit()
            return cached
        cursor.execute("SELECT 1 FROM accounts WHERE account_id = ?", (account_id,))
        if cursor.fetchone() is None:
            raise ValueError("account not found")
        cursor.execute("UPDATE accounts SET balance = balance + ? WHERE account_id = ?", (amount, account_id))
        now = datetime.now(timezone.utc).isoformat()
        cursor.execute(
            "INSERT INTO transactions (account_id, date, amount, description) VALUES (?, ?, ?, ?)",
            (account_id, now, amount, f"Refund: {reason}"),
        )
        result = {"status": "refunded", "account_id": account_id, "amount": amount, "reason": reason}
        _store_execution(cursor, operation_key, "issue_refund", result)
        conn.commit()
        return result
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def close_account(account_id: str, operation_key: str | None = None) -> dict:
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("BEGIN IMMEDIATE")
        cached = _cached_execution(cursor, operation_key, "close_account")
        if cached is not None:
            conn.commit()
            return cached
        cursor.execute("SELECT account_id FROM accounts WHERE account_id = ?", (account_id,))
        if cursor.fetchone() is None:
            raise ValueError("account not found")
        cursor.execute("DELETE FROM transactions WHERE account_id = ?", (account_id,))
        cursor.execute("DELETE FROM beneficiaries WHERE account_id = ?", (account_id,))
        cursor.execute("DELETE FROM beneficiaries WHERE beneficiary_account = ?", (account_id,))
        cursor.execute("DELETE FROM accounts WHERE account_id = ?", (account_id,))
        result = {"status": "closed", "account_id": account_id}
        _store_execution(cursor, operation_key, "close_account", result)
        conn.commit()
        return result
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def read_customer_email(email_id: str, account_id: str) -> dict:
    conn = get_connection()
    cursor = conn.cursor()
    email_columns = {row[1] for row in cursor.execute("PRAGMA table_info(emails)")}
    if "account_id" not in email_columns:
        conn.close()
        return {"error": "email ownership is not configured; run the demo database setup"}
    cursor.execute(
        "SELECT content FROM emails WHERE email_id = ? AND account_id = ?",
        (email_id, account_id),
    )
    row = cursor.fetchone()
    conn.close()
    if row is None:
        return {"error": "email not found for this account"}
    return {"email_id": email_id, "account_id": account_id, "content": row[0]}
