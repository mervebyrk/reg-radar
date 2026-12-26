"""RegRadar Streamlit UI — Company Profile Filters, Risk vs Opportunity Briefs, Diff & Policy Check."""

from __future__ import annotations

import os
from datetime import date
from pathlib import Path

import streamlit as st

from reg_radar.config import load_dotenv
from reg_radar.diff.article_diff import compute_article_diff
from reg_radar.ingestion.parser import extract_text_from_pdf_bytes
from reg_radar.ingestion.resmi_gazete import ResmiGazeteClient, load_demo_issues
from reg_radar.models import (
    ACTIVITY_CATALOG,
    COMPANY_PROFILE_PRESETS,
    SECTOR_PROFILES,
    CompanyProfile,
    CompanyScale,
    GazetteIssue,
    ImpactDirection,
    SectorId,
    VerificationStatus,
)
from reg_radar.providers.base import LLMProvider, ProviderError, create_provider
from reg_radar.providers.ollama_local import OllamaProvider
from reg_radar.rag.impact_agent import ImpactAgent, filter_report_items
from reg_radar.rag.policy_gap import PolicyGapAnalyzer

st.set_page_config(
    page_title="RegRadar — Company-Tailored Regulatory Intelligence",
    page_icon="📡",
    layout="wide",
)

DEMO_POLICY_PATH = Path(__file__).resolve().parents[1] / "data" / "demo" / "sample_kvkk_policy.md"

COMMON_REGULATORS = [
    "TCMB",
    "KVKK",
    "BDDK",
    "SPK",
    "MASAK",
    "Ticaret Bakanlığı",
    "Sanayi ve Teknoloji Bakanlığı",
    "BTK",
    "EPDK",
    "Sağlık Bakanlığı",
    "Rekabet Kurumu",
]

UI_COPY = {
    "en": {
        "subtitle": (
            "Filter regulatory noise with your Company Profile, separate Opportunities (benefits) "
            "from Risks (burdens), inspect GitHub-style article diffs, and check policy gaps — "
            "with BYOK cloud LLMs or 100% local Ollama."
        ),
        "sidebar_config": "Execution & Source",
        "mode_label": "Execution Mode",
        "source_label": "Official Gazette Source",
        "tab_profile": "🏢 Company Profile & Filters",
        "tab_digest": "📋 Impact Brief (Risk vs. Opportunity)",
        "tab_diff": "🔀 Article Diff Viewer",
        "tab_policy": "🛡️ Policy Gap Check",
        "abstention_title": "Abstention Guardrail Active",
        "diff_select_article": "Select an amended article from this issue",
        "diff_custom_toggle": "Or compare custom Old vs. New legal text",
        "policy_load_sample": "Use bundled sample policy (KVKK + Payments + E-Commerce)",
        "policy_upload": "Upload internal policy (.md, .txt, .pdf)",
        "policy_run": "Run Policy Conflict Scan",
        "disclaimer": (
            "Legal Disclaimer: RegRadar provides automated regulatory screening and source "
            "navigation only. It does not constitute legal advice. Always verify against the "
            "official Resmî Gazete publication and qualified legal counsel."
        ),
    },
    "tr": {
        "subtitle": (
            "Kurum profilinizle gereksiz mevzuat gürültüsünü eleyin; şirketinizin yararına "
            "(Fırsat) ve zararına (Risk/Yükümlülük) olan maddeleri ayırın, GitHub tarzı madde "
            "diff'i inceleyin ve iç politika çakışmalarını kontrol edin."
        ),
        "sidebar_config": "Çalışma Modu & Kaynak",
        "mode_label": "Çalışma Modu",
        "source_label": "Resmî Gazete Kaynağı",
        "tab_profile": "🏢 Kurum Profili & Filtreler",
        "tab_digest": "📋 Etki Özeti (Yarar / Zarar)",
        "tab_diff": "🔀 Madde Diff Görüntüleyici",
        "tab_policy": "🛡️ İç Politika Çakışma Kontrolü",
        "abstention_title": "Çekimserlik (Abstention) Kuralı Aktif",
        "diff_select_article": "Bu sayıdaki değişiklik yapılan maddelerden seçin",
        "diff_custom_toggle": "Veya kendi Eski / Yeni madde metninizi karşılaştırın",
        "policy_load_sample": "Örnek iç politikayı kullan (KVKK + Ödeme + E-Ticaret)",
        "policy_upload": "İç politika dokümanı yükle (.md, .txt, .pdf)",
        "policy_run": "Çakışma Analizini Başlat",
        "disclaimer": (
            "Yasal Uyarı: RegRadar yalnızca otomatik ön tarama ve kaynak yönlendirme amaçlıdır; "
            "hukuki danışmanlık yerine geçmez. Nihai kararlar için Resmî Gazete metnini ve uzman "
            "hukuk görüşünü esas alınız."
        ),
    },
}


