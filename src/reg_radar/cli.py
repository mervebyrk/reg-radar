"""Command-line interface for RegRadar (company-tailored digest, live fetch, diff, CI automation)."""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import date
from pathlib import Path

from reg_radar.config import load_dotenv
from reg_radar.ingestion.resmi_gazete import ResmiGazeteClient, load_demo_issue
from reg_radar.models import CompanyProfile, SectorId
from reg_radar.notify.webhooks import format_digest_markdown, send_notifications
from reg_radar.providers.base import create_provider
from reg_radar.rag.impact_agent import ImpactAgent, filter_report_items


def _cmd_digest(args: argparse.Namespace) -> int:
    if args.live:
        target = date.fromisoformat(args.date) if args.date else date.today()
        with ResmiGazeteClient() as client:
            issue = client.fetch_daily_issue(target, max_entries=args.max_entries)
    else:
        issue = load_demo_issue(args.date)

    company_profile: CompanyProfile | None = None
    if args.profile:
        profile_path = Path(args.profile)
        company_profile = CompanyProfile.model_validate_json(
            profile_path.read_text(encoding="utf-8")
        )

    provider = create_provider(
        args.provider,
        model=args.model,
        base_url=args.base_url,
    )
    agent = ImpactAgent(provider=provider)
    report = agent.analyze(
        issue,
        SectorId(args.sector),
        company_profile=company_profile,
        output_language=args.lang,
    )

    if args.direction != "all" or args.min_relevance > 0:
        report.action_items = filter_report_items(
            report,
            direction=args.direction,
            min_relevance=args.min_relevance,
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
        description="Citation-verified regulatory monitoring & company impact filter CLI.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    digest = sub.add_parser("digest", help="Generate a company-tailored regulatory impact digest.")
    digest.add_argument(
        "--sector",
        choices=[s.value for s in SectorId],
        default=os.getenv("DEFAULT_SECTOR", "fintech"),
        help="Target industry sector profile (ignored if --profile is provided).",
    )
    digest.add_argument(
        "--profile",
        default=None,
        help="Path to a CompanyProfile JSON file (e.g., data/demo/company_profile.json).",
    )
    digest.add_argument(
        "--direction",
        choices=["all", "risk", "opportunity", "neutral"],
        default="all",
        help="Filter output to risks (burdens), opportunities (benefits), neutral, or all.",
    )
    digest.add_argument(
        "--min-relevance",
        type=int,
        default=0,
        help="Minimum company relevance score (0-100) to include.",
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
