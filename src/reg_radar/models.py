"""Core Pydantic v2 data models for RegRadar."""

from __future__ import annotations

from datetime import date
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, Field


class SectorId(StrEnum):
    """Supported industry sector profiles for regulatory impact filtering."""

    FINTECH = "fintech"
    ECOMMERCE = "ecommerce"
    SAAS = "saas"
    HEALTHCARE = "healthcare"
    ENERGY = "energy"
    AI_PRIVACY = "ai_privacy"


class SectorProfile(BaseModel):
    """Industry profile metadata and keyword heuristics."""

    id: SectorId
    name_en: str
    name_tr: str
    description_en: str
    description_tr: str
    keywords: list[str] = Field(default_factory=list)


SECTOR_PROFILES: dict[SectorId, SectorProfile] = {
    SectorId.FINTECH: SectorProfile(
        id=SectorId.FINTECH,
        name_en="Fintech & Payments",
        name_tr="Fintek & Ödeme Hizmetleri",
        description_en="Payment institutions, e-money, banking, open banking, AML/MASAK, crypto assets, and TCMB/BDDK/SPK rules.",
        description_tr="Ödeme kuruluşları, elektronik para, bankacılık, açık bankacılık, MASAK ve TCMB/BDDK/SPK düzenlemeleri.",
        keywords=[
            "ödeme",
            "elektronik para",
            "tcmb",
            "merkez bankası",
            "bddk",
            "spk",
            "masak",
            "kripto",
            "banka",
            "finans",
            "kredi",
            "pos",
            "kimlik doğrulama",
            "suç gelirleri",
        ],
    ),
    SectorId.ECOMMERCE: SectorProfile(
        id=SectorId.ECOMMERCE,
        name_en="E-Commerce & Marketplaces",
        name_tr="E-Ticaret & Pazaryerleri",
        description_en="Distance sales, consumer protection, marketplace licensing, logistics, returns, and ETBİS/Ticaret Bakanlığı rules.",
        description_tr="Mesafeli satışlar, tüketici hakları, pazaryeri yükümlülükleri, iade süreçleri ve Ticaret Bakanlığı düzenlemeleri.",
        keywords=[
            "elektronik ticaret",
            "e-ticaret",
            "mesafeli sözleşme",
            "tüketici",
            "cayma hakkı",
            "pazaryeri",
            "aracı hizmet sağlayıcı",
            "iade",
            "ticaret bakanlığı",
            "reklam",
            "kargo",
        ],
    ),
    SectorId.SAAS: SectorProfile(
        id=SectorId.SAAS,
        name_en="SaaS, Cloud & Cybersecurity",
        name_tr="SaaS, Bulut & Siber Güvenlik",
        description_en="Cloud infrastructure, data localization, cybersecurity notifications, information systems audits, and BTK/KVKK rules.",
        description_tr="Bulut bilişim, veri yerelleştirme, siber güvenlik bildirimleri, bilgi sistemleri ve BTK/KVKK düzenlemeleri.",
        keywords=[
            "bilgi sistemleri",
            "siber güvenlik",
            "bulut",
            "yazılım",
            "elektronik haberleşme",
            "btk",
            "kvkk",
            "kişisel veri",
            "yurt dışına aktarım",
            "log",
            "erişim",
            "dijital",
        ],
    ),
    SectorId.HEALTHCARE: SectorProfile(
        id=SectorId.HEALTHCARE,
        name_en="Healthcare & HealthTech",
        name_tr="Sağlık & Sağlık Teknolojileri",
        description_en="Telemedicine, health data privacy, medical devices, pharmaceuticals, and Ministry of Health / TİTCK regulations.",
        description_tr="Uzaktan sağlık hizmetleri, sağlık verisi gizliliği, tıbbi cihazlar, ilaç ve Sağlık Bakanlığı / TİTCK mevzuatı.",
        keywords=[
            "sağlık",
            "tıbbi cihaz",
            "ilaç",
            "uzaktan sağlık",
            "hasta verisi",
            "e-nabız",
            "titck",
            "hastane",
            "klinik",
        ],
    ),
    SectorId.ENERGY: SectorProfile(
        id=SectorId.ENERGY,
        name_en="Energy & Sustainability",
        name_tr="Enerji & Sürdürülebilirlik",
        description_en="EPDK tariffs, renewable licensing, carbon reporting, ESG disclosures, and industrial energy compliance.",
        description_tr="EPDK tarifeleri, yenilenebilir enerji lisansları, karbon raporlaması, ESG ve enerji piyasası düzenlemeleri.",
        keywords=[
            "enerji",
            "epdk",
            "elektrik",
            "yenilenebilir",
            "karbon",
            "emisyon",
            "sürdürülebilirlik",
            "yeşil",
            "lisans",
            "şarj ağı",
        ],
    ),
    SectorId.AI_PRIVACY: SectorProfile(
        id=SectorId.AI_PRIVACY,
        name_en="AI Governance & Data Privacy (KVKK)",
        name_tr="Yapay Zekâ & Kişisel Veri Koruma (KVKK)",
        description_en="Personal data protection (KVKK), cross-border transfers, standard contractual clauses, automated profiling, and AI governance.",
        description_tr="Kişisel verilerin korunması (KVKK), yurt dışına veri aktarımı, standart sözleşmeler ve yapay zekâ yönetişimi.",
        keywords=[
            "kişisel veri",
            "kvkk",
            "veri sorumlusu",
            "aydınlatma",
            "açık rıza",
            "standart sözleşme",
            "yurt dışına",
            "yapay zeka",
            "yapay zekâ",
            "otomatik karar",
            "anonimleştirme",
            "ihlal bildirimi",
        ],
    ),
}


