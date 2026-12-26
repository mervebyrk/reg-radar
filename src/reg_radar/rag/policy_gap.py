"""Internal Policy Gap & Conflict Analyzer against Official Gazette regulatory updates."""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, Field

from reg_radar.ingestion.parser import split_policy_sections, turkish_lower
from reg_radar.models import (
    GazetteIssue,
    PolicyConflict,
    PolicyGapReport,
)
from reg_radar.providers.base import LLMProvider
from reg_radar.rag.guardrails import verify_policy_gap_report


class _PolicyConflictDraft(BaseModel):
    """LLM-generated policy conflict schema (dual verification runs deterministically afterward)."""

    policy_section: str = Field(description="Heading or paragraph reference in the internal policy.")
    policy_excerpt: str = Field(
        description="Verbatim excerpt from the user's uploaded policy that may conflict."
    )
    regulation_quote: str = Field(
        description="Verbatim quote from the Official Gazette entry that creates the conflict."
    )
    source_ref: str = Field(
        description="Mandatory Official Gazette citation (Date / Issue / Article)."
    )
    risk_level: Literal["high", "medium", "low"] = "medium"
    explanation: str = Field(description="Why the internal policy clause conflicts or falls short.")
    recommended_update: str = Field(description="Concrete wording or process change to close the gap.")


class _LLMPolicyGapDraft(BaseModel):
    """Structured schema requested from cloud/local LLM providers for policy gap checks."""

    overall_status: Literal["conflicts_found", "aligned", "insufficient_evidence"]
    summary: str
    conflicts: list[_PolicyConflictDraft] = Field(default_factory=list)
    abstained: bool = False
    abstention_reason: str | None = None


# Heuristic rules used exclusively in zero-API-key Demo mode to demonstrate real gap detection
_DEMO_GAP_RULES = [
    {
        "topic": "cross_border_kvkk",
        "policy_terms": ["yurt dışına", "standart sözleşme", "açık rıza", "cross-border", "yurt dışı"],
        "reg_terms": ["standart sözleşme", "beş iş günü", "kuruma bildirilir", "yurt dışına"],
        "risk": "high",
        "explanation_en": (
            "Your internal privacy notice relies solely on explicit consent or a 30-day notification "
            "window for cross-border data transfers, whereas the updated KVKK regulation mandates "
            "notifying the Authority within 5 business days of signing Standard Contractual Clauses."
        ),
        "explanation_tr": (
            "İç aydınlatma metniniz yurt dışına veri aktarımında yalnızca açık rızaya veya uzun "
            "bildirim sürelerine dayanıyor; oysa güncel KVKK düzenlemesi standart sözleşmelerin "
            "imzalanmasından itibaren beş iş günü içinde Kuruma bildirilmesini zorunlu kılıyor."
        ),
        "update_en": (
            "Update the International Data Transfers section to include Standard Contractual Clauses "
            "(SCCs) and an internal 5-business-day KVKK notification workflow."
        ),
        "update_tr": (
            "Yurt Dışına Veri Aktarımı bölümüne Standart Sözleşme mekanizmasını ve imza sonrası "
            "5 iş günü içinde KVKK bildirim sürecini ekleyin."
        ),
    },
    {
        "topic": "withdrawal_refund_ecommerce",
        "policy_terms": ["cayma hakkı", "iade", "14 gün", "kargo ücreti", "withdrawal", "refund"],
        "reg_terms": ["cayma hakkı", "iade", "on dört gün", "kargo", "mesafeli"],
        "risk": "high",
        "explanation_en": (
            "Your distance sales agreement shifts return shipping costs unconditionally to the "
            "consumer or cites outdated refund timelines that conflict with the amended Distance "
            "Contracts Regulation."
        ),
        "explanation_tr": (
            "Mesafeli satış sözleşmenizdeki iade kargo masrafı ve bedel iadesi hükümleri, "
            "Mesafeli Sözleşmeler Yönetmeliği'ndeki güncel tüketici lehine değişikliklerle çelişiyor."
        ),
        "update_en": (
            "Revise the Right of Withdrawal & Refund clause to align refund timelines and carrier "
            "return cost allocation with the amended regulation."
        ),
        "update_tr": (
            "Cayma Hakkı ve İade maddesini güncel yönetmelikteki iade süresi ve kargo masrafı "
            "kurallarına göre revize edin."
        ),
    },
    {
        "topic": "fintech_security_tcmb",
        "policy_terms": [
            "kimlik doğrulama",
            "bilgi sistemleri",
            "bulut",
            "olay bildirimi",
            "incident",
            "authentication",
            "log",
            "kayıt",
        ],
        "reg_terms": ["bilgi sistemleri", "kimlik doğrulama", "olay bildirimi", "ödeme", "tcmb", "24 saat"],
        "risk": "high",
        "explanation_en": (
            "Your internal security/payments policy references a longer incident reporting window "
            "or single-factor verification that conflicts with the updated TCMB payment & "
            "information systems security requirements."
        ),
        "explanation_tr": (
            "İç güvenlik/ödeme politikanızdaki olay bildirim süresi veya doğrulama kuralları, "
            "TCMB'nin güncellenmiş ödeme ve bilgi sistemleri güvenliği hükümleriyle çelişiyor."
        ),
        "update_en": (
            "Mandate strong two-factor authentication and tighten critical security incident "
            "notification SLAs to meet the updated regulatory threshold."
        ),
        "update_tr": (
            "Güçlü iki faktörlü kimlik doğrulamayı zorunlu kılın ve kritik siber olay bildirim "
            "SLA süresini güncel mevzuat eşiğine çekin."
        ),
    },
]


