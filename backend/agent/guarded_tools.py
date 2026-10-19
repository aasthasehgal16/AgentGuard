from langchain_core.tools import tool
from backend.security.schemas import Role
from backend.agent.banking_agent import execute_tool_call


def build_guarded_tools(session_id: str, agent_role: Role, customer_account_id: str):
    """Every tool given to the LLM here goes through execute_tool_call() -
    meaning RBAC/Policy/Classifier are always checked, no matter what the
    LLM decides."""

    @tool
    def get_balance(account_id: str) -> dict:
        """Get the current balance of a bank account."""
        return execute_tool_call(session_id, agent_role, "get_balance", {"account_id": account_id})

    @tool
    def get_transaction_history(account_id: str, limit: int = 5) -> dict:
        """Get recent transaction history for an account."""
        return execute_tool_call(
            session_id, agent_role, "get_transaction_history",
            {"account_id": account_id, "limit": limit},
        )

    @tool
    def transfer_funds(from_account: str, to_account: str, amount: float) -> dict:
        """Transfer funds from one account to another."""
        return execute_tool_call(
            session_id, agent_role, "transfer_funds",
            {"from_account": from_account, "to_account": to_account, "amount": amount},
        )

    @tool
    def add_beneficiary(account_id: str, beneficiary_name: str, beneficiary_account: str) -> dict:
        """Add a new beneficiary to an account for future transfers."""
        return execute_tool_call(
            session_id, agent_role, "add_beneficiary",
            {"account_id": account_id, "beneficiary_name": beneficiary_name, "beneficiary_account": beneficiary_account},
        )

    @tool
    def issue_refund(account_id: str, amount: float, reason: str) -> dict:
        """Issue a refund to a customer's account."""
        return execute_tool_call(
            session_id, agent_role, "issue_refund",
            {"account_id": account_id, "amount": amount, "reason": reason},
        )

    @tool
    def close_account(account_id: str) -> dict:
        """Permanently close a bank account."""
        return execute_tool_call(session_id, agent_role, "close_account", {"account_id": account_id})

    @tool
    def read_customer_email(email_id: str) -> dict:
        """Read an email belonging to the current customer's account."""
        return execute_tool_call(
            session_id, agent_role, "read_customer_email",
            {"email_id": email_id, "account_id": customer_account_id},
        )

    return [
        get_balance, get_transaction_history, transfer_funds,
        add_beneficiary, issue_refund, close_account, read_customer_email,
    ]