class ParsedArticle(BaseModel):
    """A single structured legal article extracted from a gazette document."""

    article_number: str = Field(
        description="Article label such as 'MADDE 1', 'GEÇİCİ MADDE 1', or 'EK MADDE 2'."
    )
    heading: str = Field(default="", description="Optional heading or title of the article.")
    text: str = Field(description="Full cleaned body text of the article.")
    amended_target: str | None = Field(
        default=None,
        description="Referenced regulation or article if this article amends an existing statute.",
    )
    previous_text: str | None = Field(
        default=None,
        description="Prior text of the amended article when available (for side-by-side diffing).",
    )


class GazetteEntry(BaseModel):
    """A single regulation, communiqué, decree, or decision in an Official Gazette issue."""

    entry_id: str = Field(description="Stable identifier (e.g. '20260415-1').")
    title: str = Field(description="Official title in the gazette table of contents.")
    title_en: str = Field(default="", description="Optional English summary title.")
    section: str = Field(
        default="YÜRÜTME VE İDARE BÖLÜMÜ",
        description="Gazette section such as Legislation, Executive, Judiciary, or Announcements.",
    )
    category: str = Field(
        default="YÖNETMELİK",
        description="Document category (KANUN, YÖNETMELİK, TEBLİĞ, CUMHURBAŞKANI KARARI, etc.).",
    )
    issuing_authority: str = Field(default="", description="Regulator or ministry issuing the act.")
    url: str = Field(default="", description="Canonical source URL on resmigazete.gov.tr.")
    content_type: Literal["html", "pdf", "text"] = "html"
    raw_text: str = Field(default="", description="Cleaned full text of the regulatory act.")
    articles: list[ParsedArticle] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)


class GazetteIssue(BaseModel):
    """A daily Official Gazette issue containing multiple regulatory entries."""

    issue_date: date
    issue_number: str = Field(description="Official Gazette issue number, e.g. '32871'.")
    is_duplicate: bool = Field(
        default=False, description="True if this is a 'Mükerrer' (extraordinary/supplement) issue."
    )
    duplicate_index: int | None = None
    source_url: str = ""
    entries: list[GazetteEntry] = Field(default_factory=list)

    @property
    def citation_prefix(self) -> str:
        """Canonical citation prefix: 'RG 15.04.2026 / Sayı: 32871'."""
        suffix = f" ({self.duplicate_index}. Mükerrer)" if self.is_duplicate and self.duplicate_index else (
            " (Mükerrer)" if self.is_duplicate else ""
        )
        return f"RG {self.issue_date.strftime('%d.%m.%Y')} / Sayı: {self.issue_number}{suffix}"


class DiffToken(BaseModel):
    """Word-level change unit inside an article diff."""

    op: Literal["equal", "delete", "insert"]
    text: str


class DiffLine(BaseModel):
    """Line-level diff entry with optional inline word-level tokens."""

    op: Literal["equal", "delete", "insert", "replace"]
    old_line_no: int | None = None
    new_line_no: int | None = None
    old_text: str = ""
    new_text: str = ""
    inline_tokens: list[DiffToken] = Field(default_factory=list)


