"""Citation-verified RAG agents, policy gap checker, and hallucination shield guardrails."""

from reg_radar.rag.guardrails import (
    normalize_for_matching,
    verify_impact_report,
    verify_policy_gap_report,
    verify_quote_against_entries,
    verify_quote_against_text,
    verify_source_ref_against_issue,
)
from reg_radar.rag.impact_agent import (
    ImpactAgent,
    classify_impact_direction,
    filter_entries_for_profile,
    filter_entries_for_sector,
    filter_report_items,
)
from reg_radar.rag.policy_gap import PolicyGapAnalyzer

__all__ = [
    "ImpactAgent",
    "PolicyGapAnalyzer",
    "classify_impact_direction",
    "filter_entries_for_profile",
    "filter_entries_for_sector",
    "filter_report_items",
    "normalize_for_matching",
    "verify_impact_report",
    "verify_policy_gap_report",
    "verify_quote_against_entries",
    "verify_quote_against_text",
    "verify_source_ref_against_issue",
]
