"""Optional FastMCP server exposing RegRadar tools to AI assistants (Claude, Cursor, Gemini CLI).

Install optional extra: ``pip install "reg-radar[mcp]"``
Run via stdio: ``python -m reg_radar.mcp_server``
"""

from __future__ import annotations

from datetime import date
from typing import Literal

from reg_radar.diff.article_diff import compute_article_diff
from reg_radar.ingestion.resmi_gazete import ResmiGazeteClient, load_demo_issue
from reg_radar.models import SectorId
from reg_radar.rag.impact_agent import ImpactAgent
from reg_radar.rag.policy_gap import PolicyGapAnalyzer


def create_mcp_server():
    """Build and return a configured FastMCP server instance."""
    try:
        from fastmcp import FastMCP  # type: ignore[import-not-found]
    except ImportError as exc:
        raise ImportError(
            "FastMCP is not installed. Install with: pip install 'reg-radar[mcp]'"
        ) from exc

    mcp = FastMCP(name="RegRadar")

    @mcp.tool
    def get_sector_impact_digest(
        sector: str = "fintech",
        issue_date: str | None = None,
        use_live: bool = False,
        language: Literal["en", "tr"] = "en",
    ) -> dict:
        """Analyze a daily Official Gazette issue for a sector with deterministic citation verification."""
        if use_live:
            target_date = date.fromisoformat(issue_date) if issue_date else date.today()
            with ResmiGazeteClient() as client:
                issue = client.fetch_daily_issue(target_date)
        else:
            issue = load_demo_issue(issue_date)

        agent = ImpactAgent(provider=None)
        report = agent.analyze(issue, SectorId(sector), output_language=language)
        return report.model_dump(mode="json")

    @mcp.tool
    def diff_regulatory_article(
        old_text: str,
        new_text: str,
        article_label: str = "MADDE 1",
        regulation_title: str = "",
        language: Literal["en", "tr"] = "en",
    ) -> dict:
        """Compute a GitHub-style line and inline word diff between old and amended legal text."""
        diff = compute_article_diff(
            old_text,
            new_text,
            article_label=article_label,
            regulation_title=regulation_title,
            summary_language=language,
        )
        return diff.model_dump(mode="json")

    @mcp.tool
    def check_policy_gaps(
        policy_text: str,
        issue_date: str | None = None,
        policy_filename: str = "internal_policy.md",
        language: Literal["en", "tr"] = "en",
    ) -> dict:
        """Compare an internal corporate policy against an Official Gazette issue for conflicts."""
        issue = load_demo_issue(issue_date)
        analyzer = PolicyGapAnalyzer(provider=None)
        report = analyzer.analyze(
            policy_text,
            issue,
            policy_filename=policy_filename,
            output_language=language,
        )
        return report.model_dump(mode="json")

    return mcp


if __name__ == "__main__":
    server = create_mcp_server()
    server.run(transport="stdio")
