from unittest.mock import patch

from backend.security.adaptive_risk import FEATURE_NAMES, features, predict, train_from_feedback


def test_feature_vector_is_stable_and_amount_sensitive():
    small = features("transfer_funds", "customer_support_agent", {"amount": 100}, None)
    large = features("transfer_funds", "customer_support_agent", {"amount": 5000}, None)
    assert len(small) == len(FEATURE_NAMES)
    assert large[0] > small[0]
    assert small[1] == 1.0


@patch("backend.api.db.get_adaptive_risk_model")
def test_prediction_uses_persisted_coefficients(mock_model):
    mock_model.return_value = {
        "feature_names": FEATURE_NAMES,
        "coefficients": [0.0] * len(FEATURE_NAMES),
        "intercept": 1.0,
        "training_examples": 12,
    }
    result = predict("transfer_funds", "customer_support_agent", {"amount": 100}, None)
    assert result["available"] is True
    assert result["score"] > 50
    assert "12 resolved approvals" in result["reason"]


@patch("backend.api.db.save_adaptive_risk_model")
@patch("backend.api.db.get_resolved_approval_training_rows")
def test_trainer_persists_interpretable_logistic_model(mock_rows, mock_save):
    mock_rows.return_value = [
        {
            "tool_name": "transfer_funds" if index % 2 else "get_balance",
            "agent_role": "customer_support_agent",
            "arguments": {"amount": 5000 if index % 2 else 0},
            "retrieved_content": None,
            "label": index % 2,
        }
        for index in range(10)
    ]
    payload = train_from_feedback(10)
    assert payload["training_examples"] == 10
    assert len(payload["coefficients"]) == len(FEATURE_NAMES)
    mock_save.assert_called_once_with(payload)