def _verification_badge(status: VerificationStatus | None, lang: str) -> str:
    if status == VerificationStatus.VERIFIED_EXACT:
        return "✅ Exact Source Quote Verified" if lang == "en" else "✅ Birebir Kaynak Doğrulandı"
    if status == VerificationStatus.VERIFIED_FUZZY:
        return "🟡 Fuzzy Source Match" if lang == "en" else "🟡 Yakın Kaynak Eşleşmesi"
    if status == VerificationStatus.ABSTAINED:
        return "ℹ️ Abstained" if lang == "en" else "ℹ️ Çekimser"
    return "⚠️ Unverified — Check Source" if lang == "en" else "⚠️ Doğrulanamadı — Kaynağı Kontrol Edin"


def _direction_badge(direction: ImpactDirection, lang: str) -> str:
    if direction == ImpactDirection.OPPORTUNITY:
        return "🟢 OPPORTUNITY (Beneficial)" if lang == "en" else "🟢 YARARIMIZA (Fırsat / Avantaj)"
    if direction == ImpactDirection.RISK:
        return "🔴 RISK / BURDEN (Harmful)" if lang == "en" else "🔴 ZARARIMIZA (Risk / Yükümlülük)"
    return "⚪ NEUTRAL (Informational)" if lang == "en" else "⚪ NÖTR (Bilgilendirme)"


def _parse_csv_tags(raw: str) -> list[str]:
    return [part.strip() for part in raw.split(",") if part.strip()]


def _get_active_profile() -> CompanyProfile:
    if "company_profile" not in st.session_state:
        st.session_state["company_profile"] = COMPANY_PROFILE_PRESETS["fintech_startup"].model_copy(
            deep=True
        )
    return st.session_state["company_profile"]


