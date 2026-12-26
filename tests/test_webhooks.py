"""Unit tests for Slack, Discord, and Telegram digest notifications."""

import httpx

from reg_radar.ingestion.resmi_gazete import load_demo_issue
from reg_radar.models import SectorId
from reg_radar.notify.webhooks import (
    format_digest_markdown,
    send_discord_webhook,
    send_slack_webhook,
    send_telegram_message,
)
from reg_radar.rag.impact_agent import ImpactAgent


def test_webhook_format_and_dispatch_mocked() -> None:
    issue = load_demo_issue("2026-03-18")
    report = ImpactAgent(provider=None).analyze(issue, SectorId.FINTECH, output_language="en")

    md = format_digest_markdown(report)
    assert "RegRadar Daily Digest" in md
    assert "33199" in md
    assert "Legal Disclaimer" in md

    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        return httpx.Response(200, json={"ok": True})

    mock_http = httpx.Client(transport=httpx.MockTransport(handler))
    assert send_slack_webhook("https://hooks.slack.test/abc", report, client=mock_http)
    assert send_discord_webhook("https://discord.test/webhook", report, client=mock_http)
    assert send_telegram_message("fake-token", "12345", report, client=mock_http)
    assert len(calls) == 3
