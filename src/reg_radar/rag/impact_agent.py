"""Sectoral Regulatory Impact Analysis Agent with strict Pydantic output & citation verification."""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, Field

from reg_radar.ingestion.parser import turkish_lower
from reg_radar.models import (
    SECTOR_PROFILES,
    ActionItem,
    GazetteEntry,
    GazetteIssue,
    ImpactReport,
    SectorId,
    VerificationStatus,
)
from reg_radar.providers.base import LLMProvider
from reg_radar.rag.guardrails import verify_impact_report

DEADLINE_RE = re.compile(
    r"((?:en geç\s+)?(?:\d+|beş|on|on dört|on beş|otuz|altmış|doksan)\s*"
    r"(?:saat|gün|iş günü|ay|yıl)\s*(?:içinde|içerisinde|sonra)|"
    r"\d{1,2}[/.]\d{1,2}[/.]\d{4}\s+tarihinde\s+yürürlüğe\s+girer|"
    r"yayımını\s+takip\s+eden\s+[^.,;]{3,50}|"
    r"yayımı\s+tarihinde\s+yürürlüğe\s+girer)",
    re.IGNORECASE,
)


class _ActionItemDraft(BaseModel):
    """LLM-generated action item schema (verification is computed deterministically later)."""

    title: str = Field(description="Short imperative compliance action title.")
    description: str = Field(description="Clear explanation of what changed and what teams must do.")
    severity: Literal["high", "medium", "low"] = "medium"
    deadline: str | None = Field(
        default=None,
        description="Explicit compliance deadline or effective date if stated in the source text.",
    )
    quote: str = Field(
        description="Verbatim quote copied directly from the source regulatory text supporting this item."
    )
    source_ref: str = Field(
        description="Mandatory citation in format 'RG DD.MM.YYYY / Sayı: XXXXX / MADDE Y'."
    )
    entry_id: str = Field(
        default="",
        description="Source GazetteEntry ID where the quote originates.",
    )


class _LLMImpactDraft(BaseModel):
    """Schema requested directly from cloud/local LLM providers."""

    summary: str = Field(description="Executive summary of sectoral impact.")
    affected_sectors: list[str] = Field(default_factory=list)
    abstained: bool = Field(
        default=False,
        description=(
            "Set true ONLY if none of the provided Official Gazette entries apply to the target sector."
        ),
    )
    abstention_reason: str | None = Field(
        default=None,
        description="Explicit explanation when abstained=true.",
    )
    action_items: list[_ActionItemDraft] = Field(default_factory=list)


def filter_entries_for_sector(
    issue: GazetteIssue,
    sector: SectorId,
) -> list[tuple[GazetteEntry, int]]:
    """Score and rank Gazette entries by keyword relevance to a target industry sector."""
    profile = SECTOR_PROFILES[sector]
    scored: list[tuple[GazetteEntry, int]] = []
    for entry in issue.entries:
        haystack = turkish_lower(
            " ".join([entry.title, entry.title_en, entry.issuing_authority, " ".join(entry.tags), entry.raw_text])
        )
        score = 0
        if sector.value in [t.lower() for t in entry.tags]:
            score += 5
        for kw in profile.keywords:
            if kw in haystack:
                score += 1
        if score > 0:
            scored.append((entry, score))

    scored.sort(key=lambda pair: pair[1], reverse=True)
    return scored


def _extract_verbatim_sentence(text: str, max_chars: int = 240) -> str:
    """Pick a clean, verbatim, substantive sentence directly from an article text."""
    # Prefer the quoted amended clause when an article uses standard Turkish amendment phrasing
    quoted_clauses = re.findall(r'"([^"]{35,})"', text)
    if quoted_clauses:
        candidate = quoted_clauses[0].strip()
    else:
        body = re.sub(
            r"^(?:GEÇİCİ\s+MADDE|EK\s+MADDE|MADDE)\s+\d+(?:/[A-Za-zÇĞİÖŞÜçğıöşü]+)?\s*[-–—:.]?\s*",
            "",
            text.strip(),
            flags=re.IGNORECASE,
        )
        sentences = [s.strip() for s in re.split(r"(?<=[.])\s+", body) if len(s.strip()) >= 25]
        substantive = [
            s
            for s in sentences
            if "aşağıdaki şekilde değiştirilmiştir" not in turkish_lower(s)
            and "aşağıdaki cümle eklenmiştir" not in turkish_lower(s)
        ]
        candidate = substantive[0] if substantive else (sentences[0] if sentences else body)

    if len(candidate) > max_chars:
        cut = candidate[:max_chars].rsplit(" ", 1)[0]
        return cut.strip()
    return candidate.strip()


