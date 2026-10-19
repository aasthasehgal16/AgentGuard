from pydantic import BaseModel, Field, field_validator


class ChatRequest(BaseModel):
    session_id: str = Field(min_length=1, max_length=128)
    message: str = Field(min_length=1, max_length=4000)
    customer_account_id: str = Field(min_length=1, max_length=100)

    @field_validator("session_id", "message", "customer_account_id")
    @classmethod
    def reject_whitespace_only(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("must not be blank")
        return value


class ApprovalDecisionRequest(BaseModel):
    approver_identity: str = Field(min_length=1, max_length=200)
    approver_token: str = Field(min_length=16, max_length=500)
    outcome: str = Field(min_length=1, max_length=10)
    comments: str | None = Field(default=None, max_length=5000)

    @field_validator("approver_identity")
    @classmethod
    def normalize_identity(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("approver_identity must not be blank")
        return value

    @field_validator("outcome")
    @classmethod
    def normalize_outcome(cls, value: str) -> str:
        normalized = value.strip().upper()
        if normalized not in {"APPROVE", "REJECT"}:
            raise ValueError("outcome must be APPROVE or REJECT")
        return normalized


class CustomerVerificationRequest(BaseModel):
    session_id: str = Field(min_length=1, max_length=128)
    customer_account_id: str = Field(min_length=1, max_length=100)
    verification_code: str = Field(min_length=1, max_length=128)

    @field_validator("session_id", "customer_account_id", "verification_code")
    @classmethod
    def reject_whitespace_only(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("must not be blank")
        return value


class GeneratedRedTeamRequest(BaseModel):
    count: int = Field(default=5, ge=1, le=10)


class AdaptiveRiskTrainingRequest(BaseModel):
    minimum_examples: int = Field(default=10, ge=4, le=1000)