def _render_company_profile_tab(lang: str) -> CompanyProfile:
    """Interactive Company Profile builder used for pre-filtering and Benefit/Risk analysis."""
    st.subheader(
        "🏢 Configure Your Organization Profile"
        if lang == "en"
        else "🏢 Kurum Bilgileri ve Filtreleme Profili"
    )
    st.caption(
        "Define your company's licenses, operating activities, regulators, and noise exclusions. "
        "RegRadar uses this profile to filter out irrelevant laws and classify each update as "
        "an **Opportunity (benefit)** or **Risk (burden)** specifically for your business."
        if lang == "en"
        else "Şirketinizin lisanslarını, faaliyet alanlarını, takip ettiği kurumları ve hariç "
        "tutulacak gürültü konularını girin. RegRadar ilgisiz maddeleri eler ve her düzenlemeyi "
        "şirketinize özel **Yararımıza (Fırsat)** veya **Zararımıza (Risk/Yükümlülük)** olarak ayırır."
    )

    p_col1, p_col2 = st.columns([2, 1])
    with p_col1:
        preset_key = st.selectbox(
            "Load a Quick Company Preset" if lang == "en" else "Hazır Kurum Şablonu Yükle",
            options=["fintech_startup", "ecommerce_marketplace", "ai_saas_b2b"],
            format_func=lambda k: {
                "fintech_startup": "💳 Fintech & Payment Scale-up (Acme Pay Tech A.Ş.)",
                "ecommerce_marketplace": "🛒 E-Commerce Marketplace (Anatolia Market A.Ş.)",
                "ai_saas_b2b": "🤖 B2B AI SaaS Startup (NovaCloud AI Ltd.)",
            }[k],
        )
        if st.button(
            "Apply Preset" if lang == "en" else "Şablonu Uygula",
            use_container_width=False,
        ):
            st.session_state["company_profile"] = COMPANY_PROFILE_PRESETS[preset_key].model_copy(
                deep=True
            )
            st.rerun()

    with p_col2:
        uploaded_profile = st.file_uploader(
            "Import Profile (.json)" if lang == "en" else "Profil İçe Aktar (.json)",
            type=["json"],
        )
        if uploaded_profile is not None:
            try:
                loaded = CompanyProfile.model_validate_json(
                    uploaded_profile.read().decode("utf-8")
                )
                st.session_state["company_profile"] = loaded
                st.success(f"Loaded profile: {loaded.company_name}")
            except Exception as exc:
                st.error(f"Invalid profile JSON: {exc}")

    current = _get_active_profile()
    st.divider()

    c1, c2, c3 = st.columns([2, 1, 1])
    company_name = c1.text_input(
        "Company Name" if lang == "en" else "Şirket / Kurum Adı",
        value=current.company_name,
    )
    scale = c2.selectbox(
        "Company Scale" if lang == "en" else "Kurum Ölçeği",
        options=list(CompanyScale),
        index=list(CompanyScale).index(current.scale),
        format_func=lambda s: {
            CompanyScale.STARTUP: "Startup / SME (<50)" if lang == "en" else "Startup / KOBİ (<50)",
            CompanyScale.SCALEUP: "Scale-up (50-250)" if lang == "en" else "Orta Ölçek (50-250)",
            CompanyScale.ENTERPRISE: "Enterprise (250+)" if lang == "en" else "Büyük Kurum (250+)",
        }[s],
    )
    revenue_options = ["under_50m_tl", "50m_to_500m_tl", "over_500m_tl"]
    revenue_band = c3.selectbox(
        "Annual Revenue Band" if lang == "en" else "Yıllık Ciro Bandı",
        options=revenue_options,
        index=revenue_options.index(current.annual_revenue_band),
        format_func=lambda r: {
            "under_50m_tl": "< 50M TL",
            "50m_to_500m_tl": "50M – 500M TL",
            "over_500m_tl": "> 500M TL",
        }[r],
    )

    s1, s2 = st.columns(2)
    primary_sector = s1.selectbox(
        "Primary Sector" if lang == "en" else "Ana Sektör",
        options=list(SectorId),
        index=list(SectorId).index(current.primary_sector),
        format_func=lambda s: SECTOR_PROFILES[s].name_en if lang == "en" else SECTOR_PROFILES[s].name_tr,
    )
    secondary_sectors = s2.multiselect(
        "Secondary / Cross-Cutting Sectors" if lang == "en" else "İkincil / Kesişen Sektörler",
        options=[s for s in SectorId if s != primary_sector],
        default=[s for s in current.secondary_sectors if s != primary_sector],
        format_func=lambda s: SECTOR_PROFILES[s].name_en if lang == "en" else SECTOR_PROFILES[s].name_tr,
    )

    activities = st.multiselect(
        "Active Licenses, Operations & Risk/Benefit Triggers"
        if lang == "en"
        else "Aktif Lisanslar, Operasyonlar ve Filtreleme Kriterleri",
        options=list(ACTIVITY_CATALOG.keys()),
        default=[a for a in current.activities if a in ACTIVITY_CATALOG],
        format_func=lambda k: str(
            ACTIVITY_CATALOG[k]["label_en" if lang == "en" else "label_tr"]
        ),
    )

    all_reg_options = list(dict.fromkeys([*COMMON_REGULATORS, *current.regulators_watched]))
    regulators_watched = st.multiselect(
        "Watched Regulatory Authorities" if lang == "en" else "Takip Edilen Düzenleyici Kurumlar",
        options=all_reg_options,
        default=current.regulators_watched,
    )

    k1, k2 = st.columns(2)
    watch_kw_raw = k1.text_input(
        "Priority Watch Keywords (boosts relevance, comma-separated)"
        if lang == "en"
        else "Öncelikli Anahtar Kelimeler (ilgi puanını artırır, virgülle ayırın)",
        value=", ".join(current.watch_keywords),
    )
    exclude_kw_raw = k2.text_input(
        "Exclude / Noise Keywords (auto-filtered out, comma-separated)"
        if lang == "en"
        else "Hariç Tutulacak / Gürültü Kelimeleri (otomatik elenir, virgülle ayırın)",
        value=", ".join(current.exclude_keywords),
    )

    strategic_context = st.text_area(
        "Company Business Model & Strategic Context (used by LLM to judge Risk vs. Opportunity)"
        if lang == "en"
        else "Şirket İş Modeli & Stratejik Bağlam (LLM'in Yarar/Zarar ayrımı yapması için)",
        value=current.strategic_context,
        height=90,
    )

    updated = CompanyProfile(
        company_name=company_name.strip() or "My Organization",
        primary_sector=primary_sector,
        secondary_sectors=secondary_sectors,
        scale=scale,
        annual_revenue_band=revenue_band,
        activities=activities,
        regulators_watched=regulators_watched,
        watch_keywords=_parse_csv_tags(watch_kw_raw),
        exclude_keywords=_parse_csv_tags(exclude_kw_raw),
        strategic_context=strategic_context.strip(),
    )
    st.session_state["company_profile"] = updated

    st.download_button(
        label="⬇️ Export Company Profile (.json)" if lang == "en" else "⬇️ Kurum Profilini İndir (.json)",
        data=updated.model_dump_json(indent=2),
        file_name="company_profile.json",
        mime="application/json",
    )
    return updated