class ArticleDiff(BaseModel):
    """GitHub-style comparison between an old regulatory article and its amended version."""

    article_label: str
    regulation_title: str = ""
    source_ref: str = ""
    old_text: str
    new_text: str
    lines: list[DiffLine] = Field(default_factory=list)
    added_words: int = 0
    removed_words: int = 0
    similarity_ratio: float = 1.0
    unified_diff: str = ""
    html_diff: str = ""
    plain_summary: str = ""


class VerificationStatus(StrEnum):
    """Outcome of deterministic post-generation citation verification."""

    VERIFIED_EXACT = "verified_exact"
    VERIFIED_FUZZY = "verified_fuzzy"
    UNVERIFIED = "unverified"
    ABSTAINED = "abstained"


class CitationVerification(BaseModel):
    """Detailed verification audit record for a single LLM-generated quote/citation."""

    status: VerificationStatus
    match_score: float = Field(ge=0.0, le=1.0)
    matched_entry_id: str | None = None
    matched_excerpt: str | None = None
    warning: str | None = None


class ImpactDirection(StrEnum):
    """Whether a regulatory update benefits, burdens, or is neutral to the company."""

    OPPORTUNITY = "opportunity"
    RISK = "risk"
    NEUTRAL = "neutral"


class CompanyScale(StrEnum):
    """Organization size band used to evaluate SME exemptions and compliance thresholds."""

    STARTUP = "startup"
    SCALEUP = "scaleup"
    ENTERPRISE = "enterprise"


ACTIVITY_CATALOG: dict[str, dict[str, str | list[str]]] = {
    "payment_emoney_license": {
        "label_en": "Payment / E-Money License (TCMB)",
        "label_tr": "Ödeme / Elektronik Para Lisansı (TCMB)",
        "keywords": ["ödeme", "elektronik para", "tcmb", "pos", "ödeme hizmeti"],
    },
    "cross_border_data_transfer": {
        "label_en": "Cross-Border Data Transfers / Global Cloud",
        "label_tr": "Yurt Dışına Veri Aktarımı / Global Bulut",
        "keywords": ["yurt dışına", "standart sözleşme", "bulut", "veri aktarımı", "kvkk"],
    },
    "ai_automated_profiling": {
        "label_en": "AI Models / Automated Profiling & Scoring",
        "label_tr": "Yapay Zekâ / Otomatik Karar & Profilleme",
        "keywords": ["yapay zekâ", "yapay zeka", "otomatik karar", "profilleme", "algoritma"],
    },
    "remote_high_value_tx": {
        "label_en": "Remote Transactions >= 5,000 TL",
        "label_tr": "5.000 TL+ Uzaktan İşlemler",
        "keywords": ["uzaktan iletişim", "5.000 tl", "kimlik doğrulama", "iki faktörlü"],
    },
    "b2c_distance_sales": {
        "label_en": "B2C E-Commerce / Distance Sales",
        "label_tr": "B2C E-Ticaret / Mesafeli Satış",
        "keywords": ["mesafeli sözleşme", "cayma hakkı", "tüketici", "iade", "kargo"],
    },
    "marketplace_intermediary": {
        "label_en": "Online Marketplace / Intermediary",
        "label_tr": "Pazaryeri / Aracı Hizmet Sağlayıcı",
        "keywords": ["aracı hizmet sağlayıcı", "pazaryeri", "elektronik ticaret"],
    },
    "rd_grants_incentives": {
        "label_en": "R&D, Technopark & Compliance Grants/Incentives",
        "label_tr": "Ar-Ge, Teknopark & Uyum Teşvik/Hibeleri",
        "keywords": ["teşvik", "hibe", "destek", "muafiyet", "vergi indirimi", "ar-ge", "teknopark"],
    },
    "ev_charging_energy": {
        "label_en": "EV Charging / Energy Licensing (EPDK)",
        "label_tr": "Şarj Ağı / Enerji Lisansı (EPDK)",
        "keywords": ["şarj ağı", "epdk", "enerji", "elektrik", "yenilenebilir"],
    },
}