def _pick_sentence(text: str, keywords: list[str], max_chars: int = 1200) -> str:
    """Select complete verbatim sentence(s) matching keywords without mid-sentence truncation."""
    sentences = [s.strip() for s in re.split(r"(?<=[.])\s+", text.strip()) if len(s.strip()) >= 20]
    for sent in sentences:
        low = turkish_lower(sent)
        if any(k in low for k in keywords):
            return sent if len(sent) <= max_chars else sent
    first = sentences[0] if sentences else text.strip()
    return first


def _build_demo_policy_gap_report(
    policy_text: str,
    policy_filename: str,
    issue: GazetteIssue,
    output_language: Literal["en", "tr"] = "en",
) -> PolicyGapReport:
    """Deterministic zero-API-key policy gap analyzer with dual verbatim quote verification."""
    sections = split_policy_sections(policy_text)
    conflicts: list[PolicyConflict] = []

    for rule in _DEMO_GAP_RULES:
        matched_section = None
        for sec in sections:
            sec_low = turkish_lower(f"{sec.heading} {sec.text}")
            if any(term in sec_low for term in rule["policy_terms"]):
                matched_section = sec
                break
        if matched_section is None:
            continue

        matched_entry = None
        matched_article = None
        for entry in issue.entries:
            for article in entry.articles:
                art_low = turkish_lower(article.text)
                if sum(1 for t in rule["reg_terms"] if t in art_low) >= 2:
                    matched_entry = entry
                    matched_article = article
                    break
            if matched_entry:
                break

        if not matched_entry or not matched_article:
            continue

        policy_excerpt = _pick_sentence(matched_section.text, rule["policy_terms"])
        reg_quote = _pick_sentence(matched_article.text, rule["reg_terms"])
        source_ref = f"{issue.citation_prefix} / {matched_article.article_number}"

        conflicts.append(
            PolicyConflict(
                policy_section=matched_section.heading,
                policy_excerpt=policy_excerpt,
                regulation_quote=reg_quote,
                source_ref=source_ref,
                risk_level=rule["risk"],
                explanation=(
                    rule["explanation_en"] if output_language == "en" else rule["explanation_tr"]
                ),
                recommended_update=(
                    rule["update_en"] if output_language == "en" else rule["update_tr"]
                ),
            )
        )

    if not conflicts:
        summary = (
            f"No direct conflicts detected between `{policy_filename}` and {issue.citation_prefix}. "
            "Manual legal sign-off is still recommended for edge cases."
            if output_language == "en"
            else f"`{policy_filename}` dokümanı ile {issue.citation_prefix} arasında doğrudan bir "
            "çakışma tespit edilmedi. Detaylı hukuki kontrol önerilir."
        )
        report = PolicyGapReport(
            policy_filename=policy_filename,
            issue_number=issue.issue_number,
            output_language=output_language,
            overall_status="aligned",
            summary=summary,
            conflicts=[],
            provider_name="demo",
        )
        return verify_policy_gap_report(report, policy_text, issue)

    summary = (
        f"Identified **{len(conflicts)}** potential compliance gap(s) in `{policy_filename}` "
        f"against {issue.citation_prefix}. Both policy excerpts and Official Gazette citations "
        "were verified deterministically."
        if output_language == "en"
        else f"`{policy_filename}` belgesinde {issue.citation_prefix} düzenlemeleriyle çelişebilecek "
        f"**{len(conflicts)}** madde tespit edildi. Hem iç politika hem Resmî Gazete alıntıları "
        "deterministik olarak doğrulandı."
    )
    report = PolicyGapReport(
        policy_filename=policy_filename,
        issue_number=issue.issue_number,
        output_language=output_language,
        overall_status="conflicts_found",
        summary=summary,
        conflicts=conflicts,
        provider_name="demo",
    )
    return verify_policy_gap_report(report, policy_text, issue)