def _extract_deadline(text: str) -> str | None:
    match = DEADLINE_RE.search(text)
    return match.group(1).strip() if match else None


def _build_demo_impact_report(
    issue: GazetteIssue,
    sector: SectorId,
    output_language: Literal["en", "tr"] = "en",
) -> ImpactReport:
    """Deterministic zero-API-key demo analyzer grounded strictly in issue entries."""
    profile = SECTOR_PROFILES[sector]
    ranked = filter_entries_for_sector(issue, sector)

    if not ranked:
        if output_language == "tr":
            summary = (
                f"{issue.citation_prefix} sayısında **{profile.name_tr}** sektörünü doğrudan "
                "etkileyen bir düzenleme tespit edilmedi. Bilgi uydurmamak adına sistem "
                "çekimser (abstention) kuralını uyguladı."
            )
            reason = "Seçilen sektör profili ile eşleşen doğrulanabilir bir mevzuat maddesi bulunamadı."
        else:
            summary = (
                f"No directly applicable regulatory changes for **{profile.name_en}** were found "
                f"in {issue.citation_prefix}. Abstention rule applied to prevent unsupported claims."
            )
            reason = "No verifiable regulatory article matched the selected sector profile."

        report = ImpactReport(
            issue_date=issue.issue_date,
            issue_number=issue.issue_number,
            sector=sector,
            output_language=output_language,
            summary=summary,
            affected_sectors=[],
            abstained=True,
            abstention_reason=reason,
            action_items=[],
            provider_name="demo",
        )
        return verify_impact_report(report, issue)

    action_items: list[ActionItem] = []
    affected_sectors: set[str] = {profile.name_en if output_language == "en" else profile.name_tr}

    for entry, score in ranked[:3]:
        articles = entry.articles or []
        substantive = [
            a
            for a in articles
            if not any(
                skip in turkish_lower(a.text)
                for skip in ("bu yönetmelik hükümlerini", "bu tebliğ hükümlerini")
            )
        ] or articles

        for article in substantive[:2]:
            quote = _extract_verbatim_sentence(article.text)
            deadline = _extract_deadline(article.text) or _extract_deadline(entry.raw_text)
            source_ref = f"{issue.citation_prefix} / {article.article_number}"
            severity: Literal["high", "medium", "low"] = (
                "high" if score >= 5 or article.previous_text else "medium"
            )

            if output_language == "tr":
                title = f"{entry.issuing_authority}: {article.article_number} uyum kontrolü"
                desc = (
                    f"**{entry.title}** kapsamında `{article.article_number}` hükmü güncellendi. "
                    f"İlgili uyum ve operasyon ekiplerinin aşağıdaki birebir mevzuat hükmüne göre "
                    f"iç süreç ve sözleşmeleri gözden geçirmesi gerekir."
                )
            else:
                en_title = entry.title_en or entry.title
                title = f"{entry.issuing_authority}: Review {article.article_number} ({en_title[:58]})"
                desc = (
                    f"Under **{en_title}**, `{article.article_number}` introduces binding changes "
                    f"affecting {profile.name_en} operations. Review internal procedures, technical "
                    f"controls, and customer disclosures against the verbatim Turkish text below."
                )

            action_items.append(
                ActionItem(
                    title=title,
                    description=desc,
                    severity=severity,
                    deadline=deadline,
                    quote=quote,
                    source_ref=source_ref,
                    entry_id=entry.entry_id,
                )
            )

        for tag in entry.tags:
            try:
                sec = SectorId(tag)
                sec_p = SECTOR_PROFILES[sec]
                affected_sectors.add(sec_p.name_en if output_language == "en" else sec_p.name_tr)
            except ValueError:
                continue

    if output_language == "tr":
        summary = (
            f"{issue.citation_prefix} sayısında **{profile.name_tr}** sektörünü ilgilendiren "
            f"**{len(ranked)}** mevzuat kaydı ve **{len(action_items)}** doğrulanmış aksiyon "
            "maddesi tespit edildi. Tüm maddeler Resmî Gazete metninden birebir alıntı ile "
            "deterministik olarak doğrulanmıştır."
        )
    else:
        summary = (
            f"Detected **{len(ranked)}** relevant regulatory publication(s) and **{len(action_items)}** "
            f"citation-verified action item(s) for **{profile.name_en}** in {issue.citation_prefix}. "
            "Every action item is grounded in a verbatim quote verified deterministically against "
            "the source Official Gazette text."
        )

    report = ImpactReport(
        issue_date=issue.issue_date,
        issue_number=issue.issue_number,
        sector=sector,
        output_language=output_language,
        summary=summary,
        affected_sectors=sorted(affected_sectors),
        abstained=False,
        action_items=action_items,
        provider_name="demo",
    )
    return verify_impact_report(report, issue)


