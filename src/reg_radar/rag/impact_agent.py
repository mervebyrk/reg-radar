"""Sectoral & Company-Tailored Regulatory Impact Agent with Risk/Opportunity Classification."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, Field

from reg_radar.ingestion.parser import turkish_lower
from reg_radar.models import (
    ACTIVITY_CATALOG,
    SECTOR_PROFILES,
    ActionItem,
    CompanyProfile,
    GazetteEntry,
    GazetteIssue,
    ImpactDirection,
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

OPPORTUNITY_SIGNALS = (
    "hibe",
    "teşvik",
    "destek",
    "desteklenir",
    "vergi istisnası",
    "vergi indirimi",
    "muaf",
    "muafiyet",
    "kolaylık",
    "indirim",
    "geri ödemesiz",
    "çevrimiçi modül",
    "dijital başvuru",
    "süre uzatılmıştır",
    "yardım",
)

RISK_SIGNALS = (
    "zorunludur",
    "yükümlüdür",
    "yasaktır",
    "yükletilemez",
    "idari para cezası",
    "ceza",
    "en geç 24 saat",
    "en az on yıl",
    "on beş gün",
    "ek teknik güvenlik",
    "kısıtlanır",
    "iptal",
)


class _ActionItemDraft(BaseModel):
    """LLM-generated action item schema (verification is computed deterministically later)."""

    title: str = Field(description="Short imperative compliance or strategic action title.")
    description: str = Field(description="Clear explanation of what changed and what teams must do.")
    impact_direction: ImpactDirection = Field(
        description=(
            "Classify strictly from THIS company's perspective: "
            "'risk' = new obligation, tighter deadline, extra cost, penalty, or restriction; "
            "'opportunity' = grant, tax relief, exemption, simplification, or new advantage; "
            "'neutral' = procedural/informational update with no clear net gain or burden."
        )
    )
    relevance_score: int = Field(
        ge=0,
        le=100,
        description="Relevance score 0-100 for this specific company profile.",
    )
    company_rationale: str = Field(
        description="1-2 sentences explaining WHY this is a risk or opportunity specifically for this company."
    )
    matched_profile_factors: list[str] = Field(
        default_factory=list,
        description="Which company profile attributes (activities, regulators, scale, keywords) triggered this.",
    )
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

    summary: str = Field(description="Executive summary tailored to the company profile.")
    affected_sectors: list[str] = Field(default_factory=list)
    abstained: bool = Field(
        default=False,
        description=(
            "Set true ONLY if none of the provided Official Gazette entries apply to the target company."
        ),
    )
    abstention_reason: str | None = Field(
        default=None,
        description="Explicit explanation when abstained=true.",
    )
    action_items: list[_ActionItemDraft] = Field(default_factory=list)


@dataclass
class ProfileEntryMatch:
    """Scored match between a GazetteEntry and a CompanyProfile."""

    entry: GazetteEntry
    relevance_score: int
    matched_factors: list[str]


def filter_entries_for_sector(
    issue: GazetteIssue,
    sector: SectorId,
) -> list[tuple[GazetteEntry, int]]:
    """Score and rank Gazette entries by keyword relevance to a target industry sector."""
    profile = SECTOR_PROFILES[sector]
    scored: list[tuple[GazetteEntry, int]] = []
    for entry in issue.entries:
        haystack = turkish_lower(
            " ".join(
                [
                    entry.title,
                    entry.title_en,
                    entry.issuing_authority,
                    " ".join(entry.tags),
                    entry.raw_text,
                ]
            )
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


def filter_entries_for_profile(
    issue: GazetteIssue,
    company_profile: CompanyProfile,
) -> tuple[list[ProfileEntryMatch], int]:
    """Filter and score Official Gazette entries against a full CompanyProfile.

    Returns:
        Tuple of ``(matched_entries_sorted_by_relevance, filtered_out_count)``.
    """
    exclude_terms = [turkish_lower(k.strip()) for k in company_profile.exclude_keywords if k.strip()]
    watch_terms = [turkish_lower(k.strip()) for k in company_profile.watch_keywords if k.strip()]
    watched_regs = [
        turkish_lower(r.strip()) for r in company_profile.regulators_watched if r.strip()
    ]

    matches: list[ProfileEntryMatch] = []
    filtered_out = 0

    for entry in issue.entries:
        haystack = turkish_lower(
            " ".join(
                [
                    entry.title,
                    entry.title_en,
                    entry.issuing_authority,
                    " ".join(entry.tags),
                    entry.raw_text,
                ]
            )
        )
        title_low = turkish_lower(f"{entry.title} {entry.title_en}")

        # 1. Explicit noise/exclusion filter (check title & tags strongly, or body if no positive signals)
        excluded_hit = next((ex for ex in exclude_terms if ex in title_low), None)
        if excluded_hit is not None:
            filtered_out += 1
            continue

        raw_points = 0
        factors: list[str] = []

        # 2. Primary & secondary sector alignment
        for idx, sec in enumerate(company_profile.all_sectors):
            sec_profile = SECTOR_PROFILES[sec]
            weight = 3 if idx == 0 else 2
            tag_hit = sec.value in [t.lower() for t in entry.tags]
            kw_hits = sum(1 for kw in sec_profile.keywords if kw in haystack)
            if tag_hit or kw_hits >= 2:
                raw_points += (22 if tag_hit else 0) + min(kw_hits * weight * 3, 24)
                factors.append(f"sector:{sec.value}")

        # 3. Watched regulators
        auth_low = turkish_lower(f"{entry.issuing_authority} {entry.title}")
        for reg in watched_regs:
            if reg in auth_low:
                raw_points += 20
                factors.append(f"regulator:{entry.issuing_authority or reg}")
                break

        # 4. Active company licenses & operating activities
        for act_key in company_profile.activities:
            meta = ACTIVITY_CATALOG.get(act_key)
            if not meta:
                continue
            act_kws = meta["keywords"]
            if isinstance(act_kws, list) and any(k in haystack for k in act_kws):
                raw_points += 18
                factors.append(f"activity:{act_key}")

        # 5. Priority watch keywords
        matched_watch = [kw for kw in watch_terms if kw in haystack]
        if matched_watch:
            raw_points += min(len(matched_watch) * 10, 25)
            factors.extend(f"keyword:{kw}" for kw in matched_watch[:3])

        # Drop noise entries that also match exclude_terms in body with weak positive signal
        if raw_points < 20 or (
            raw_points < 35 and any(ex in haystack for ex in exclude_terms)
        ):
            filtered_out += 1
            continue

        relevance = min(100, max(25, raw_points))
        matches.append(
            ProfileEntryMatch(
                entry=entry,
                relevance_score=relevance,
                matched_factors=list(dict.fromkeys(factors)),
            )
        )

    matches.sort(key=lambda m: m.relevance_score, reverse=True)
    return matches, filtered_out


def classify_impact_direction(text: str) -> ImpactDirection:
    """Deterministically classify a legal clause as opportunity, risk, or neutral."""
    low = turkish_lower(text)
    opp_hits = sum(1 for sig in OPPORTUNITY_SIGNALS if sig in low)
    risk_hits = sum(1 for sig in RISK_SIGNALS if sig in low)

    if opp_hits > 0 and opp_hits >= risk_hits:
        return ImpactDirection.OPPORTUNITY
    if risk_hits > 0:
        return ImpactDirection.RISK
    return ImpactDirection.NEUTRAL


def filter_report_items(
    report: ImpactReport,
    *,
    direction: ImpactDirection | Literal["all"] | None = None,
    min_relevance: int = 0,
    severities: list[str] | None = None,
    authorities: list[str] | None = None,
) -> list[ActionItem]:
    """Filter action items in an ImpactReport by benefit/risk direction, relevance, severity, or regulator."""
    items = list(report.action_items)
    if direction and direction != "all":
        target_dir = (
            direction if isinstance(direction, ImpactDirection) else ImpactDirection(direction)
        )
        items = [i for i in items if i.impact_direction == target_dir]
    if min_relevance > 0:
        items = [i for i in items if i.relevance_score >= min_relevance]
    if severities:
        allowed = {s.lower() for s in severities}
        items = [i for i in items if i.severity.lower() in allowed]
    if authorities:
        allowed_auth = {a.lower() for a in authorities}
        items = [i for i in items if i.issuing_authority.lower() in allowed_auth]
    return items


def _extract_verbatim_sentence(text: str, max_chars: int = 1200) -> str:
    """Pick complete, verbatim substantive sentence(s) from an article without mid-sentence clipping."""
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
        candidate = " ".join(substantive) if substantive else (" ".join(sentences) if sentences else body)

    if len(candidate) <= max_chars:
        return candidate.strip()

    # Keep complete sentences within max_chars rather than slicing mid-sentence
    parts = [s.strip() for s in re.split(r"(?<=[.])\s+", candidate) if s.strip()]
    assembled = ""
    for part in parts:
        trial = f"{assembled} {part}".strip() if assembled else part
        if len(trial) <= max_chars:
            assembled = trial
        else:
            break
    return assembled or parts[0]


def _extract_deadline(text: str) -> str | None:
    match = DEADLINE_RE.search(text)
    return match.group(1).strip() if match else None


def _populate_report_counts(report: ImpactReport, filtered_out_count: int) -> ImpactReport:
    report.filtered_out_count = filtered_out_count
    report.risk_count = sum(
        1 for i in report.action_items if i.impact_direction == ImpactDirection.RISK
    )
    report.opportunity_count = sum(
        1 for i in report.action_items if i.impact_direction == ImpactDirection.OPPORTUNITY
    )
    report.neutral_count = sum(
        1 for i in report.action_items if i.impact_direction == ImpactDirection.NEUTRAL
    )
    report.action_items.sort(key=lambda i: i.relevance_score, reverse=True)
    return report


def _build_demo_impact_report(
    issue: GazetteIssue,
    sector: SectorId,
    company_profile: CompanyProfile | None = None,
    output_language: Literal["en", "tr"] = "en",
) -> ImpactReport:
    """Deterministic zero-API-key demo analyzer grounded strictly in issue entries."""
    active_profile = company_profile or CompanyProfile(
        company_name=SECTOR_PROFILES[sector].name_en
        if output_language == "en"
        else SECTOR_PROFILES[sector].name_tr,
        primary_sector=sector,
    )
    matches, filtered_out_count = filter_entries_for_profile(issue, active_profile)
    sec_profile = SECTOR_PROFILES[active_profile.primary_sector]

    if not matches:
        if output_language == "tr":
            summary = (
                f"{issue.citation_prefix} sayısında **{active_profile.company_name}** kurum "
                f"profiliyle eşleşen bir düzenleme bulunmadı ({filtered_out_count} ilgisiz kayıt "
                "filtrelendi). Halüsinasyonu önlemek için çekimserlik (abstention) kuralı uygulandı."
            )
            reason = "Kurum profili (sektör, faaliyetler, kurumlar ve dışlama filtreleri) ile eşleşen bağlayıcı bir madde bulunamadı."
        else:
            summary = (
                f"No applicable regulatory updates matched **{active_profile.company_name}** in "
                f"{issue.citation_prefix} ({filtered_out_count} irrelevant act(s) filtered out). "
                "Abstention rule applied to prevent unsupported claims."
            )
            reason = "No verifiable regulatory article matched the configured company profile."

        report = ImpactReport(
            issue_date=issue.issue_date,
            issue_number=issue.issue_number,
            sector=active_profile.primary_sector,
            company_name=active_profile.company_name,
            output_language=output_language,
            summary=summary,
            affected_sectors=[],
            abstained=True,
            abstention_reason=reason,
            action_items=[],
            filtered_out_count=filtered_out_count,
            provider_name="demo",
        )
        return verify_impact_report(report, issue)

    action_items: list[ActionItem] = []
    affected_sectors: set[str] = {
        sec_profile.name_en if output_language == "en" else sec_profile.name_tr
    }

    for match in matches[:4]:
        entry = match.entry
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
            direction = classify_impact_direction(article.text)
            severity: Literal["high", "medium", "low"] = (
                "high"
                if (direction == ImpactDirection.RISK and (match.relevance_score >= 70 or article.previous_text))
                else ("medium" if match.relevance_score >= 55 else "low")
            )

            factors_preview = ", ".join(match.matched_factors[:3]) or f"sector:{active_profile.primary_sector.value}"
            if output_language == "tr":
                dir_verb = (
                    "Fırsat / Avantaj"
                    if direction == ImpactDirection.OPPORTUNITY
                    else ("Risk / Yükümlülük" if direction == ImpactDirection.RISK else "Bilgilendirme")
                )
                title = f"[{dir_verb}] {entry.issuing_authority}: {article.heading or article.article_number}"
                desc = (
                    f"**{entry.title}** kapsamında `{article.article_number}` hükmü yayımlandı. "
                    f"İlgili ekiplerin aşağıdaki birebir mevzuat metnine göre aksiyon planlaması gerekir."
                )
                rationale = (
                    f"**{active_profile.company_name}** için "
                    + (
                        "maliyet avantajı, teşvik veya süreç kolaylığı oluşturuyor"
                        if direction == ImpactDirection.OPPORTUNITY
                        else (
                            "yeni uyum yükümlülüğü, süre daralması veya teknik maliyet getiriyor"
                            if direction == ImpactDirection.RISK
                            else "bilgilendirme amaçlı izlenmeli"
                        )
                    )
                    + f" (Eşleşen profil kriterleri: {factors_preview})."
                )
            else:
                en_title = entry.title_en or entry.title
                dir_tag = (
                    "Opportunity"
                    if direction == ImpactDirection.OPPORTUNITY
                    else ("Risk" if direction == ImpactDirection.RISK else "Info")
                )
                title = f"[{dir_tag}] {entry.issuing_authority}: {article.article_number} — {en_title[:54]}"
                desc = (
                    f"Under **{en_title}**, `{article.article_number}` introduces changes directly "
                    f"applicable to {active_profile.company_name}. Review details against the verbatim Turkish text."
                )
                rationale = (
                    f"For **{active_profile.company_name}**, this creates "
                    + (
                        "a direct financial incentive, tax relief, or operational simplification"
                        if direction == ImpactDirection.OPPORTUNITY
                        else (
                            "a binding compliance obligation, tighter SLA, or engineering cost"
                            if direction == ImpactDirection.RISK
                            else "an informational update to monitor"
                        )
                    )
                    + f" (Matched profile signals: {factors_preview})."
                )

            action_items.append(
                ActionItem(
                    title=title,
                    description=desc,
                    impact_direction=direction,
                    relevance_score=match.relevance_score,
                    company_rationale=rationale,
                    matched_profile_factors=match.matched_factors,
                    severity=severity,
                    deadline=deadline,
                    quote=quote,
                    source_ref=source_ref,
                    entry_id=entry.entry_id,
                    issuing_authority=entry.issuing_authority,
                )
            )

        for tag in entry.tags:
            try:
                sec = SectorId(tag)
                sp = SECTOR_PROFILES[sec]
                affected_sectors.add(sp.name_en if output_language == "en" else sp.name_tr)
            except ValueError:
                continue

    risk_cnt = sum(1 for i in action_items if i.impact_direction == ImpactDirection.RISK)
    opp_cnt = sum(1 for i in action_items if i.impact_direction == ImpactDirection.OPPORTUNITY)

    if output_language == "tr":
        summary = (
            f"**{active_profile.company_name}** profiline göre {issue.citation_prefix} sayısında "
            f"**{risk_cnt} Risk/Yükümlülük (Zararımıza)** ve **{opp_cnt} Fırsat/Avantaj (Yararımıza)** "
            f"maddesi tespit edildi; **{filtered_out_count}** ilgisiz kayıt otomatik filtrelendi."
        )
    else:
        summary = (
            f"Tailored for **{active_profile.company_name}** on {issue.citation_prefix}: identified "
            f"**{risk_cnt} Risk/Burden item(s)** and **{opp_cnt} Opportunity/Benefit item(s)**, while "
            f"automatically filtering out **{filtered_out_count}** irrelevant gazette act(s)."
        )

    report = ImpactReport(
        issue_date=issue.issue_date,
        issue_number=issue.issue_number,
        sector=active_profile.primary_sector,
        company_name=active_profile.company_name,
        output_language=output_language,
        summary=summary,
        affected_sectors=sorted(affected_sectors),
        abstained=False,
        action_items=action_items,
        provider_name="demo",
    )
    _populate_report_counts(report, filtered_out_count)
    return verify_impact_report(report, issue)


class ImpactAgent:
    """Produces citation-verified, company-tailored regulatory impact briefings."""

    def __init__(self, provider: LLMProvider | None = None, max_retries: int = 1) -> None:
        self.provider = provider
        self.max_retries = max_retries

    def analyze(
        self,
        issue: GazetteIssue,
        sector: SectorId | None = None,
        *,
        company_profile: CompanyProfile | None = None,
        output_language: Literal["en", "tr"] = "en",
    ) -> ImpactReport:
        """Analyze a GazetteIssue for a company profile (or sector) and verify all citations."""
        effective_sector = (
            company_profile.primary_sector if company_profile is not None else (sector or SectorId.FINTECH)
        )
        active_profile = company_profile or CompanyProfile(
            company_name=SECTOR_PROFILES[effective_sector].name_en
            if output_language == "en"
            else SECTOR_PROFILES[effective_sector].name_tr,
            primary_sector=effective_sector,
        )

        if self.provider is None:
            return _build_demo_impact_report(
                issue,
                effective_sector,
                company_profile=active_profile,
                output_language=output_language,
            )

        matches, filtered_out_count = filter_entries_for_profile(issue, active_profile)
        candidate_matches = [m for m in matches if m.entry.raw_text.strip()][:5]
        entry_lookup = {e.entry_id: e for e in issue.entries}

        if not candidate_matches:
            # Everything was filtered out by the company profile -> abstain immediately (0 wasted tokens!)
            return _build_demo_impact_report(
                issue,
                effective_sector,
                company_profile=active_profile,
                output_language=output_language,
            )

        context_blocks: list[str] = []
        for m in candidate_matches:
            e = m.entry
            context_blocks.append(
                f"=== ENTRY_ID: {e.entry_id} | AUTHORITY: {e.issuing_authority} | "
                f"PRE_SCORE: {m.relevance_score} | MATCHED: {', '.join(m.matched_factors)} ===\n"
                f"TITLE: {e.title}\n"
                f"TEXT:\n{e.raw_text[:4500]}\n"
            )
        context_str = "\n\n".join(context_blocks)

        activities_readable = [
            str(ACTIVITY_CATALOG[a]["label_en"]) for a in active_profile.activities if a in ACTIVITY_CATALOG
        ]
        profile_summary = (
            f"Company Name: {active_profile.company_name}\n"
            f"Primary Sector: {SECTOR_PROFILES[active_profile.primary_sector].name_en}\n"
            f"Secondary Sectors: {[SECTOR_PROFILES[s].name_en for s in active_profile.secondary_sectors]}\n"
            f"Company Scale: {active_profile.scale.value} | Revenue Band: {active_profile.annual_revenue_band}\n"
            f"Active Licenses & Operations: {activities_readable or ['General sector operations']}\n"
            f"Watched Regulators: {active_profile.regulators_watched or ['All relevant']}\n"
            f"Priority Keywords: {active_profile.watch_keywords}\n"
            f"Excluded Noise Topics: {active_profile.exclude_keywords}\n"
            f"Strategic Context: {active_profile.strategic_context or 'Standard corporate compliance'}"
        )

        lang_instruction = (
            "Write `summary`, `title`, `description`, and `company_rationale` in clear professional "
            "English, while keeping every `quote` strictly VERBATIM in the original Turkish source text."
            if output_language == "en"
            else "Write `summary`, `title`, `description`, and `company_rationale` in clear Turkish, "
            "keeping every `quote` strictly VERBATIM from the source text."
        )

        system_prompt = (
            "You are RegRadar, a strict citation-verified corporate regulatory intelligence analyst.\n"
            f"Active Official Gazette Issue: {issue.citation_prefix}.\n"
            f"--- TARGET COMPANY PROFILE ---\n{profile_summary}\n"
            f"{lang_instruction}\n"
            "COMPANY-SPECIFIC FILTERING & CLASSIFICATION RULES:\n"
            "1. ONLY include items that genuinely affect THIS specific company profile. Ignore unrelated entries.\n"
            "2. For every item, classify `impact_direction` strictly from THIS company's point of view:\n"
            "   - 'risk': creates a new compliance burden, tighter SLA/deadline, extra engineering cost, liability, or restriction.\n"
            "   - 'opportunity': grants, subsidies, tax exemptions, regulatory relief, digital simplification, or new market upside.\n"
            "   - 'neutral': informational/procedural update with no net cost or benefit.\n"
            "3. Provide a 0-100 `relevance_score`, a concrete `company_rationale` naming the company, and `matched_profile_factors`.\n"
            "STRICT ANTI-HALLUCINATION RULES:\n"
            "4. Every action_item MUST include a COMPLETE verbatim `quote` sentence copied character-for-character from TEXT (never cut off mid-sentence).\n"
            f"5. Every action_item MUST include `source_ref` formatted as '{issue.citation_prefix} / MADDE X' and exact `entry_id`.\n"
            "6. If none of the entries affect this company, set `abstained: true`, explain in `abstention_reason`, and return `action_items: []`."
        )

        user_prompt = (
            f"Evaluate the following Official Gazette entries specifically for {active_profile.company_name}:\n\n"
            f"{context_str}"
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
            action_items: list[ActionItem] = []
            for d_item in draft.action_items:
                entry_obj = entry_lookup.get(d_item.entry_id)
                action_items.append(
                    ActionItem(
                        **d_item.model_dump(),
                        issuing_authority=entry_obj.issuing_authority if entry_obj else "",
                    )
                )

            report = ImpactReport(
                issue_date=issue.issue_date,
                issue_number=issue.issue_number,
                sector=active_profile.primary_sector,
                company_name=active_profile.company_name,
                output_language=output_language,
                summary=draft.summary,
                affected_sectors=draft.affected_sectors,
                abstained=draft.abstained,
                abstention_reason=draft.abstention_reason,
                action_items=action_items,
                provider_name=self.provider.name,
            )
            _populate_report_counts(report, filtered_out_count)
            verified = verify_impact_report(report, issue)
            last_report = verified
            if verified.abstained or verified.verification_rate >= 1.0:
                return verified

        assert last_report is not None
        return last_report