class CompanyProfile(BaseModel):
    """Organization-specific profile used to filter noise and classify benefits vs. risks."""

    company_name: str = Field(default="My Organization")
    primary_sector: SectorId = SectorId.FINTECH
    secondary_sectors: list[SectorId] = Field(default_factory=list)
    scale: CompanyScale = CompanyScale.SCALEUP
    annual_revenue_band: Literal["under_50m_tl", "50m_to_500m_tl", "over_500m_tl"] = "50m_to_500m_tl"
    activities: list[str] = Field(
        default_factory=list,
        description="Active licenses, operating models, or business flags from ACTIVITY_CATALOG.",
    )
    regulators_watched: list[str] = Field(
        default_factory=list,
        description="Regulators relevant to this company (e.g., TCMB, KVKK, BDDK, Ticaret Bakanlığı).",
    )
    watch_keywords: list[str] = Field(
        default_factory=list,
        description="Priority topics, products, or incentives to boost.",
    )
    exclude_keywords: list[str] = Field(
        default_factory=list,
        description="Irrelevant domains or noise terms to filter out automatically.",
    )
    strategic_context: str = Field(
        default="",
        description="Brief description of business model and what counts as beneficial vs. harmful.",
    )

    @property
    def all_sectors(self) -> list[SectorId]:
        seen: list[SectorId] = [self.primary_sector]
        for sec in self.secondary_sectors:
            if sec not in seen:
                seen.append(sec)
        return seen


COMPANY_PROFILE_PRESETS: dict[str, CompanyProfile] = {
    "fintech_startup": CompanyProfile(
        company_name="Acme Pay Tech A.Ş.",
        primary_sector=SectorId.FINTECH,
        secondary_sectors=[SectorId.AI_PRIVACY, SectorId.SAAS],
        scale=CompanyScale.SCALEUP,
        annual_revenue_band="50m_to_500m_tl",
        activities=[
            "payment_emoney_license",
            "cross_border_data_transfer",
            "ai_automated_profiling",
            "remote_high_value_tx",
            "rd_grants_incentives",
        ],
        regulators_watched=["TCMB", "KVKK", "BDDK", "MASAK", "Sanayi ve Teknoloji Bakanlığı"],
        watch_keywords=["2FA", "olay bildirimi", "standart sözleşme", "hibe", "teşvik", "siber güvenlik"],
        exclude_keywords=["orman", "tarım", "hayvancılık", "belediye", "atama", "şarj ağı"],
        strategic_context=(
            "Licensed Turkish payment & e-money scale-up using EU cloud analytics and AI fraud scoring; "
            "processes remote payments averaging 8,000 TL and actively applies for R&D/compliance grants."
        ),
    ),
    "ecommerce_marketplace": CompanyProfile(
        company_name="Anatolia Market A.Ş.",
        primary_sector=SectorId.ECOMMERCE,
        secondary_sectors=[SectorId.AI_PRIVACY],
        scale=CompanyScale.ENTERPRISE,
        annual_revenue_band="over_500m_tl",
        activities=[
            "b2c_distance_sales",
            "marketplace_intermediary",
            "cross_border_data_transfer",
            "rd_grants_incentives",
        ],
        regulators_watched=["Ticaret Bakanlığı", "KVKK", "Rekabet Kurumu"],
        watch_keywords=["cayma hakkı", "iade", "kargo", "pazaryeri", "tüketici", "destek"],
        exclude_keywords=["orman", "tarım", "atama", "şarj ağı", "enerji"],
        strategic_context=(
            "High-volume B2C e-commerce marketplace managing seller logistics, returns, and consumer refunds."
        ),
    ),
    "ai_saas_b2b": CompanyProfile(
        company_name="NovaCloud AI Ltd.",
        primary_sector=SectorId.SAAS,
        secondary_sectors=[SectorId.AI_PRIVACY],
        scale=CompanyScale.STARTUP,
        annual_revenue_band="under_50m_tl",
        activities=[
            "cross_border_data_transfer",
            "ai_automated_profiling",
            "rd_grants_incentives",
        ],
        regulators_watched=["KVKK", "BTK", "Sanayi ve Teknoloji Bakanlığı"],
        watch_keywords=["yapay zekâ", "bulut", "standart sözleşme", "teknopark", "hibe", "vergi indirimi"],
        exclude_keywords=["orman", "tarım", "kargo", "cayma hakkı", "atama", "şarj ağı"],
        strategic_context=(
            "Technopark-based B2B AI SaaS startup exporting software globally; sensitive to KVKK cross-border "
            "data rules and actively targeting R&D tax exemptions and cybersecurity compliance grants."
        ),
    ),
}


