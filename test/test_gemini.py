"""Opt-in smoke test for the external Gemini API.

Normal pytest runs stay offline and deterministic. To run this integration
check explicitly, set AGENTGUARD_RUN_LIVE_GEMINI_TESTS=1 and GEMINI_API_KEY.
"""

import os

import pytest


RUN_LIVE_GEMINI_TESTS = os.getenv("AGENTGUARD_RUN_LIVE_GEMINI_TESTS") == "1"
pytestmark = pytest.mark.skipif(
    not RUN_LIVE_GEMINI_TESTS,
    reason="Live Gemini check is opt-in; set AGENTGUARD_RUN_LIVE_GEMINI_TESTS=1",
)


def test_gemini_api_smoke():
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        pytest.skip("GEMINI_API_KEY is not configured")

    from google import genai

    client = genai.Client(api_key=api_key)
    response = client.models.generate_content(
        model="gemini-3.1-flash-lite",
        contents="Say hello in one short sentence.",
    )
    assert response.text and response.text.strip()
