"""Deterministic Citation Verifier & Abstention Guardrails (Hallucination Shield)."""

from __future__ import annotations

import difflib
import re

from reg_radar.ingestion.parser import turkish_lower
from reg_radar.models import (
    CitationVerification,
    GazetteEntry,
    GazetteIssue,
    ImpactReport,
    PolicyGapReport,
    VerificationStatus,
)

# Strip quotes, punctuation noise, and collapse whitespace for deterministic quote grounding
PUNCT_NORM_RE = re.compile(r"[\"'“”‘’`´«»]+")
WHITESPACE_RE = re.compile(r"\s+")
DASH_RE = re.compile(r"[–—−]")


def normalize_for_matching(text: str) -> str:
    """Normalize Turkish/English legal text for resilient deterministic substring matching."""
    text = turkish_lower(text)
    text = DASH_RE.sub("-", text)
    text = PUNCT_NORM_RE.sub("", text)
    text = WHITESPACE_RE.sub(" ", text).strip()
    return text


def _best_sliding_window_match(
    norm_quote: str,
    norm_source: str,
) -> tuple[float, str]:
    """Find the closest window in ``norm_source`` matching ``norm_quote`` using word spans."""
    quote_words = norm_quote.split()
    source_words = norm_source.split()
    if not quote_words or not source_words:
        return 0.0, ""

    q_len = len(quote_words)
    if len(source_words) <= q_len:
        score = difflib.SequenceMatcher(a=norm_quote, b=norm_source, autojunk=False).ratio()
        return round(score, 4), norm_source

    # Candidate start indices: positions where at least one distinctive quote word appears
    quote_set = {w for w in quote_words if len(w) >= 4} or set(quote_words)
    candidate_starts: set[int] = set()
    for idx, word in enumerate(source_words):
        if word in quote_set:
            start = max(0, idx - 2)
            candidate_starts.add(start)

    if not candidate_starts:
        # Fallback coarse sweep if no distinctive words overlapped
        step = max(1, q_len // 2)
        candidate_starts = set(range(0, max(1, len(source_words) - q_len + 1), step))

    best_score = 0.0
    best_excerpt = ""
    window_sizes = sorted({max(1, q_len - 2), q_len, q_len + 2})

    for start in sorted(candidate_starts):
        for w_size in window_sizes:
            end = min(len(source_words), start + w_size)
            window = " ".join(source_words[start:end])
            score = difflib.SequenceMatcher(a=norm_quote, b=window, autojunk=False).ratio()
            if score > best_score:
                best_score = score
                best_excerpt = window
                if best_score >= 0.98:
                    return round(best_score, 4), best_excerpt

    return round(best_score, 4), best_excerpt


def verify_quote_against_text(
    quote: str,
    source_text: str,
    *,
    fuzzy_threshold: float = 0.84,
    min_quote_chars: int = 12,
) -> CitationVerification:
    """Deterministically verify that ``quote`` is grounded inside ``source_text``."""
    norm_quote = normalize_for_matching(quote)
    norm_source = normalize_for_matching(source_text)

    if len(norm_quote) < min_quote_chars:
        return CitationVerification(
            status=VerificationStatus.UNVERIFIED,
            match_score=0.0,
            warning=f"Quote is too short ({len(norm_quote)} chars) for reliable grounding.",
        )

    if not norm_source:
        return CitationVerification(
            status=VerificationStatus.UNVERIFIED,
            match_score=0.0,
            warning="Source text is empty.",
        )

    # 1. Exact normalized substring match
    pos = norm_source.find(norm_quote)
    if pos != -1:
        return CitationVerification(
            status=VerificationStatus.VERIFIED_EXACT,
            match_score=1.0,
            matched_excerpt=norm_source[pos : pos + len(norm_quote)],
        )

    # 2. Sliding-window fuzzy match (handles minor OCR/punctuation differences)
    score, excerpt = _best_sliding_window_match(norm_quote, norm_source)
    if score >= fuzzy_threshold:
        return CitationVerification(
            status=VerificationStatus.VERIFIED_FUZZY,
            match_score=score,
            matched_excerpt=excerpt,
            warning=f"Fuzzy quote match ({score:.0%}); verify exact punctuation against source.",
        )

    return CitationVerification(
        status=VerificationStatus.UNVERIFIED,
        match_score=score,
        matched_excerpt=excerpt or None,
        warning=(
            f"Potential hallucination: quote not found in source text "
            f"(best similarity: {score:.0%}, threshold: {fuzzy_threshold:.0%})."
        ),
    )


def verify_source_ref_against_issue(source_ref: str, issue: GazetteIssue) -> tuple[bool, str | None]:
    """Validate that a citation reference cites the active issue number or issue date."""
    if not source_ref.strip():
        return False, "Missing mandatory source_ref (Resmî Gazete Date / Issue / Article)."

    ref_lower = turkish_lower(source_ref)
    date_tr = issue.issue_date.strftime("%d.%m.%Y")
    date_iso = issue.issue_date.isoformat()
    has_issue_anchor = (
        issue.issue_number in source_ref or date_tr in source_ref or date_iso in source_ref
    )
    # Support merged multi-day range issues such as "33470–33472"
    if not has_issue_anchor and "–" in issue.issue_number:
        parts = issue.issue_number.split("–", 1)
        if parts[0].isdigit() and parts[1].isdigit():
            lo, hi = int(parts[0]), int(parts[1])
            cited_nums = [int(n) for n in re.findall(r"\b(\d{4,6})\b", source_ref)]
            if any(lo <= num <= hi for num in cited_nums):
                has_issue_anchor = True
    if not has_issue_anchor:
        return (
            False,
            f"source_ref '{source_ref}' does not match active issue "
            f"(expected issue {issue.issue_number} or date {date_tr}).",
        )

    has_article_anchor = any(
        token in ref_lower for token in ("madde", "article", "ek ", "geçici", "karar", "fıkra")
    )
    if not has_article_anchor:
        return (
            False,
            f"source_ref '{source_ref}' is missing an article/clause anchor (e.g., 'MADDE 5').",
        )

    return True, None


def verify_quote_against_entries(
    quote: str,
    entries: list[GazetteEntry],
    *,
    preferred_entry_id: str | None = None,
    fuzzy_threshold: float = 0.84,
) -> CitationVerification:
    """Verify a quote against all entries in a GazetteIssue, preferring ``preferred_entry_id``."""
    ordered = list(entries)
    if preferred_entry_id:
        ordered.sort(key=lambda e: 0 if e.entry_id == preferred_entry_id else 1)

    best: CitationVerification | None = None
    for entry in ordered:
        searchable = "\n".join(
            part for part in [entry.title, entry.raw_text, *(a.text for a in entry.articles)] if part
        )
        result = verify_quote_against_text(
            quote, searchable, fuzzy_threshold=fuzzy_threshold
        )
        result.matched_entry_id = entry.entry_id if result.status != VerificationStatus.UNVERIFIED else None

        if result.status == VerificationStatus.VERIFIED_EXACT:
            return result
        if best is None or result.match_score > best.match_score:
            best = result

    return best or CitationVerification(
        status=VerificationStatus.UNVERIFIED,
        match_score=0.0,
        warning="No source entries available for citation verification.",
    )


def verify_impact_report(
    report: ImpactReport,
    issue: GazetteIssue,
    *,
    fuzzy_threshold: float = 0.84,
) -> ImpactReport:
    """Run deterministic hallucination-shield checks on every action item in an ImpactReport."""
    if report.abstained or not report.action_items:
        report.verification_rate = 1.0
        for item in report.action_items:
            item.verification = CitationVerification(
                status=VerificationStatus.ABSTAINED, match_score=1.0
            )
        return report

    verified_count = 0
    for item in report.action_items:
        quote_check = verify_quote_against_entries(
            item.quote,
            issue.entries,
            preferred_entry_id=item.entry_id or None,
            fuzzy_threshold=fuzzy_threshold,
        )
        ref_ok, ref_warning = verify_source_ref_against_issue(item.source_ref, issue)
        if not ref_ok:
            # Downgrade unanchored citations so fabricated issue numbers are flagged
            quote_check.status = VerificationStatus.UNVERIFIED
            quote_check.warning = (
                f"{quote_check.warning} | {ref_warning}" if quote_check.warning else ref_warning
            )

        item.verification = quote_check
        if quote_check.matched_entry_id and not item.entry_id:
            item.entry_id = quote_check.matched_entry_id
        if quote_check.status in {
            VerificationStatus.VERIFIED_EXACT,
            VerificationStatus.VERIFIED_FUZZY,
        }:
            verified_count += 1

    report.verification_rate = round(verified_count / len(report.action_items), 4)
    return report


def verify_policy_gap_report(
    report: PolicyGapReport,
    policy_text: str,
    issue: GazetteIssue,
    *,
    fuzzy_threshold: float = 0.82,
) -> PolicyGapReport:
    """Verify both sides of a PolicyGapReport: internal policy excerpt AND Official Gazette quote."""
    if report.abstained or not report.conflicts:
        return report

    for conflict in report.conflicts:
        conflict.policy_verification = verify_quote_against_text(
            conflict.policy_excerpt,
            policy_text,
            fuzzy_threshold=fuzzy_threshold,
        )
        reg_check = verify_quote_against_entries(
            conflict.regulation_quote,
            issue.entries,
            fuzzy_threshold=fuzzy_threshold,
        )
        ref_ok, ref_warning = verify_source_ref_against_issue(conflict.source_ref, issue)
        if not ref_ok:
            reg_check.status = VerificationStatus.UNVERIFIED
            reg_check.warning = (
                f"{reg_check.warning} | {ref_warning}" if reg_check.warning else ref_warning
            )
        conflict.regulation_verification = reg_check

    return report