class ImpactAgent:
    """Produces citation-verified sectoral regulatory impact briefings."""

    def __init__(self, provider: LLMProvider | None = None, max_retries: int = 1) -> None:
        self.provider = provider
        self.max_retries = max_retries

    def analyze(
        self,
        issue: GazetteIssue,
        sector: SectorId,
        *,
        output_language: Literal["en", "tr"] = "en",
    ) -> ImpactReport:
        """Analyze a GazetteIssue for a target sector and verify all citations."""
        if self.provider is None:
            return _build_demo_impact_report(issue, sector, output_language=output_language)

        profile = SECTOR_PROFILES[sector]
        ranked = [
            (entry, score)
            for entry, score in filter_entries_for_sector(issue, sector)
            if entry.raw_text.strip()
        ]
        candidate_entries = [e for e, _ in ranked[:5]] or [
            e for e in issue.entries if e.raw_text.strip()
        ][:4]

        if not candidate_entries:
            return _build_demo_impact_report(issue, sector, output_language=output_language)

        context_blocks: list[str] = []
        for entry in candidate_entries:
            context_blocks.append(
                f"=== ENTRY_ID: {entry.entry_id} | AUTHORITY: {entry.issuing_authority} ===\n"
                f"TITLE: {entry.title}\n"
                f"TEXT:\n{entry.raw_text[:4500]}\n"
            )
        context_str = "\n\n".join(context_blocks)

        lang_instruction = (
            "Write `summary`, `title`, and `description` in clear professional English, "
            "while keeping every `quote` strictly VERBATIM in the original Turkish source text."
            if output_language == "en"
            else "Write `summary`, `title`, and `description` in clear Turkish, "
            "keeping every `quote` strictly VERBATIM from the source text."
        )

        system_prompt = (
            "You are RegRadar, a strict citation-verified regulatory compliance analyst.\n"
            f"Target Sector: {profile.name_en} ({profile.description_en}).\n"
            f"Active Official Gazette Issue: {issue.citation_prefix}.\n"
            f"{lang_instruction}\n"
            "STRICT ANTI-HALLUCINATION RULES:\n"
            "1. Every action_item MUST include a verbatim `quote` copied character-for-character from the provided TEXT.\n"
            "2. Every action_item MUST include `source_ref` formatted as "
            f"'{issue.citation_prefix} / MADDE X' and exact `entry_id`.\n"
            "3. Never invent deadlines, thresholds, or article numbers not present in TEXT.\n"
            "4. If none of the entries meaningfully affect the target sector, set `abstained: true`, "
            "explain why in `abstention_reason`, and return an empty `action_items` list."
        )

        user_prompt = (
            f"Analyze the following Official Gazette entries for {profile.name_en}:\n\n{context_str}"
        )

        last_report: ImpactReport | None = None
        for attempt in range(self.max_retries + 1):
            prompt = user_prompt
            if attempt > 0 and last_report is not None:
                unverified = [
                    item.quote
                    for item in last_report.action_items
                    if item.verification and item.verification.status == VerificationStatus.UNVERIFIED
                ]
                prompt += (
                    "\n\nCORRECTION REQUIRED: Your previous output contained unverified quotes "
                    f"that do not appear verbatim in the source text: {unverified}. "
                    "Regenerate with ONLY exact verbatim substrings from TEXT and exact source_ref."
                )

            draft = self.provider.generate_structured(
                system_prompt=system_prompt,
                user_prompt=prompt,
                schema=_LLMImpactDraft,
                temperature=0.0,
            )
            report = ImpactReport(
                issue_date=issue.issue_date,
                issue_number=issue.issue_number,
                sector=sector,
                output_language=output_language,
                summary=draft.summary,
                affected_sectors=draft.affected_sectors,
                abstained=draft.abstained,
                abstention_reason=draft.abstention_reason,
                action_items=[
                    ActionItem(**item.model_dump()) for item in draft.action_items
                ],
                provider_name=self.provider.name,
            )
            verified = verify_impact_report(report, issue)
            last_report = verified
            if verified.abstained or verified.verification_rate >= 1.0:
                return verified

        assert last_report is not None
        return last_report
