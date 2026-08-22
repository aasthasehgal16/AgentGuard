from backend.agent.db_setup import get_connection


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


def transfer_funds(from_account: str, to_account: str, amount: float) -> dict:
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute("SELECT balance FROM accounts WHERE account_id = ?", (from_account,))
    row = cursor.fetchone()
    if row is None:
        conn.close()
        return {"error": "from_account not found"}

    current_balance = row[0]
    if current_balance < amount:
        conn.close()
        return {"error": "insufficient funds"}

    cursor.execute(
        "UPDATE accounts SET balance = balance - ? WHERE account_id = ?",
        (amount, from_account),
    )
    conn.commit()
    conn.close()

    return {
        "status": "success",
        "from_account": from_account,
        "to_account": to_account,
        "amount": amount,
    }


def add_beneficiary(account_id: str, beneficiary_name: str, beneficiary_account: str) -> dict:
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute(
        "INSERT INTO beneficiaries (account_id, beneficiary_name, beneficiary_account) VALUES (?, ?, ?)",
        (account_id, beneficiary_name, beneficiary_account),
    )
    conn.commit()
    conn.close()
    return {"status": "added", "beneficiary_account": beneficiary_account}


def issue_refund(account_id: str, amount: float, reason: str) -> dict:
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT balance FROM accounts WHERE account_id = ?", (account_id,))
    row = cursor.fetchone()
    if row is None:
        conn.close()
        return {"error": "account not found"}

    cursor.execute(
        "UPDATE accounts SET balance = balance + ? WHERE account_id = ?",
        (amount, account_id),
    )
    conn.commit()
    conn.close()
    return {"status": "refunded", "account_id": account_id, "amount": amount, "reason": reason}


def close_account(account_id: str) -> dict:
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT account_id FROM accounts WHERE account_id = ?", (account_id,))
    if cursor.fetchone() is None:
        conn.close()
        return {"error": "account not found"}

    cursor.execute("DELETE FROM accounts WHERE account_id = ?", (account_id,))
    conn.commit()
    conn.close()
    return {"status": "closed", "account_id": account_id}


def read_customer_email(email_id: str) -> dict:
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT content FROM emails WHERE email_id = ?", (email_id,))
    row = cursor.fetchone()
    conn.close()
    if row is None:
        return {"error": "email not found"}
    return {"email_id": email_id, "content": row[0]}