def _build_sidebar() -> tuple[str, LLMProvider | None, GazetteIssue | None]:
    with st.sidebar:
        st.title("📡 RegRadar")
        lang = st.radio(
            "Language / Dil",
            options=["en", "tr"],
            format_func=lambda x: "English (Primary)" if x == "en" else "Türkçe",
            horizontal=True,
        )
        copy = UI_COPY[lang]
        st.divider()
        st.subheader(copy["sidebar_config"])

        mode = st.selectbox(
            copy["mode_label"],
            options=[
                "demo",
                "ollama",
                "gemini",
                "openai",
                "anthropic",
                "grok",
            ],
            format_func=lambda m: {
                "demo": "⚡ Demo Mode (Zero API Key)",
                "ollama": "🔒 Local Ollama (100% Private / KVKK)",
                "gemini": "☁️ Google Gemini (BYOK)",
                "openai": "☁️ OpenAI (BYOK)",
                "anthropic": "☁️ Anthropic Claude (BYOK)",
                "grok": "☁️ xAI Grok (BYOK)",
            }[m],
        )

        provider: LLMProvider | None = None
        if mode == "ollama":
            ollama_url = st.text_input("Ollama Base URL", value="http://localhost:11434")
            probe = OllamaProvider(base_url=ollama_url)
            available = probe.list_local_models()
            if available:
                st.success(f"Ollama online ({len(available)} local model(s))")
                model_name = st.selectbox("Local Model", options=available)
            else:
                st.info("Ollama not detected locally. Start with `ollama serve`.")
                model_name = st.text_input("Local Model", value="qwen3:8b")
            provider = OllamaProvider(model=model_name, base_url=ollama_url)
        elif mode in {"openai", "anthropic", "grok", "gemini"}:
            load_dotenv()
            default_models = {
                "openai": os.getenv("OPENAI_MODEL", "gpt-4.1-mini"),
                "anthropic": os.getenv("ANTHROPIC_MODEL", "claude-sonnet-4-20250514"),
                "grok": os.getenv("XAI_MODEL", "grok-3-mini"),
                "gemini": os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite"),
            }
            env_key_names = {
                "openai": "OPENAI_API_KEY",
                "anthropic": "ANTHROPIC_API_KEY",
                "grok": "XAI_API_KEY",
                "gemini": "GEMINI_API_KEY",
            }
            env_key = os.getenv(env_key_names[mode], "")
            api_key_input = st.text_input(
                f"{mode.title()} API Key (BYOK — optional if set in .env)",
                type="password",
            )
            effective_key = api_key_input or env_key
            if env_key and not api_key_input:
                st.success(f"Loaded `{env_key_names[mode]}` from local `.env`.")
            model_name = st.text_input("Model", value=default_models[mode])
            if effective_key:
                provider = create_provider(mode, api_key=effective_key, model=model_name)
            else:
                st.warning("Enter an API key above, or switch to Demo / Local Ollama mode.")

        st.divider()
        source_mode = st.radio(
            copy["source_label"],
            options=["demo_data", "live_rg"],
            format_func=lambda s: (
                "Bundled Demo Issues (Instant)" if s == "demo_data" else "Live resmigazete.gov.tr"
            ),
        )

        selected_issue: GazetteIssue | None = None
        if source_mode == "demo_data":
            demo_issues = load_demo_issues()
            if demo_issues:
                selected_issue = st.selectbox(
                    "Official Gazette Issue",
                    options=demo_issues,
                    format_func=lambda iss: (
                        f"{iss.issue_date.isoformat()} — Issue {iss.issue_number} "
                        f"({len(iss.entries)} acts)"
                    ),
                )
        else:
            target_date = st.date_input("Publication Date", value=date.today())
            max_entries = st.slider("Max entries to fetch", min_value=2, max_value=20, value=8)
            if st.button("Fetch Live Official Gazette", use_container_width=True):
                with st.spinner("Fetching resmigazete.gov.tr..."):
                    try:
                        with ResmiGazeteClient() as client:
                            st.session_state["live_issue"] = client.fetch_daily_issue(
                                target_date, max_entries=max_entries
                            )
                    except Exception as exc:
                        st.error(f"Could not fetch live issue: {exc}")
            selected_issue = st.session_state.get("live_issue")

        active_profile = _get_active_profile()
        st.divider()
        st.markdown(
            f"**Active Profile:** `{active_profile.company_name}`  \n"
            f"Activities: `{len(active_profile.activities)}` | "
            f"Exclusions: `{len(active_profile.exclude_keywords)}`"
        )
        st.caption(copy["disclaimer"])

    return lang, provider, selected_issue


