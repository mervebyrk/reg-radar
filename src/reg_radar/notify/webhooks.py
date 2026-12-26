"""Zero-server daily digest webhook notifications for Slack, Discord, and Telegram."""

from __future__ import annotations

import os

import httpx

from reg_radar.models import (
    SECTOR_PROFILES,
    ImpactDirection,
    ImpactReport,
    VerificationStatus,
)


def format_digest_markdown(report: ImpactReport) -> str:
    """Render an ImpactReport into a compact, citation-verified Markdown digest grouped by Risk vs Opportunity."""
    profile = SECTOR_PROFILES[report.sector]
    sector_label = profile.name_en if report.output_language == "en" else profile.name_tr
    company_label = report.company_name or sector_label
    lines = [
        f"📡 *RegRadar Daily Digest* — `{report.issue_date.isoformat()}` (Issue `{report.issue_number}`)",
        f"*Company:* {company_label} | *Risks:* 🔴 `{report.risk_count}` | *Opportunities:* 🟢 `{report.opportunity_count}` | *Filtered Noise:* `{report.filtered_out_count}`",
        f"*Provider:* `{report.provider_name}` | *Citation Verification:* `{report.verification_rate:.0%}`",
        "",
        report.summary,
    ]

    if report.abstained:
        lines.extend(["", f"ℹ️ _Abstention:_ {report.abstention_reason or 'No relevant updates.'}"])
    else:
        grouped = [
            ("🔴 *Risks & Compliance Burdens*", ImpactDirection.RISK),
            ("🟢 *Opportunities & Benefits*", ImpactDirection.OPPORTUNITY),
            ("⚪ *Informational / Neutral*", ImpactDirection.NEUTRAL),
        ]
        for header, direction in grouped:
            bucket = [i for i in report.action_items if i.impact_direction == direction]
            if not bucket:
                continue
            lines.extend(["", header])
            for idx, item in enumerate(bucket, start=1):
                badge = (
                    "✅"
                    if item.verification
                    and item.verification.status
                    in {VerificationStatus.VERIFIED_EXACT, VerificationStatus.VERIFIED_FUZZY}
                    else "⚠️"
                )
                deadline_str = f" | ⏰ `{item.deadline}`" if item.deadline else ""
                lines.append(
                    f"{idx}. {badge} *{item.title}* (`{item.relevance_score}/100` | `{item.severity.upper()}`{deadline_str})"
                )
                if item.company_rationale:
                    lines.append(f"   • _Why it matters:_ {item.company_rationale}")
                lines.append(f"   • _Citation:_ `{item.source_ref}`")
                quote_display = (
                    item.quote
                    if len(item.quote) <= 450
                    else item.quote[:450].rsplit(" ", 1)[0] + "..."
                )
                lines.append(f'   • _Quote:_ "{quote_display}"')

    lines.extend(["", f"_{report.disclaimer}_"])
    return "\n".join(lines)


def send_slack_webhook(
    webhook_url: str,
    report: ImpactReport,
    *,
    client: httpx.Client | None = None,
) -> bool:
    """Send a formatted digest payload to a Slack Incoming Webhook."""
    text = format_digest_markdown(report)
    payload = {
        "text": text,
        "blocks": [
            {
                "type": "section",
                "text": {"type": "mrkdwn", "text": text[:2900]},
            }
        ],
    }
    if client is not None:
        resp = client.post(webhook_url, json=payload)
        resp.raise_for_status()
        return True
    with httpx.Client(timeout=15.0) as http:
        resp = http.post(webhook_url, json=payload)
        resp.raise_for_status()
        return True


def send_discord_webhook(
    webhook_url: str,
    report: ImpactReport,
    *,
    client: httpx.Client | None = None,
) -> bool:
    """Send a formatted digest payload to a Discord Webhook."""
    # Discord uses **bold** instead of Slack's *bold*
    content = format_digest_markdown(report).replace("*", "**")
    payload = {"content": content[:1950]}
    if client is not None:
        resp = client.post(webhook_url, json=payload)
        resp.raise_for_status()
        return True
    with httpx.Client(timeout=15.0) as http:
        resp = http.post(webhook_url, json=payload)
        resp.raise_for_status()
        return True


def send_telegram_message(
    bot_token: str,
    chat_id: str,
    report: ImpactReport,
    *,
    client: httpx.Client | None = None,
) -> bool:
    """Send a formatted digest message via Telegram Bot API."""
    url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
    payload = {
        "chat_id": chat_id,
        "text": format_digest_markdown(report)[:4000],
        "parse_mode": "Markdown",
        "disable_web_page_preview": True,
    }
    if client is not None:
        resp = client.post(url, json=payload)
        resp.raise_for_status()
        return True
    with httpx.Client(timeout=15.0) as http:
        resp = http.post(url, json=payload)
        resp.raise_for_status()
        return True


def send_notifications(
    report: ImpactReport,
    *,
    slack_webhook_url: str | None = None,
    discord_webhook_url: str | None = None,
    telegram_bot_token: str | None = None,
    telegram_chat_id: str | None = None,
) -> dict[str, bool]:
    """Dispatch notifications to all configured channels (env vars or explicit args)."""
    slack_url = slack_webhook_url or os.getenv("SLACK_WEBHOOK_URL", "")
    discord_url = discord_webhook_url or os.getenv("DISCORD_WEBHOOK_URL", "")
    tg_token = telegram_bot_token or os.getenv("TELEGRAM_BOT_TOKEN", "")
    tg_chat = telegram_chat_id or os.getenv("TELEGRAM_CHAT_ID", "")

    results: dict[str, bool] = {}
    if slack_url:
        results["slack"] = send_slack_webhook(slack_url, report)
    if discord_url:
        results["discord"] = send_discord_webhook(discord_url, report)
    if tg_token and tg_chat:
        results["telegram"] = send_telegram_message(tg_token, tg_chat, report)
    return results
