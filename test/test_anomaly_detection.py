from datetime import datetime
from unittest.mock import patch

from backend.security.anomaly_detection.isolation_forest import (
    MAX_REVIEW_SCORE,
    MIN_REVIEW_SCORE,
    features,
    predict,
)
from backend.security.risk_engine.risk_engine import evaluate
from backend.security.schemas import LayerResult, Role, ToolCall


def _call(tool_name="get_balance", arguments=None):
    return ToolCall(
        session_id="anomaly-test",
        agent_role=Role.CUSTOMER_SUPPORT_AGENT,
        tool_name=tool_name,
        arguments=arguments or {},
        timestamp=datetime(2026, 10, 20, 12, 0, 0),
    )


def test_features_are_bounded_and_have_expected_shape():
    vector = features(_call("transfer_funds", {"amount": 10**20}))
    assert len(vector) == 10
    assert all(0.0 <= value <= 1.0 for value in vector)


def test_unavailable_anomaly_model_fails_open_to_existing_risk_signals():
    with patch(
        "backend.security.anomaly_detection.isolation_forest._model",
        side_effect=ImportError("sklearn unavailable"),
    ):
        prediction = predict(_call())
    assert prediction["available"] is False
    assert prediction["score"] == 0.0


def test_isolation_forest_prediction_is_available_when_dependency_is_installed():
    prediction = predict(_call("transfer_funds", {"amount": 9_999_999}))
    assert prediction["available"] is True
    assert 0.0 <= prediction["score"] <= MAX_REVIEW_SCORE


def test_anomaly_adjustment_is_capped_below_block_threshold():
    clean_classifier = LayerResult("attack_classifier", True, 0.0, "clean")
    with patch("backend.security.risk_engine.risk_engine.check_injection", return_value=clean_classifier), patch(
        "backend.security.risk_engine.risk_engine._anomaly_signal",
        return_value=(MAX_REVIEW_SCORE, "forced anomaly"),
    ), patch(
        "backend.security.risk_engine.risk_engine._cross_session_destination_signal",
        return_value=(0.0, "none"),
    ), patch(
        "backend.security.risk_engine.risk_engine._adaptive_feedback_signal",
        return_value=(0.0, "none"),
    ):
        result = evaluate(_call())
    assert MIN_REVIEW_SCORE <= result.risk_contribution <= MAX_REVIEW_SCORE
    assert result.risk_contribution < 75.0
