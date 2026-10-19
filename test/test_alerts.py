from unittest.mock import patch

from backend.security.alerts import notify_security_alert


@patch("backend.security.alerts.requests.post")
def test_block_alert_is_sent_to_configured_webhook(mock_post, monkeypatch):
    monkeypatch.setenv("AGENTGUARD_ALERT_WEBHOOK_URL", "https://alerts.example.test/hook")
    notify_security_alert(7, "BLOCK", 1.0, "transfer_funds", "policy blocked")
    mock_post.assert_called_once()
    assert mock_post.call_args.kwargs["json"]["decision_id"] == 7


@patch("backend.security.alerts.requests.post")
def test_low_risk_review_does_not_send_alert(mock_post, monkeypatch):
    monkeypatch.setenv("AGENTGUARD_ALERT_WEBHOOK_URL", "https://alerts.example.test/hook")
    notify_security_alert(7, "REVIEW", 0.2, "get_balance", "normal review")
    mock_post.assert_not_called()