class PolicyGapAnalyzer:
    """Compares internal compliance policies (Markdown/TXT/PDF) against Official Gazette updates."""

    def __init__(self, provider: LLMProvider | None = None) -> None:
        self.provider = provider

    def analyze(
        self,
        policy_text: str,
        issue: GazetteIssue,
        *,
        policy_filename: str = "internal_policy.md",
        output_language: Literal["en", "tr"] = "en",
    ) -> PolicyGapReport:
        """Flag internal policy paragraphs that may conflict with a GazetteIssue."""
        if not policy_text.strip():
            return PolicyGapReport(
                policy_filename=policy_filename,
                issue_number=issue.issue_number,
                output_language=output_language,
                overall_status="insufficient_evidence",
                summary="Uploaded policy document is empty.",
                abstained=True,
                abstention_reason="No policy text provided for comparison.",
                provider_name=self.provider.name if self.provider else "demo",
            )

        if self.provider is None:
            return _build_demo_policy_gap_report(
                policy_text=policy_text,
                policy_filename=policy_filename,
                issue=issue,
                output_language=output_language,
            )

        gazette_context = "\n\n".join(
            f"=== {entry.entry_id} | {entry.title} ===\n{entry.raw_text[:3500]}"
            for entry in issue.entries[:5]
        )

        lang_rule = (
            "Write `summary`, `explanation`, and `recommended_update` in English, while keeping "
            "`policy_excerpt` and `regulation_quote` STRICTLY VERBATIM in their original languages."
            if output_language == "en"
            else "Write `summary`, `explanation`, and `recommended_update` in Turkish, while keeping "
            "`policy_excerpt` and `regulation_quote` STRICTLY VERBATIM."
        )

        system_prompt = (
            "You are RegRadar Policy Gap Auditor.\n"
            f"Active Official Gazette Issue: {issue.citation_prefix}.\n"
            f"{lang_rule}\n"
            "STRICT RULES:\n"
            "1. Only report conflicts directly supported by both documents.\n"
            "2. `policy_excerpt` MUST be a COMPLETE verbatim sentence from the INTERNAL POLICY (never truncated mid-sentence).\n"
            "3. `regulation_quote` MUST be a COMPLETE verbatim sentence from the OFFICIAL GAZETTE (never truncated mid-sentence).\n"
            f"4. `source_ref` MUST follow '{issue.citation_prefix} / MADDE X'.\n"
            "5. If no real conflict exists, return overall_status='aligned' and empty conflicts[]."
        )

        user_prompt = (
            f"--- INTERNAL POLICY ({policy_filename}) ---\n{policy_text[:8000]}\n\n"
            f"--- OFFICIAL GAZETTE ({issue.citation_prefix}) ---\n{gazette_context}"
        )

        draft = self.provider.generate_structured(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            schema=_LLMPolicyGapDraft,
            temperature=0.0,
        )
        report = PolicyGapReport(
            policy_filename=policy_filename,
            issue_number=issue.issue_number,
            output_language=output_language,
            overall_status=draft.overall_status,
            summary=draft.summary,
            conflicts=[PolicyConflict(**c.model_dump()) for c in draft.conflicts],
            abstained=draft.abstained,
            abstention_reason=draft.abstention_reason,
            provider_name=self.provider.name,
        )
        return verify_policy_gap_report(report, policy_text, issue)