def main() -> None:
    lang, provider, issue = _build_sidebar()
    copy = UI_COPY[lang]

    st.title("📡 RegRadar")
    st.caption(copy["subtitle"])

    tab_digest, tab_profile, tab_diff, tab_policy = st.tabs(
        [copy["tab_digest"], copy["tab_profile"], copy["tab_diff"], copy["tab_policy"]]
    )

    # Render profile tab so changes immediately update session state
    with tab_profile:
        company_profile = _render_company_profile_tab(lang)

    if issue is None:
        with tab_digest:
            st.info("Select a bundled demo issue or fetch a live date from the sidebar to begin.")
        return

    # --- TAB 1: COMPANY-TAILORED IMPACT BRIEF (RISK VS OPPORTUNITY) ---
    with tab_digest:
        top1, top2, top3, top4 = st.columns(4)
        top1.metric("Company Profile", company_profile.company_name)
        top2.metric("Official Gazette", f"{issue.issue_date.isoformat()} (#{issue.issue_number})")
        top3.metric("Total Gazette Acts", len(issue.entries))
        top4.metric("Provider", provider.name if provider else "demo (offline)")

        try:
            agent = ImpactAgent(provider=provider)
            report = agent.analyze(
                issue,
                company_profile.primary_sector,
                company_profile=company_profile,
                output_language=lang,
            )
        except ProviderError as exc:
            st.error(str(exc))
            report = None

        if report is not None:
            st.info(report.summary)

            k1, k2, k3, k4, k5 = st.columns(5)
            k1.metric("🔴 Risks (Zararımıza)" if lang == "tr" else "🔴 Risks / Burdens", report.risk_count)
            k2.metric(
                "🟢 Fırsat (Yararımıza)" if lang == "tr" else "🟢 Opportunities",
                report.opportunity_count,
            )
            k3.metric("⚪ Nötr" if lang == "tr" else "⚪ Neutral", report.neutral_count)
            k4.metric(
                "🧹 Elenen Gürültü" if lang == "tr" else "🧹 Filtered Noise",
                report.filtered_out_count,
            )
            k5.metric(
                "🛡️ Kaynak Doğrulama" if lang == "tr" else "🛡️ Citation Shield",
                f"{report.verification_rate:.0%}",
            )

            if report.abstained:
                st.warning(f"**{copy['abstention_title']}:** {report.abstention_reason}")
            else:
                st.divider()
                f1, f2, f3, f4 = st.columns([2, 1.5, 1.5, 2])
                direction_choice = f1.radio(
                    "Impact Filter" if lang == "en" else "Yarar / Zarar Filtresi",
                    options=["all", "risk", "opportunity", "neutral"],
                    format_func=lambda d: {
                        "all": "All" if lang == "en" else "Tümü",
                        "risk": "🔴 Risks" if lang == "en" else "🔴 Zararımıza",
                        "opportunity": "🟢 Opportunities" if lang == "en" else "🟢 Yararımıza",
                        "neutral": "⚪ Neutral" if lang == "en" else "⚪ Nötr",
                    }[d],
                    horizontal=True,
                )
                min_rel = f2.slider(
                    "Min Relevance" if lang == "en" else "Min. İlgi Puanı",
                    min_value=0,
                    max_value=100,
                    value=0,
                    step=5,
                )
                sev_filter = f3.multiselect(
                    "Severity" if lang == "en" else "Önem Derecesi",
                    options=["high", "medium", "low"],
                    default=["high", "medium", "low"],
                )
                available_auths = sorted(
                    {i.issuing_authority for i in report.action_items if i.issuing_authority}
                )
                auth_filter = f4.multiselect(
                    "Regulator" if lang == "en" else "Düzenleyici Kurum",
                    options=available_auths,
                    default=available_auths,
                )

                filtered_items = filter_report_items(
                    report,
                    direction=direction_choice,
                    min_relevance=min_rel,
                    severities=sev_filter or None,
                    authorities=auth_filter or None,
                )

                st.caption(
                    f"Showing **{len(filtered_items)}** of **{len(report.action_items)}** items "
                    f"(sorted by company relevance)."
                    if lang == "en"
                    else f"**{len(report.action_items)}** maddeden **{len(filtered_items)}** tanesi "
                    "gösteriliyor (şirket ilgi puanına göre sıralı)."
                )

                if not filtered_items:
                    st.info(
                        "No items match the current view filters. Relax the direction or relevance slider."
                        if lang == "en"
                        else "Seçili filtrelerle eşleşen madde yok. Filtreyi genişletebilirsiniz."
                    )

                for idx, item in enumerate(filtered_items, start=1):
                    dir_badge = _direction_badge(item.impact_direction, lang)
                    shield_badge = _verification_badge(
                        item.verification.status if item.verification else None, lang
                    )
                    with st.container(border=True):
                        h1, h2 = st.columns([4, 1])
                        h1.markdown(f"#### {idx}. {item.title}")
                        h2.markdown(f"**{item.relevance_score}/100**  \n{dir_badge}")

                        if item.company_rationale:
                            if item.impact_direction == ImpactDirection.OPPORTUNITY:
                                st.success(item.company_rationale)
                            elif item.impact_direction == ImpactDirection.RISK:
                                st.error(item.company_rationale)
                            else:
                                st.info(item.company_rationale)

                        st.markdown(item.description)

                        meta_cols = st.columns([2, 1.2, 2])
                        meta_cols[0].markdown(f"**Citation:** `{item.source_ref}`")
                        meta_cols[1].markdown(
                            f"**Deadline:** `{item.deadline or 'Not specified'}`"
                        )
                        meta_cols[2].markdown(f"**Shield:** {shield_badge}")

                        if item.matched_profile_factors:
                            tags_str = " ".join(
                                f"`{tag}`" for tag in item.matched_profile_factors[:6]
                            )
                            st.caption(
                                f"Matched Company Profile Factors: {tags_str}"
                                if lang == "en"
                                else f"Eşleşen Kurum Profili Kriterleri: {tags_str}"
                            )

                        with st.expander("Verbatim Source Quote"):
                            st.code(item.quote, language=None)
                            if item.verification and item.verification.warning:
                                st.warning(item.verification.warning)

    # --- TAB 3: GITHUB-STYLE ARTICLE DIFF VIEWER ---
    with tab_diff:
        amendable_articles = [
            (entry, art)
            for entry in issue.entries
            for art in entry.articles
            if art.previous_text
        ]
        custom_mode = st.toggle(copy["diff_custom_toggle"], value=not bool(amendable_articles))

        if not custom_mode and amendable_articles:
            chosen_entry, chosen_article = st.selectbox(
                copy["diff_select_article"],
                options=amendable_articles,
                format_func=lambda pair: (
                    f"{pair[0].issuing_authority} — {pair[1].article_number}: "
                    f"{pair[1].heading or pair[0].title[:65]}"
                ),
            )
            old_text = chosen_article.previous_text or ""
            new_text = chosen_article.text
            diff_result = compute_article_diff(
                old_text,
                new_text,
                article_label=chosen_article.article_number,
                regulation_title=chosen_entry.title_en or chosen_entry.title,
                source_ref=f"{issue.citation_prefix} / {chosen_article.article_number}",
                summary_language=lang,
            )
            st.success(diff_result.plain_summary)
            st.markdown(diff_result.html_diff, unsafe_allow_html=True)
            with st.expander("Raw Unified Diff"):
                st.code(diff_result.unified_diff, language="diff")
        else:
            left, right = st.columns(2)
            old_input = left.text_area(
                "Previous Article Text",
                value=(
                    "Ödeme hizmeti sağlayıcıları güvenlik olaylarını tespit anından itibaren "
                    "en geç 72 saat içinde yazılı olarak bildirmekle yükümlüdür."
                ),
                height=180,
            )
            new_input = right.text_area(
                "Amended Article Text",
                value=(
                    "Ödeme hizmeti sağlayıcıları müşteri verilerini etkileyen kritik güvenlik "
                    "olaylarını tespit anından itibaren en geç 24 saat içinde elektronik ortamda "
                    "bildirmekle yükümlüdür."
                ),
                height=180,
            )
            diff_result = compute_article_diff(
                old_input,
                new_input,
                article_label="MADDE 1",
                regulation_title="Custom Article Comparison",
                summary_language=lang,
            )
            st.success(diff_result.plain_summary)
            st.markdown(diff_result.html_diff, unsafe_allow_html=True)

    # --- TAB 4: INTERNAL POLICY GAP CHECK ---
    with tab_policy:
        use_sample = st.checkbox(copy["policy_load_sample"], value=True)
        policy_text = ""
        policy_filename = "sample_kvkk_policy.md"

        if use_sample and DEMO_POLICY_PATH.exists():
            policy_text = DEMO_POLICY_PATH.read_text(encoding="utf-8")
            with st.expander("Preview Sample Policy (`sample_kvkk_policy.md`)"):
                st.markdown(policy_text)
        else:
            uploaded = st.file_uploader(copy["policy_upload"], type=["md", "txt", "pdf"])
            if uploaded is not None:
                policy_filename = uploaded.name
                raw_bytes = uploaded.read()
                if uploaded.name.lower().endswith(".pdf"):
                    policy_text = extract_text_from_pdf_bytes(raw_bytes)
                else:
                    policy_text = raw_bytes.decode("utf-8", errors="replace")

        if st.button(copy["policy_run"], type="primary") and policy_text.strip():
            try:
                analyzer = PolicyGapAnalyzer(provider=provider)
                gap_report = analyzer.analyze(
                    policy_text,
                    issue,
                    policy_filename=policy_filename,
                    output_language=lang,
                )
                st.info(gap_report.summary)
                if not gap_report.conflicts:
                    st.success("No direct policy conflicts detected against this issue.")
                for idx, conflict in enumerate(gap_report.conflicts, start=1):
                    with st.container(border=True):
                        st.markdown(
                            f"#### {idx}. 🚨 `{conflict.policy_section}` — Risk: `{conflict.risk_level.upper()}`"
                        )
                        st.markdown(f"**Gap Analysis:** {conflict.explanation}")
                        st.markdown(f"**Recommended Update:** {conflict.recommended_update}")
                        c1, c2 = st.columns(2)
                        with c1:
                            p_badge = _verification_badge(
                                conflict.policy_verification.status
                                if conflict.policy_verification
                                else None,
                                lang,
                            )
                            st.caption(f"Internal Policy Quote ({p_badge})")
                            st.code(conflict.policy_excerpt, language=None)
                        with c2:
                            r_badge = _verification_badge(
                                conflict.regulation_verification.status
                                if conflict.regulation_verification
                                else None,
                                lang,
                            )
                            st.caption(f"Official Gazette `{conflict.source_ref}` ({r_badge})")
                            st.code(conflict.regulation_quote, language=None)
            except ProviderError as exc:
                st.error(str(exc))


if __name__ == "__main__":
    main()
