"""Command-line interface for RegRadar (daily digest, live fetch, diff, and CI automation)."""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import date

from reg_radar.config import load_dotenv
from reg_radar.ingestion.resmi_gazete import ResmiGazeteClient, load_demo_issue
from reg_radar.models import SectorId
from reg_radar.notify.webhooks import format_digest_markdown, send_notifications
from reg_radar.providers.base import create_provider
from reg_radar.rag.impact_agent import ImpactAgent


def _cmd_digest(args: argparse.Namespace) -> int:
    if args.live:
        target = date.fromisoformat(args.date) if args.date else date.today()
        with ResmiGazeteClient() as client:
            issue = client.fetch_daily_issue(target, max_entries=args.max_entries)
    else:
        issue = load_demo_issue(args.date)

    provider = create_provider(
        args.provider,
        model=args.model,
        base_url=args.base_url,
    )
    agent = ImpactAgent(provider=provider)
    report = agent.analyze(
        issue,
        SectorId(args.sector),
        output_language=args.lang,
    )

    if args.format == "json":
        print(report.model_dump_json(indent=2))
    else:
        print(format_digest_markdown(report))

    if args.notify:
        sent = send_notifications(report)
        if sent:
            print(f"\nNotifications sent: {json.dumps(sent)}", file=sys.stderr)
        else:
            print("\nNo webhook URLs configured; skipping notification.", file=sys.stderr)

    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="reg-radar",
        description="Citation-verified regulatory monitoring & Official Gazette diff CLI.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    digest = sub.add_parser("digest", help="Generate a sectoral regulatory impact digest.")
    digest.add_argument(
        "--sector",
        choices=[s.value for s in SectorId],
        default=os.getenv("DEFAULT_SECTOR", "fintech"),
        help="Target industry sector profile.",
    )
    digest.add_argument(
        "--date",
        default=None,
        help="ISO date YYYY-MM-DD (defaults to latest demo issue or today in --live mode).",
    )
    digest.add_argument(
        "--live",
        action="store_true",
        help="Fetch live issue from resmigazete.gov.tr instead of offline demo dataset.",
    )
    digest.add_argument(
        "--max-entries",
        type=int,
        default=12,
        help="Maximum entries to fetch in --live mode.",
    )
    digest.add_argument(
        "--provider",
        default=os.getenv("LLM_PROVIDER", "demo"),
        choices=["demo", "ollama", "openai", "anthropic", "grok", "gemini"],
        help="LLM backend (demo requires zero API keys; ollama runs 100% locally).",
    )
    digest.add_argument("--model", default=None, help="Override provider model name.")
    digest.add_argument("--base-url", default=None, help="Override provider base URL.")
    digest.add_argument(
        "--lang",
        default=os.getenv("OUTPUT_LANGUAGE", "en"),
        choices=["en", "tr"],
        help="Output summary language (quotes always stay verbatim).",
    )
    digest.add_argument(
        "--format",
        default="markdown",
        choices=["markdown", "json"],
        help="Output format.",
    )
    digest.add_argument(
        "--notify",
        action="store_true",
        help="Send digest to configured Slack/Discord/Telegram webhooks.",
    )
    digest.set_defaults(func=_cmd_digest)

    return parser


def main(argv: list[str] | None = None) -> int:
    load_dotenv()
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