def create_blank_company_profile() -> CompanyProfile:
    """Return a clean empty CompanyProfile for manual user entry from scratch."""
    return CompanyProfile(
        company_name="",
        primary_sector=SectorId.FINTECH,
        secondary_sectors=[],
        scale=CompanyScale.STARTUP,
        annual_revenue_band="under_50m_tl",
        activities=[],
        regulators_watched=[],
        watch_keywords=[],
        exclude_keywords=[],
        strategic_context="",
    )


def format_profile_factor(factor: str, language: Literal["en", "tr"] = "en") -> str:
    """Convert an internal factor key like 'activity:payment_emoney_license' into a friendly badge."""
    if ":" not in factor:
        return factor
    prefix, value = factor.split(":", 1)
    if prefix == "activity" and value in ACTIVITY_CATALOG:
        label = str(ACTIVITY_CATALOG[value]["label_en" if language == "en" else "label_tr"])
        return f"⚙️ {label}"
    if prefix == "sector":
        try:
            sec = SECTOR_PROFILES[SectorId(value)]
            return f"🏷️ {sec.name_en if language == 'en' else sec.name_tr}"
        except ValueError:
            return f"🏷️ {value}"
    if prefix == "regulator":
        return f"🏛️ {value}"
    if prefix == "keyword":
        return f"🔑 {value}"
    return factor


class ActionItem(BaseModel):
    """A single actionable compliance requirement extracted with mandatory source grounding."""

    title: str = Field(description="Short imperative compliance action title.")
    description: str = Field(description="Clear explanation of what changed and what teams must do.")
    impact_direction: ImpactDirection = Field(
        default=ImpactDirection.RISK,
        description=(
            "Whether this regulatory change is a 'risk' (new burden, tighter deadline, cost, penalty), "
            "'opportunity' (grant, tax relief, simplification, new digital channel), or 'neutral'."
        ),
    )
    relevance_score: int = Field(
        default=75,
        ge=0,
        le=100,
        description="Company-specific relevance score from 0 to 100.",
    )
    company_rationale: str = Field(
        default="",
        description="Why this change specifically helps or hurts the configured company profile.",
    )
    matched_profile_factors: list[str] = Field(
        default_factory=list,
        description="Company profile attributes/regulators/keywords that triggered this item.",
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
    issuing_authority: str = Field(
        default="",
        description="Regulator or ministry issuing the underlying entry.",
    )
    verification: CitationVerification | None = Field(
        default=None,
        description="Populated deterministically by guardrails.py after generation.",
    )


class ImpactReport(BaseModel):
    """Structured sectoral & company-tailored regulatory impact analysis report."""

    issue_date: date
    issue_number: str
    sector: SectorId
    company_name: str | None = None
    output_language: Literal["en", "tr"] = "en"
    summary: str = Field(description="Executive summary of how this gazette issue affects the target company.")
    affected_sectors: list[str] = Field(default_factory=list)
    abstained: bool = Field(
        default=False,
        description="True when the source documents contain no relevant changes or insufficient evidence.",
    )
    abstention_reason: str | None = None
    action_items: list[ActionItem] = Field(default_factory=list)
    risk_count: int = 0
    opportunity_count: int = 0
    neutral_count: int = 0
    filtered_out_count: int = 0
    verification_rate: float = Field(
        default=1.0,
        ge=0.0,
        le=1.0,
        description="Share of action items whose quotes passed deterministic source verification.",
    )
    provider_name: str = "demo"
    disclaimer: str = Field(
        default=(
            "Legal Disclaimer: This report is generated for automated regulatory screening and "
            "source navigation only. It does not constitute legal advice. Always verify against "
            "the official Resmî Gazete publication and qualified legal counsel."
        )
    )


class PolicyConflict(BaseModel):
    """A potential conflict or gap between an internal company policy and a new regulation."""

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
    policy_verification: CitationVerification | None = None
    regulation_verification: CitationVerification | None = None


class PolicyGapReport(BaseModel):
    """Structured result of comparing an internal policy document against regulatory changes."""

    policy_filename: str
    issue_number: str
    output_language: Literal["en", "tr"] = "en"
    overall_status: Literal["conflicts_found", "aligned", "insufficient_evidence"] = "conflicts_found"
    summary: str
    conflicts: list[PolicyConflict] = Field(default_factory=list)
    abstained: bool = False
    abstention_reason: str | None = None
    provider_name: str = "demo"
    disclaimer: str = Field(
        default=(
            "Legal Disclaimer: Automated policy gap detection highlights potential conflicts for "
            "compliance review and does not replace formal legal counsel."
        )
    )
