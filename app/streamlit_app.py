"""RegRadar Streamlit UI — Demo, Local Ollama (KVKK-friendly), and Cloud BYOK."""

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
    SECTOR_PROFILES,
    GazetteIssue,
    SectorId,
    VerificationStatus,
)
from reg_radar.providers.base import LLMProvider, ProviderError, create_provider
from reg_radar.providers.ollama_local import OllamaProvider
from reg_radar.rag.impact_agent import ImpactAgent
from reg_radar.rag.policy_gap import PolicyGapAnalyzer

st.set_page_config(
    page_title="RegRadar — Regulatory Diff & Compliance Agent",
    page_icon="📡",
    layout="wide",
)

DEMO_POLICY_PATH = Path(__file__).resolve().parents[1] / "data" / "demo" / "sample_kvkk_policy.md"

UI_COPY = {
    "en": {
        "subtitle": "Open-source, citation-verified regulatory monitor with GitHub-style article diffs, policy gap checks, BYOK cloud LLMs, and 100% local Ollama support.",
        "sidebar_config": "Configuration",
        "mode_label": "Execution Mode",
        "source_label": "Official Gazette Source",
        "sector_label": "Industry Sector Profile",
        "tab_digest": "📋 Daily Impact Brief",
        "tab_diff": "🔀 Article Diff Viewer",
        "tab_policy": "🛡️ Policy Gap Check",
        "run_analysis": "Generate Verified Impact Brief",
        "verified_badge": "Verified",
        "unverified_badge": "Needs Verification",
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
        "subtitle": "GitHub tarzı madde diff'leri, iç politika çakışma kontrolü, BYOK bulut modelleri ve %100 yerel Ollama (KVKK dostu) destekli açık kaynak mevzuat takip ajanı.",
        "sidebar_config": "Ayarlar",
        "mode_label": "Çalışma Modu",
        "source_label": "Resmî Gazete Kaynağı",
        "sector_label": "Sektör Profili",
        "tab_digest": "📋 Günlük Etki Özeti",
        "tab_diff": "🔀 Madde Diff Görüntüleyici",
        "tab_policy": "🛡️ İç Politika Çakışma Kontrolü",
        "run_analysis": "Kaynak Doğrulamalı Özet Üret",
        "verified_badge": "Doğrulandı",
        "unverified_badge": "Doğrulama Gerekli",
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


def _build_sidebar() -> tuple[str, LLMProvider | None, GazetteIssue | None, SectorId]:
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
                "openai",
                "anthropic",
                "grok",
                "gemini",
            ],
            format_func=lambda m: {
                "demo": "⚡ Demo Mode (Zero API Key)",
                "ollama": "🔒 Local Ollama (100% Private / KVKK)",
                "openai": "☁️ OpenAI (BYOK)",
                "anthropic": "☁️ Anthropic Claude (BYOK)",
                "grok": "☁️ xAI Grok (BYOK)",
                "gemini": "☁️ Google Gemini (BYOK)",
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
                "gemini": os.getenv("GEMINI_MODEL", "gemini-helium"),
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

        sector = st.selectbox(
            copy["sector_label"],
            options=list(SectorId),
            format_func=lambda s: (
                SECTOR_PROFILES[s].name_en if lang == "en" else SECTOR_PROFILES[s].name_tr
            ),
        )

        st.divider()
        st.caption(copy["disclaimer"])

    return lang, provider, selected_issue, sector


def main() -> None:
    lang, provider, issue, sector = _build_sidebar()
    copy = UI_COPY[lang]

    st.title("📡 RegRadar")
    st.caption(copy["subtitle"])

    if issue is None:
        st.info("Select a bundled demo issue or fetch a live date from the sidebar to begin.")
        return

    col1, col2, col3, col4 = st.columns(4)
    col1.metric("Official Gazette Date", issue.issue_date.isoformat())
    col2.metric("Issue Number", issue.issue_number)
    col3.metric("Regulatory Acts", len(issue.entries))
    col4.metric("Provider", provider.name if provider else "demo (offline)")

    tab_digest, tab_diff, tab_policy = st.tabs(
        [copy["tab_digest"], copy["tab_diff"], copy["tab_policy"]]
    )

    # --- TAB 1: DAILY IMPACT BRIEF ---
    with tab_digest:
        try:
            agent = ImpactAgent(provider=provider)
            report = agent.analyze(issue, sector, output_language=lang)
        except ProviderError as exc:
            st.error(str(exc))
            report = None

        if report is not None:
            st.markdown(f"### {issue.citation_prefix}")
            st.info(report.summary)

            m1, m2, m3 = st.columns(3)
            m1.metric("Action Items", len(report.action_items))
            m2.metric("Citation Verification Rate", f"{report.verification_rate:.0%}")
            m3.metric(
                "Abstention Triggered",
                "Yes" if report.abstained else "No",
            )

            if report.abstained:
                st.warning(f"**{copy['abstention_title']}:** {report.abstention_reason}")
            else:
                for idx, item in enumerate(report.action_items, start=1):
                    sev_icon = {"high": "🔴", "medium": "🟠", "low": "🟢"}[item.severity]
                    badge = _verification_badge(
                        item.verification.status if item.verification else None, lang
                    )
                    with st.container(border=True):
                        st.markdown(f"#### {idx}. {sev_icon} {item.title}")
                        st.markdown(item.description)
                        meta_cols = st.columns([2, 1, 2])
                        meta_cols[0].markdown(f"**Citation:** `{item.source_ref}`")
                        meta_cols[1].markdown(
                            f"**Deadline:** `{item.deadline or 'Not specified'}`"
                        )
                        meta_cols[2].markdown(f"**Shield:** {badge}")
                        with st.expander("Verbatim Source Quote"):
                            st.code(item.quote, language=None)
                            if item.verification and item.verification.warning:
                                st.warning(item.verification.warning)

    # --- TAB 2: GITHUB-STYLE ARTICLE DIFF VIEWER ---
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

    # --- TAB 3: INTERNAL POLICY GAP CHECK ---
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
