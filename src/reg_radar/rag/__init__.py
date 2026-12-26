"""Citation-verified RAG agents, policy gap checker, and hallucination shield guardrails."""

from reg_radar.rag.guardrails import (
    normalize_for_matching,
    verify_impact_report,
    verify_policy_gap_report,
    verify_quote_against_entries,
    verify_quote_against_text,
    verify_source_ref_against_issue,
)
from reg_radar.rag.impact_agent import ImpactAgent, filter_entries_for_sector
from reg_radar.rag.policy_gap import PolicyGapAnalyzer

__all__ = [
    "ImpactAgent",
    "PolicyGapAnalyzer",
    "filter_entries_for_sector",
    "normalize_for_matching",
    "verify_impact_report",
    "verify_policy_gap_report",
    "verify_quote_against_entries",
    "verify_quote_against_text",
    "verify_source_ref_against_issue",
]
