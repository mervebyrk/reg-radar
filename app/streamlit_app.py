"""RegRadar Streamlit UI — Intuitive, non-technical friendly regulatory monitoring workspace."""

from __future__ import annotations

import hashlib
import html
import os
from datetime import date, timedelta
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
    ImpactReport,
    SectorId,
    VerificationStatus,
    create_blank_company_profile,
    format_profile_factor,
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

LIVE_CATEGORIES = [
    "YÖNETMELİK",
    "TEBLİĞ",
    "KANUN",
    "CUMHURBAŞKANI KARARI",
    "CUMHURBAŞKANLIĞI KARARNAMESİ",
    "KURUL KARARI",
    "GENELGE",
    "KARAR",
    "DİĞER",
]

DEFAULT_LIVE_CATEGORIES = [
    "YÖNETMELİK",
    "TEBLİĞ",
    "KANUN",
    "CUMHURBAŞKANI KARARI",
    "KURUL KARARI",
]

UI_COPY = {
    "en": {
        "subtitle": (
            "Track Official Gazette updates tailored to your company — filter out irrelevant noise, "
            "separate Opportunities (benefits) from Risks (burdens), inspect red/green legal diffs, "
            "and spot conflicts in your internal policies."
        ),
        "how_it_works_title": "👋 New here? How RegRadar works in 3 simple steps",
        "how_it_works_body": (
            "1. **Set Your Company Profile (`🏢 Company Profile` tab):** Enter your company details "
            "manually (or load a template) so RegRadar knows what matters to you and what noise to skip.\n"
            "2. **Review Risks vs. Opportunities (`📋 Impact Brief` tab):** Every update is classified "
            "as a **🔴 Risk/Burden** or **🟢 Opportunity/Benefit** and checked word-for-word against the official text.\n"
            "3. **Inspect Changes & Policies (`🔀 Article Diff` & `🛡️ Policy Gap Check`):** See red/green "
            "before-and-after diffs and upload your own KVKK/contract policy to catch outdated clauses."
        ),
        "sidebar_engine": "1. AI Engine",
        "sidebar_source": "2. Official Gazette Source",
        "tab_digest": "📋 Impact Brief (Risk vs. Opportunity)",
        "tab_profile": "🏢 Company Profile & Filters",
        "tab_diff": "🔀 Article Diff Viewer",
        "tab_policy": "🛡️ Policy Gap Check",
        "abstention_title": "No Relevant Impact Detected (Safety Guardrail)",
        "diff_select_article": "Choose an amended article from this Official Gazette issue",
        "diff_custom_toggle": "Compare your own Old vs. New legal text instead",
        "disclaimer": (
            "Legal Disclaimer: RegRadar provides automated regulatory screening and source "
            "navigation only. It does not constitute legal advice. Always verify against the "
            "official Resmî Gazete publication and qualified legal counsel."
        ),
    },
    "tr": {
        "subtitle": (
            "Resmî Gazete değişikliklerini şirketiniz özelinde takip edin — ilgisiz gürültüyü eleyin, "
            "Yararımıza (Fırsat) ve Zararımıza (Risk/Yükümlülük) maddeleri ayırın, kırmızı/yeşil madde "
            "farklarını görün ve iç politikalarınızdaki çakışmaları yakalayın."
        ),
        "how_it_works_title": "👋 İlk kez mi kullanıyorsunuz? 3 adımda nasıl çalışır?",
        "how_it_works_body": (
            "1. **Kurum Profilinizi Oluşturun (`🏢 Kurum Profili` sekmesi):** Şirket bilgilerinizi "
            "elle girin (veya hazır şablondan başlayın). Sistem hangi kurum/konuların sizi ilgilendirdiğini "
            "ve hangilerinin gürültü olduğunu buradan öğrenir.\n"
            "2. **Yarar / Zarar Özetini İnceleyin (`📋 Etki Özeti` sekmesi):** Her düzenleme şirketiniz "
            "için **🔴 Zararımıza (Risk)** veya **🟢 Yararımıza (Fırsat)** olarak ayrılır ve birebir "
            "Resmî Gazete metniyle doğrulanır.\n"
            "3. **Madde Farkı & İç Politika Kontrolü (`🔀 Madde Diff` ve `🛡️ İç Politika`):** Eski/yeni "
            "metin farklarını kırmızı/yeşil görün ve kendi KVKK/sözleşme belgenizi yükleyip çakışmaları tarayın."
        ),
        "sidebar_engine": "1. Yapay Zekâ Motoru",
        "sidebar_source": "2. Resmî Gazete Kaynağı",
        "tab_digest": "📋 Etki Özeti (Yarar / Zarar)",
        "tab_profile": "🏢 Kurum Profili & Filtreler",
        "tab_diff": "🔀 Madde Diff Görüntüleyici",
        "tab_policy": "🛡️ İç Politika Çakışma Kontrolü",
        "abstention_title": "Kurumunuzu Etkileyen Madde Bulunmadı (Güvenlik Kuralı)",
        "diff_select_article": "Bu Resmî Gazete sayısında değişikliğe uğrayan maddelerden seçin",
        "diff_custom_toggle": "Bunun yerine kendi Eski / Yeni metnimi karşılaştırmak istiyorum",
        "disclaimer": (
            "Yasal Uyarı: RegRadar yalnızca otomatik ön tarama ve kaynak yönlendirme amaçlıdır; "
            "hukuki danışmanlık yerine geçmez. Nihai kararlar için Resmî Gazete metnini ve uzman "
            "hukuk görüşünü esas alınız."
        ),
    },
}


def _verification_badge(status: VerificationStatus | None, lang: str) -> str:
    if status == VerificationStatus.VERIFIED_EXACT:
        return "✅ Verified Word-for-Word" if lang == "en" else "✅ Birebir Kaynak Doğrulandı"
    if status == VerificationStatus.VERIFIED_FUZZY:
        return "🟡 Close Source Match" if lang == "en" else "🟡 Yakın Kaynak Eşleşmesi"
    if status == VerificationStatus.ABSTAINED:
        return "ℹ️ No Impact" if lang == "en" else "ℹ️ Etki Yok"
    return "⚠️ Needs Manual Check" if lang == "en" else "⚠️ Kaynağı Elle Kontrol Edin"


def _direction_badge(direction: ImpactDirection, lang: str) -> str:
    if direction == ImpactDirection.OPPORTUNITY:
        return "🟢 OPPORTUNITY (Beneficial)" if lang == "en" else "🟢 YARARIMIZA (Fırsat / Avantaj)"
    if direction == ImpactDirection.RISK:
        return "🔴 RISK / BURDEN (Harmful)" if lang == "en" else "🔴 ZARARIMIZA (Risk / Yükümlülük)"
    return "⚪ NEUTRAL (Informational)" if lang == "en" else "⚪ NÖTR (Bilgilendirme)"


def _render_wrapped_quote(quote_text: str) -> None:
    """Render a verbatim legal quote as a clean, word-wrapped paragraph without horizontal scroll."""
    escaped = html.escape(quote_text.strip())
    st.markdown(
        f"""<div style="
            background: rgba(128, 128, 128, 0.08);
            border-left: 3px solid #2563eb;
            border-radius: 6px;
            padding: 12px 14px;
            margin: 4px 0 8px 0;
            font-size: 0.94rem;
            line-height: 1.65;
            height: auto;
            overflow: visible;
            white-space: pre-wrap;
            overflow-wrap: anywhere;
            word-break: break-word;
        ">{escaped}</div>""",
        unsafe_allow_html=True,
    )


def _parse_csv_tags(raw: str) -> list[str]:
    return [part.strip() for part in raw.split(",") if part.strip()]


def _get_active_profile() -> CompanyProfile:
    if "company_profile" not in st.session_state:
        st.session_state["company_profile"] = COMPANY_PROFILE_PRESETS["fintech_startup"].model_copy(
            deep=True
        )
    return st.session_state["company_profile"]


def _profile_cache_key(
    provider_name: str,
    issue: GazetteIssue,
    profile: CompanyProfile,
    lang: str,
) -> str:
    payload = f"{provider_name}|{issue.issue_date}|{issue.issue_number}|{len(issue.entries)}|{profile.model_dump_json()}|{lang}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def _render_company_profile_tab(lang: str) -> CompanyProfile:
    """Dedicated Company Profile tab supporting manual entry from scratch, templates, and JSON import."""
    st.subheader(
        "🏢 Your Organization Profile"
        if lang == "en"
        else "🏢 Kurum Bilgileri ve Filtreleme Profili"
    )
    st.caption(
        "Tell RegRadar about your company so it automatically skips irrelevant laws and classifies "
        "every relevant update as an Opportunity (benefit) or Risk (burden) for your team."
        if lang == "en"
        else "Şirketinizin bilgilerini girin; RegRadar ilgisiz mevzuatı otomatik elesin ve sizinle "
        "ilgili her değişikliği Yararımıza (Fırsat) veya Zararımıza (Risk) olarak ayırsın."
    )

    # Clear 3-option starting mode: Manual Entry vs Template vs Import JSON
    setup_mode = st.radio(
        "How would you like to configure your company profile?"
        if lang == "en"
        else "Kurum profilinizi nasıl oluşturmak istersiniz?",
        options=["manual", "template", "import"],
        format_func=lambda m: {
            "manual": (
                "✍️ Enter My Own Company Details (Manual)"
                if lang == "en"
                else "✍️ Kendi Kurum Bilgilerimi Elle Gireceğim"
            ),
            "template": (
                "⚡ Start from an Example Template"
                if lang == "en"
                else "⚡ Hazır Örnek Şablondan Başla"
            ),
            "import": (
                "📂 Load a Previously Saved Profile (.json)"
                if lang == "en"
                else "📂 Daha Önce Kaydettiğim Profili Yükle (.json)"
            ),
        }[m],
        horizontal=True,
    )

    if setup_mode == "manual":
        m1, m2 = st.columns([3, 1])
        m1.info(
            "Fill in your company's details directly in the form below and click **Save & Apply Profile**. "
            "Use the **Start Blank Form** button if you want to clear the example values first."
            if lang == "en"
            else "Aşağıdaki forma kendi şirket bilgilerinizi doğrudan yazıp **Profili Kaydet ve Uygula** "
            "butonuna basın. Örnek verileri temizleyip sıfırdan başlamak için sağdaki **Boş Form Aç** butonunu kullanabilirsiniz."
        )
        if m2.button(
            "🧹 Start Blank Form" if lang == "en" else "🧹 Boş Form Aç (Sıfırla)",
            use_container_width=True,
        ):
            st.session_state["company_profile"] = create_blank_company_profile()
            st.session_state["profile_form_ver"] = st.session_state.get("profile_form_ver", 0) + 1
            st.rerun()

    elif setup_mode == "template":
        t1, t2 = st.columns([3, 1])
        preset_key = t1.selectbox(
            "Choose a ready company template" if lang == "en" else "Hazır kurum şablonu seçin",
            options=["fintech_startup", "ecommerce_marketplace", "ai_saas_b2b"],
            format_func=lambda k: {
                "fintech_startup": "💳 Fintech & Payment Company (Acme Pay Tech A.Ş.)",
                "ecommerce_marketplace": "🛒 E-Commerce Marketplace (Anatolia Market A.Ş.)",
                "ai_saas_b2b": "🤖 B2B AI & Cloud Software (NovaCloud AI Ltd.)",
            }[k],
        )
        t2.markdown("<br>", unsafe_allow_html=True)
        if t2.button(
            "⚡ Apply Template" if lang == "en" else "⚡ Şablonu Yükle",
            use_container_width=True,
        ):
            st.session_state["company_profile"] = COMPANY_PROFILE_PRESETS[preset_key].model_copy(
                deep=True
            )
            st.session_state["profile_form_ver"] = st.session_state.get("profile_form_ver", 0) + 1
            st.rerun()

    elif setup_mode == "import":
        uploaded_profile = st.file_uploader(
            "Upload your saved `company_profile.json` file"
            if lang == "en"
            else "Kayıtlı `company_profile.json` dosyanızı yükleyin",
            type=["json"],
        )
        if uploaded_profile is not None:
            try:
                loaded = CompanyProfile.model_validate_json(
                    uploaded_profile.read().decode("utf-8")
                )
                st.session_state["company_profile"] = loaded
                st.session_state["profile_form_ver"] = st.session_state.get("profile_form_ver", 0) + 1
                st.success(
                    f"Loaded profile: **{loaded.company_name}**"
                    if lang == "en"
                    else f"Profil yüklendi: **{loaded.company_name}**"
                )
            except Exception as exc:
                st.error(f"Could not read profile JSON: {exc}")

    current = _get_active_profile()
    form_ver = st.session_state.get("profile_form_ver", 0)

    with st.form(key=f"company_profile_form_{form_ver}"):
        st.markdown(
            "#### 1. Basic Company Information"
            if lang == "en"
            else "#### 1. Temel Kurum Bilgileri"
        )
        c1, c2, c3 = st.columns([2, 1, 1])
        company_name = c1.text_input(
            "Company / Organization Name *" if lang == "en" else "Şirket / Kurum Adı *",
            value=current.company_name,
            placeholder="e.g., Horizon Tech A.Ş." if lang == "en" else "Örn: Yıldız Teknoloji A.Ş.",
        )
        scale = c2.selectbox(
            "Company Size" if lang == "en" else "Çalışan Sayısı / Ölçek",
            options=list(CompanyScale),
            index=list(CompanyScale).index(current.scale),
            format_func=lambda s: {
                CompanyScale.STARTUP: "Startup / SME (<50)" if lang == "en" else "Startup / KOBİ (<50)",
                CompanyScale.SCALEUP: "Mid-Size (50–250)" if lang == "en" else "Orta Ölçek (50–250)",
                CompanyScale.ENTERPRISE: "Enterprise (250+)" if lang == "en" else "Büyük Kurum (250+)",
            }[s],
            help=(
                "Helps identify SME exemptions, grants, and enterprise compliance thresholds."
                if lang == "en"
                else "KOBİ muafiyetlerini, teşvik uygunluğunu ve ölçek bazlı yükümlülükleri belirler."
            ),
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
            "Primary Industry" if lang == "en" else "Ana Sektör",
            options=list(SectorId),
            index=list(SectorId).index(current.primary_sector),
            format_func=lambda s: (
                SECTOR_PROFILES[s].name_en if lang == "en" else SECTOR_PROFILES[s].name_tr
            ),
        )
        secondary_sectors = s2.multiselect(
            "Secondary / Related Industries (optional)"
            if lang == "en"
            else "İkincil / İlgili Sektörler (isteğe bağlı)",
            options=[s for s in SectorId if s != primary_sector],
            default=[s for s in current.secondary_sectors if s != primary_sector],
            format_func=lambda s: (
                SECTOR_PROFILES[s].name_en if lang == "en" else SECTOR_PROFILES[s].name_tr
            ),
        )

        st.markdown(
            "#### 2. Filtering Criteria (What Affects Us vs. What to Ignore)"
            if lang == "en"
            else "#### 2. Filtreleme Kriterleri (Bizi Neler İlgilendirir / Neler Elensin?)"
        )
        activities = st.multiselect(
            "Licenses & Operating Activities (check all that apply to your business)"
            if lang == "en"
            else "Sahip Olduğunuz Lisanslar & Operasyonlar (şirketinize uyanları seçin)",
            options=list(ACTIVITY_CATALOG.keys()),
            default=[a for a in current.activities if a in ACTIVITY_CATALOG],
            format_func=lambda k: str(
                ACTIVITY_CATALOG[k]["label_en" if lang == "en" else "label_tr"]
            ),
        )

        r1, r2 = st.columns([2, 1])
        all_reg_options = list(dict.fromkeys([*COMMON_REGULATORS, *current.regulators_watched]))
        regulators_selected = r1.multiselect(
            "Regulators & Ministries You Follow"
            if lang == "en"
            else "Takip Ettiğiniz Düzenleyici Kurum / Bakanlıklar",
            options=all_reg_options,
            default=current.regulators_watched,
        )
        custom_regulators_raw = r2.text_input(
            "Other Regulators (optional, comma-separated)"
            if lang == "en"
            else "Listede Olmayan Kurumlar (virgülle ayırın)",
            value="",
            placeholder="e.g., GİB, SGK, TÜBİTAK" if lang == "en" else "Örn: GİB, SGK, TÜBİTAK",
        )

        k1, k2 = st.columns(2)
        watch_kw_raw = k1.text_input(
            "Priority Topics & Products to Watch (comma-separated)"
            if lang == "en"
            else "Öncelikli Konular / Ürünler (virgülle ayırın)",
            value=", ".join(current.watch_keywords),
            placeholder=(
                "e.g., grant, tax exemption, 2FA, personal data"
                if lang == "en"
                else "Örn: hibe, vergi indirimi, 2FA, kişisel veri, kargo"
            ),
            help=(
                "Regulations mentioning these words get a higher relevance score."
                if lang == "en"
                else "Bu kelimelerin geçtiği düzenlemelerin ilgi puanı otomatik yükselir."
            ),
        )
        exclude_kw_raw = k2.text_input(
            "Topics to Ignore / Filter Out (comma-separated)"
            if lang == "en"
            else "Hariç Tutulacak / Gürültü Konuları (virgülle ayırın)",
            value=", ".join(current.exclude_keywords),
            placeholder=(
                "e.g., forestry, agriculture, municipal, appointments"
                if lang == "en"
                else "Örn: orman, tarım, belediye, atama, hayvancılık"
            ),
            help=(
                "Regulations matching these topics are automatically skipped."
                if lang == "en"
                else "Bu konulara ait düzenlemeler ekrana düşmeden otomatik elenir."
            ),
        )

        strategic_context = st.text_area(
            "Describe Your Business & What Helps vs. Hurts You (in plain language)"
            if lang == "en"
            else "Şirketinizi ve Sizin İçin Neyin Yararlı / Zararlı Olduğunu Kısaca Yazın",
            value=current.strategic_context,
            placeholder=(
                "e.g., We sell B2C software subscriptions in Turkey, host analytics in the EU, "
                "and actively look for R&D grants. Tighter refund or data-localization rules increase our costs."
                if lang == "en"
                else "Örn: Türkiye'de B2C abonelik yazılımı satıyoruz, sunucularımız AB'de, Ar-Ge "
                "teşviklerini takip ediyoruz. İade veya veri yerelleştirme kuralları maliyetimizi artırır."
            ),
            height=95,
        )

        submitted = st.form_submit_button(
            "💾 Save & Apply Company Profile" if lang == "en" else "💾 Kurum Profilini Kaydet ve Uygula",
            type="primary",
            use_container_width=True,
        )

    if submitted:
        merged_regs = list(
            dict.fromkeys([*regulators_selected, *_parse_csv_tags(custom_regulators_raw)])
        )
        updated = CompanyProfile(
            company_name=company_name.strip() or ("My Company" if lang == "en" else "Şirketim"),
            primary_sector=primary_sector,
            secondary_sectors=secondary_sectors,
            scale=scale,
            annual_revenue_band=revenue_band,
            activities=activities,
            regulators_watched=merged_regs,
            watch_keywords=_parse_csv_tags(watch_kw_raw),
            exclude_keywords=_parse_csv_tags(exclude_kw_raw),
            strategic_context=strategic_context.strip(),
        )
        st.session_state["company_profile"] = updated
        st.success(
            f"✅ Profile saved for **{updated.company_name}**! Open the **Impact Brief** tab to see "
            "your filtered Risk vs. Opportunity results."
            if lang == "en"
            else f"✅ **{updated.company_name}** profili kaydedildi! Şirketinize özel Yarar/Zarar "
            "sonuçlarını görmek için **Etki Özeti** sekmesine geçebilirsiniz."
        )
        current = updated

    st.download_button(
        label=(
            "⬇️ Save Profile to Computer (.json)"
            if lang == "en"
            else "⬇️ Profili Bilgisayara İndir (.json)"
        ),
        data=current.model_dump_json(indent=2),
        file_name="company_profile.json",
        mime="application/json",
    )
    return current


def _build_sidebar() -> tuple[str, LLMProvider | None, GazetteIssue | None]:
    with st.sidebar:
        st.title("📡 RegRadar")
        lang = st.radio(
            "Language / Dil",
            options=["en", "tr"],
            format_func=lambda x: "English" if x == "en" else "Türkçe",
            horizontal=True,
        )
        copy = UI_COPY[lang]
        st.divider()

        # --- SECTION 1: AI ENGINE ---
        st.subheader(copy["sidebar_engine"])
        mode = st.selectbox(
            "Choose how RegRadar analyzes regulations"
            if lang == "en"
            else "Analiz motorunu seçin",
            options=["demo", "gemini", "ollama", "openai", "anthropic", "grok"],
            format_func=lambda m: {
                "demo": (
                    "⚡ Instant Demo (No Setup Needed)"
                    if lang == "en"
                    else "⚡ Hızlı Demo (Kurulumsuz Dene)"
                ),
                "gemini": (
                    "☁️ Google Gemini (Cloud AI)" if lang == "en" else "☁️ Google Gemini (Bulut AI)"
                ),
                "ollama": (
                    "🔒 Private Local AI — Ollama (100% Offline)"
                    if lang == "en"
                    else "🔒 Yerel Gizli AI — Ollama (Veri Çıkmaz)"
                ),
                "openai": "☁️ OpenAI GPT (Cloud AI)" if lang == "en" else "☁️ OpenAI GPT (Bulut AI)",
                "anthropic": (
                    "☁️ Anthropic Claude (Cloud AI)"
                    if lang == "en"
                    else "☁️ Anthropic Claude (Bulut AI)"
                ),
                "grok": "☁️ xAI Grok (Cloud AI)" if lang == "en" else "☁️ xAI Grok (Bulut AI)",
            }[m],
        )

        provider: LLMProvider | None = None
        if mode == "ollama":
            ollama_url = st.text_input("Local Ollama URL", value="http://localhost:11434")
            probe = OllamaProvider(base_url=ollama_url)
            available = probe.list_local_models()
            if available:
                st.success(f"Ollama ready ({len(available)} local model(s))")
                model_name = st.selectbox("Local Model", options=available)
            else:
                st.info(
                    "Ollama is not running yet. Start it on your computer with `ollama serve`."
                    if lang == "en"
                    else "Ollama şu an çalışmıyor. Bilgisayarınızda `ollama serve` ile başlatın."
                )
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
            if env_key:
                st.success(
                    f"🔑 API key detected automatically (`{env_key_names[mode]}`)"
                    if lang == "en"
                    else "🔑 API anahtarı `.env` dosyasından otomatik yüklendi"
                )
            with st.expander(
                "API Key & Model Settings" if lang == "en" else "API Anahtarı & Model Ayarları",
                expanded=not bool(env_key),
            ):
                api_key_input = st.text_input(
                    f"{mode.title()} API Key",
                    type="password",
                    placeholder="Paste key here if not in .env",
                )
                model_name = st.text_input("Model", value=default_models[mode])
            effective_key = api_key_input or env_key
            if effective_key:
                provider = create_provider(mode, api_key=effective_key, model=model_name)
            else:
                st.warning(
                    "Enter an API key above, or switch to Instant Demo / Private Local AI."
                    if lang == "en"
                    else "Yukarıya API anahtarınızı girin veya Hızlı Demo / Yerel AI seçin."
                )

        st.divider()

        # --- SECTION 2: OFFICIAL GAZETTE SOURCE ---
        st.subheader(copy["sidebar_source"])
        source_mode = st.radio(
            "Where should regulations come from?"
            if lang == "en"
            else "Mevzuat verisi nereden alınsın?",
            options=["demo_data", "live_rg"],
            format_func=lambda s: (
                "⚡ Built-in Sample Issues (Instant)"
                if s == "demo_data" and lang == "en"
                else (
                    "⚡ Hazır Örnek Sayılar (Anında)"
                    if s == "demo_data"
                    else (
                        "🌐 Live Official Gazette (resmigazete.gov.tr)"
                        if lang == "en"
                        else "🌐 Canlı Resmî Gazete (resmigazete.gov.tr)"
                    )
                )
            ),
        )

        selected_issue: GazetteIssue | None = None
        if source_mode == "demo_data":
            demo_issues = load_demo_issues()
            if demo_issues:
                selected_issue = st.selectbox(
                    "Sample Publication" if lang == "en" else "Örnek Resmî Gazete Sayısı",
                    options=demo_issues,
                    format_func=lambda iss: (
                        f"{iss.issue_date.strftime('%d.%m.%Y')} — Sayı {iss.issue_number} "
                        f"({len(iss.entries)} kayıt)"
                        if lang == "tr"
                        else f"{iss.issue_date.isoformat()} — Issue #{iss.issue_number} "
                        f"({len(iss.entries)} acts)"
                    ),
                )
        else:
            range_preset = st.selectbox(
                "Date Range" if lang == "en" else "Tarih Seçimi",
                options=["today", "last_3", "last_7", "single", "custom"],
                format_func=lambda p: {
                    "today": "Today" if lang == "en" else "Bugün",
                    "last_3": "Last 3 Days (Recommended)" if lang == "en" else "Son 3 Gün (Önerilen)",
                    "last_7": "Last 7 Days" if lang == "en" else "Son 7 Gün",
                    "single": "Specific Date" if lang == "en" else "Tek Bir Tarih",
                    "custom": "Custom Date Range" if lang == "en" else "Tarih Aralığı Seç",
                }[p],
                index=1,
            )

            today = date.today()
            if range_preset == "today":
                start_d, end_d = today, today
            elif range_preset == "last_3":
                start_d, end_d = today - timedelta(days=2), today
            elif range_preset == "last_7":
                start_d, end_d = today - timedelta(days=6), today
            elif range_preset == "single":
                picked = st.date_input(
                    "Publication Date" if lang == "en" else "Yayın Tarihi", value=today
                )
                start_d, end_d = picked, picked
            else:
                d1, d2 = st.columns(2)
                start_d = d1.date_input(
                    "From" if lang == "en" else "Başlangıç",
                    value=today - timedelta(days=4),
                )
                end_d = d2.date_input("To" if lang == "en" else "Bitiş", value=today)
                if (end_d - start_d).days > 13:
                    st.caption(
                        "Note: Date ranges are capped at 14 days for fast scanning."
                        if lang == "en"
                        else "Not: Hızlı tarama için tarih aralığı en fazla 14 gün olarak uygulanır."
                    )

            depth_choice = st.select_slider(
                "Scan Depth (Regulations Read per Day)"
                if lang == "en"
                else "Tarama Derinliği (Günlük İncelenecek Mevzuat)",
                options=[5, 10, 20],
                value=10,
                format_func=lambda n: {
                    5: "Fast (5/day)" if lang == "en" else "Hızlı (5/gün)",
                    10: "Balanced (10/day)" if lang == "en" else "Dengeli (10/gün)",
                    20: "Comprehensive (20/day)" if lang == "en" else "Kapsamlı (20/gün)",
                }[n],
                help=(
                    "Controls how many full regulation texts are downloaded per day. "
                    "Choose Fast for a quick check or Comprehensive for full coverage."
                    if lang == "en"
                    else "Her Resmî Gazete sayısından en fazla kaç yönetmelik/tebliğin tam "
                    "metninin okunacağını belirler. Hızlı kontrol için 5, kapsamlı tarama için 20 seçin."
                ),
            )

            with st.expander(
                "Advanced Source Filters (Category & Keyword)"
                if lang == "en"
                else "Gelişmiş Kaynak Filtreleri (Tür & Kelime)",
                expanded=False,
            ):
                selected_cats = st.multiselect(
                    "Document Types to Include"
                    if lang == "en"
                    else "Dahil Edilecek Mevzuat Türleri",
                    options=LIVE_CATEGORIES,
                    default=DEFAULT_LIVE_CATEGORIES,
                    help=(
                        "Skip routine appointment decrees or announcements by selecting only legal acts."
                        if lang == "en"
                        else "Sadece yönetmelik, tebliğ, kanun gibi bağlayıcı türleri seçerek atama/ilan gürültüsünü azaltabilirsiniz."
                    ),
                )
                live_kw_filter = st.text_input(
                    "Title Keyword Filter (optional, comma-separated)"
                    if lang == "en"
                    else "Başlıkta Geçen Kelime Filtresi (isteğe bağlı)",
                    value="",
                    placeholder="e.g., ödeme, kvkk, enerji" if lang == "en" else "Örn: ödeme, kvkk, ticaret",
                )

            if st.button(
                "🌐 Fetch Official Gazette" if lang == "en" else "🌐 Resmî Gazete'yi Getir",
                type="primary",
                use_container_width=True,
            ):
                with st.spinner(
                    f"Scanning resmigazete.gov.tr ({start_d.isoformat()} → {end_d.isoformat()})..."
                    if lang == "en"
                    else f"resmigazete.gov.tr taranıyor ({start_d.strftime('%d.%m.%Y')} – {end_d.strftime('%d.%m.%Y')})..."
                ):
                    try:
                        with ResmiGazeteClient() as client:
                            fetched, pub_dates, skipped = client.fetch_date_range(
                                start_d,
                                end_d,
                                max_entries_per_day=depth_choice,
                                categories=selected_cats or None,
                                keyword_filter=live_kw_filter,
                            )
                        if fetched is None:
                            st.warning(
                                "No Official Gazette was published on the selected date(s) "
                                "(weekends or public holidays). Try selecting **Last 3 Days** or **Last 7 Days**."
                                if lang == "en"
                                else "Seçilen tarih(ler)de yayımlanmış Resmî Gazete bulunamadı "
                                "(hafta sonu veya resmî tatil olabilir). **Son 3 Gün** veya **Son 7 Gün** seçmeyi deneyin."
                            )
                        else:
                            st.session_state["live_issue"] = fetched
                            st.session_state["live_meta"] = {
                                "published": len(pub_dates),
                                "skipped": len(skipped),
                            }
                            st.success(
                                f"Loaded {len(fetched.entries)} regulation(s) from {len(pub_dates)} issue(s)."
                                if lang == "en"
                                else f"{len(pub_dates)} sayıdan toplam {len(fetched.entries)} mevzuat kaydı yüklendi."
                            )
                    except Exception as exc:
                        st.error(
                            f"Connection issue while reaching resmigazete.gov.tr: {exc}"
                            if lang == "en"
                            else f"resmigazete.gov.tr bağlantısında sorun oluştu: {exc}"
                        )

            selected_issue = st.session_state.get("live_issue")

        active_profile = _get_active_profile()
        st.divider()
        st.markdown(
            f"**🏢 Active Company:** `{active_profile.company_name or 'Unnamed'}`  \n"
            f"Criteria: `{len(active_profile.activities)}` | "
            f"Noise filters: `{len(active_profile.exclude_keywords)}`"
            if lang == "en"
            else f"**🏢 Aktif Kurum:** `{active_profile.company_name or 'İsimsiz'}`  \n"
            f"Faaliyet: `{len(active_profile.activities)}` | "
            f"Gürültü filtresi: `{len(active_profile.exclude_keywords)}`"
        )
        st.caption(copy["disclaimer"])

    return lang, provider, selected_issue


def _render_policy_gap_tab(
    lang: str,
    provider: LLMProvider | None,
    issue: GazetteIssue,
) -> None:
    """User-friendly Policy Gap Check with always-visible Upload, Paste, and Sample buttons."""
    st.subheader(
        "🛡️ Check Your Internal Policy Against New Regulations"
        if lang == "en"
        else "🛡️ Şirket İçi Politikalarınızda Çakışma Kontrolü"
    )
    st.caption(
        "Upload your KVKK Privacy Notice, Distance Sales Contract, or Security Policy — RegRadar "
        "will highlight exact paragraphs that may conflict with the active Official Gazette issue."
        if lang == "en"
        else "KVKK Aydınlatma Metni, Mesafeli Satış Sözleşmesi veya Güvenlik Politikanızı yükleyin; "
        "RegRadar güncel Resmî Gazete maddeleriyle çelişen paragrafları birebir işaretlesin."
    )

    # Always-visible 3-way input method (no hidden checkbox!)
    policy_source = st.radio(
        "Choose how to provide your company policy:"
        if lang == "en"
        else "Kontrol edilecek iç politikayı nasıl eklemek istersiniz?",
        options=["upload", "paste", "sample"],
        format_func=lambda opt: {
            "upload": (
                "📤 Upload Policy File (.pdf, .md, .txt)"
                if lang == "en"
                else "📤 Kendi Dosyamı Yükle (.pdf, .md, .txt)"
            ),
            "paste": (
                "✍️ Paste Policy Text Directly"
                if lang == "en"
                else "✍️ Politika Metnini Doğrudan Yapıştır"
            ),
            "sample": (
                "🧪 Try with Sample Policy (Demo)"
                if lang == "en"
                else "🧪 Örnek İç Politika ile Dene (Demo)"
            ),
        }[opt],
        horizontal=True,
    )

    policy_text = ""
    policy_filename = "company_policy.txt"

    if policy_source == "upload":
        uploaded = st.file_uploader(
            "Select your internal policy document (.pdf, .md, or .txt)"
            if lang == "en"
            else "İç politika dosyanızı seçin (.pdf, .md veya .txt)",
            type=["pdf", "md", "txt"],
            help=(
                "Your file is only analyzed in this session. Select 'Private Local AI (Ollama)' "
                "in the sidebar if your document must never leave your computer."
                if lang == "en"
                else "Dosyanız yalnızca bu oturumda incelenir. Belgenizin bilgisayardan hiç "
                "çıkmaması için sol menüden 'Yerel Gizli AI — Ollama' seçebilirsiniz."
            ),
        )
        if uploaded is not None:
            policy_filename = uploaded.name
            raw_bytes = uploaded.read()
            if uploaded.name.lower().endswith(".pdf"):
                policy_text = extract_text_from_pdf_bytes(raw_bytes)
            else:
                policy_text = raw_bytes.decode("utf-8", errors="replace")

    elif policy_source == "paste":
        policy_filename = st.text_input(
            "Document Title (optional)" if lang == "en" else "Belge Adı (isteğe bağlı)",
            value="kvkk_aydinlatma_metni.md",
        )
        policy_text = st.text_area(
            "Paste your internal policy paragraphs here"
            if lang == "en"
            else "İç politika metninizi buraya yapıştırın",
            height=200,
            placeholder=(
                "Paste paragraphs from your KVKK notice, security policy, or customer agreement..."
                if lang == "en"
                else "KVKK aydınlatma metni, bilgi güvenliği politikası veya müşteri sözleşmesi maddelerini yapıştırın..."
            ),
        )

    else:
        if DEMO_POLICY_PATH.exists():
            policy_filename = "sample_kvkk_policy.md"
            policy_text = DEMO_POLICY_PATH.read_text(encoding="utf-8")
            with st.expander(
                "👁️ Preview Sample Policy (`sample_kvkk_policy.md`)"
                if lang == "en"
                else "👁️ Örnek İç Politikayı Görüntüle (`sample_kvkk_policy.md`)",
                expanded=False,
            ):
                st.markdown(policy_text)

    if policy_text.strip():
        st.success(
            f"📄 Ready to scan: **{policy_filename}** ({len(policy_text):,} characters)"
            if lang == "en"
            else f"📄 Taramaya hazır belge: **{policy_filename}** ({len(policy_text):,} karakter)"
        )
    else:
        st.info(
            "Upload a file, paste policy text, or click **Try with Sample Policy** above to start."
            if lang == "en"
            else "Başlamak için dosya yükleyin, metin yapıştırın veya yukarıdan **Örnek İç Politika ile Dene** seçeneğini kullanın."
        )

    if st.button(
        "🛡️ Scan Policy for Conflicts" if lang == "en" else "🛡️ Çakışmaları Tara",
        type="primary",
        disabled=not bool(policy_text.strip()),
    ):
        with st.spinner(
            "Comparing your policy against Official Gazette clauses..."
            if lang == "en"
            else "Politikanız güncel Resmî Gazete hükümleriyle karşılaştırılıyor..."
        ):
            try:
                analyzer = PolicyGapAnalyzer(provider=provider)
                gap_report = analyzer.analyze(
                    policy_text,
                    issue,
                    policy_filename=policy_filename,
                    output_language=lang,
                )
                st.session_state["last_gap_report"] = gap_report
            except ProviderError as exc:
                st.error(str(exc))

    gap_report = st.session_state.get("last_gap_report")
    if gap_report is not None and gap_report.issue_number == issue.issue_number:
        st.info(gap_report.summary)
        if not gap_report.conflicts:
            st.success(
                "✅ No direct conflicts found between your policy and this Official Gazette issue."
                if lang == "en"
                else "✅ Yüklediğiniz politika ile bu Resmî Gazete sayısı arasında doğrudan bir çakışma tespit edilmedi."
            )
        for idx, conflict in enumerate(gap_report.conflicts, start=1):
            with st.container(border=True):
                st.markdown(
                    f"#### {idx}. 🚨 `{conflict.policy_section}` — "
                    f"{'Risk Level' if lang == 'en' else 'Risk Derecesi'}: `{conflict.risk_level.upper()}`"
                )
                st.markdown(
                    f"**{'Why it conflicts' if lang == 'en' else 'Neden Çelişiyor'}:** {conflict.explanation}"
                )
                st.markdown(
                    f"**{'Suggested Update' if lang == 'en' else 'Önerilen Güncelleme'}:** {conflict.recommended_update}"
                )
                c1, c2 = st.columns(2)
                with c1:
                    p_badge = _verification_badge(
                        conflict.policy_verification.status
                        if conflict.policy_verification
                        else None,
                        lang,
                    )
                    st.caption(
                        f"{'Your Policy Excerpt' if lang == 'en' else 'İç Politikanızdaki İlgili Bölüm'} ({p_badge})"
                    )
                    _render_wrapped_quote(conflict.policy_excerpt)
                with c2:
                    r_badge = _verification_badge(
                        conflict.regulation_verification.status
                        if conflict.regulation_verification
                        else None,
                        lang,
                    )
                    st.caption(f"Resmî Gazete `{conflict.source_ref}` ({r_badge})")
                    _render_wrapped_quote(conflict.regulation_quote)


def main() -> None:
    lang, provider, issue = _build_sidebar()
    copy = UI_COPY[lang]

    st.title("📡 RegRadar")
    st.caption(copy["subtitle"])

    with st.expander(copy["how_it_works_title"], expanded=False):
        st.markdown(copy["how_it_works_body"])

    tab_digest, tab_profile, tab_diff, tab_policy = st.tabs(
        [copy["tab_digest"], copy["tab_profile"], copy["tab_diff"], copy["tab_policy"]]
    )

    with tab_profile:
        company_profile = _render_company_profile_tab(lang)

    if issue is None:
        with tab_digest:
            st.info(
                "👈 Select a sample issue or fetch live Official Gazette dates from the left sidebar to begin."
                if lang == "en"
                else "👈 Başlamak için sol menüden hazır bir örnek sayı seçin veya **Resmî Gazete'yi Getir** butonuna tıklayın."
            )
        return

    # --- TAB 1: COMPANY-TAILORED IMPACT BRIEF (RISK VS OPPORTUNITY) ---
    with tab_digest:
        top1, top2, top3, top4 = st.columns(4)
        top1.metric(
            "Company Profile" if lang == "en" else "Aktif Kurum",
            company_profile.company_name or ("Unnamed" if lang == "en" else "İsimsiz"),
        )
        top2.metric(
            "Official Gazette" if lang == "en" else "Resmî Gazete",
            f"{issue.issue_date.strftime('%d.%m.%Y')} (#{issue.issue_number})",
        )
        top3.metric(
            "Regulations Loaded" if lang == "en" else "Yüklenen Mevzuat",
            len(issue.entries),
        )
        top4.metric(
            "AI Engine" if lang == "en" else "Analiz Motoru",
            provider.name if provider else ("Instant Demo" if lang == "en" else "Hızlı Demo"),
        )

        # Smart caching: Demo runs instantly; Live AI runs on click and caches so filtering is 0ms!
        cache_store: dict[str, ImpactReport] = st.session_state.setdefault("report_cache", {})
        provider_id = provider.name if provider else "demo"
        cache_key = _profile_cache_key(provider_id, issue, company_profile, lang)

        report: ImpactReport | None = cache_store.get(cache_key)
        if provider is None:
            if report is None:
                report = ImpactAgent(provider=None).analyze(
                    issue,
                    company_profile.primary_sector,
                    company_profile=company_profile,
                    output_language=lang,
                )
                cache_store[cache_key] = report
        else:
            run_cols = st.columns([2, 3])
            btn_label = (
                (
                    f"🔄 Re-run Analysis ({provider.name})"
                    if lang == "en"
                    else f"🔄 Analizi Yeniden Çalıştır ({provider.name})"
                )
                if report is not None
                else (
                    f"🚀 Analyze with {provider.name}"
                    if lang == "en"
                    else f"🚀 {provider.name} ile Analiz Et"
                )
            )
            if run_cols[0].button(btn_label, type="primary", use_container_width=True):
                with st.spinner(
                    f"Analyzing for {company_profile.company_name} with {provider.name} (~10–20s)..."
                    if lang == "en"
                    else f"{company_profile.company_name} için {provider.name} ile analiz ediliyor (~10–20 sn)..."
                ):
                    try:
                        report = ImpactAgent(provider=provider).analyze(
                            issue,
                            company_profile.primary_sector,
                            company_profile=company_profile,
                            output_language=lang,
                        )
                        cache_store[cache_key] = report
                    except ProviderError as exc:
                        st.error(str(exc))
            if report is None:
                run_cols[1].info(
                    "Click the button on the left to run live AI analysis. Results are cached so "
                    "you can filter Risks & Opportunities instantly without extra API calls."
                    if lang == "en"
                    else "Canlı AI analizini başlatmak için soldaki butona tıklayın. Sonuçlar önbelleğe "
                    "alınır; böylece alt filtrelerle oynarken tekrar API harcanmaz."
                )

        if report is not None:
            st.info(report.summary)

            k1, k2, k3, k4, k5 = st.columns(5)
            k1.metric(
                "🔴 Zararımıza (Risk)" if lang == "tr" else "🔴 Risks / Burdens",
                report.risk_count,
                help=(
                    "New obligations, tighter deadlines, costs, or restrictions."
                    if lang == "en"
                    else "Yeni yükümlülük, süre daralması, maliyet veya kısıt getiren maddeler."
                ),
            )
            k2.metric(
                "🟢 Yararımıza (Fırsat)" if lang == "tr" else "🟢 Opportunities",
                report.opportunity_count,
                help=(
                    "Grants, tax relief, exemptions, or process simplifications."
                    if lang == "en"
                    else "Hibe, teşvik, vergi muafiyeti veya süreç kolaylığı sağlayan maddeler."
                ),
            )
            k3.metric("⚪ Nötr" if lang == "tr" else "⚪ Neutral", report.neutral_count)
            k4.metric(
                "🧹 Elenen Gürültü" if lang == "tr" else "🧹 Filtered Noise",
                report.filtered_out_count,
                help=(
                    "Irrelevant regulations automatically skipped based on your Company Profile."
                    if lang == "en"
                    else "Kurum profilinize uymadığı için otomatik elenen ilgisiz düzenleme sayısı."
                ),
            )
            k5.metric(
                "🛡️ Kaynak Doğrulama" if lang == "tr" else "🛡️ Source Accuracy",
                f"{report.verification_rate:.0%}",
                help=(
                    "Percentage of AI claims verified word-for-word against the official text."
                    if lang == "en"
                    else "Yapay zekâ çıktılarının Resmî Gazete metniyle birebir doğrulanan yüzdesi."
                ),
            )

            if report.abstained:
                st.warning(f"**{copy['abstention_title']}:** {report.abstention_reason}")
            else:
                st.divider()
                f1, f2, f3, f4 = st.columns([2.2, 1.4, 1.4, 2])
                direction_choice = f1.radio(
                    "Show Only" if lang == "en" else "Yarar / Zarar Filtresi",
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
                    "Min. Relevance Score" if lang == "en" else "Min. İlgi Puanı",
                    min_value=0,
                    max_value=100,
                    value=0,
                    step=5,
                )
                sev_filter = f3.multiselect(
                    "Priority" if lang == "en" else "Önem Derecesi",
                    options=["high", "medium", "low"],
                    default=["high", "medium", "low"],
                )
                available_auths = sorted(
                    {i.issuing_authority for i in report.action_items if i.issuing_authority}
                )
                auth_filter = f4.multiselect(
                    "Issuing Authority" if lang == "en" else "Düzenleyici Kurum",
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
                    f"Showing **{len(filtered_items)}** of **{len(report.action_items)}** item(s), "
                    "ordered from most relevant to your company."
                    if lang == "en"
                    else f"Toplam **{len(report.action_items)}** maddeden **{len(filtered_items)}** "
                    "tanesi gösteriliyor (şirketiniz için en ilgili olandan başlayarak)."
                )

                if not filtered_items:
                    st.info(
                        "No items match the current view filters. Try selecting 'All' or lowering Min. Relevance."
                        if lang == "en"
                        else "Seçili filtrelerle eşleşen madde yok. 'Tümü' seçeneğini deneyin veya ilgi puanını düşürün."
                    )

                for idx, item in enumerate(filtered_items, start=1):
                    dir_badge = _direction_badge(item.impact_direction, lang)
                    shield_badge = _verification_badge(
                        item.verification.status if item.verification else None, lang
                    )
                    with st.container(border=True):
                        h1, h2 = st.columns([4, 1.3])
                        h1.markdown(f"#### {idx}. {item.title}")
                        h2.markdown(
                            f"**{'Match' if lang == 'en' else 'İlgi'}: {item.relevance_score}/100**  \n"
                            f"{dir_badge}"
                        )

                        if item.company_rationale:
                            if item.impact_direction == ImpactDirection.OPPORTUNITY:
                                st.success(item.company_rationale)
                            elif item.impact_direction == ImpactDirection.RISK:
                                st.error(item.company_rationale)
                            else:
                                st.info(item.company_rationale)

                        st.markdown(item.description)

                        meta_cols = st.columns([2, 1.3, 2])
                        meta_cols[0].markdown(
                            f"**{'Official Reference' if lang == 'en' else 'Resmî Kaynak'}:** `{item.source_ref}`"
                        )
                        meta_cols[1].markdown(
                            f"**{'Deadline' if lang == 'en' else 'Son Tarih'}:** "
                            f"`{item.deadline or ('Not specified' if lang == 'en' else 'Belirtilmemiş')}`"
                        )
                        meta_cols[2].markdown(
                            f"**{'Verification' if lang == 'en' else 'Doğrulama'}:** {shield_badge}"
                        )

                        if item.matched_profile_factors:
                            human_tags = " · ".join(
                                format_profile_factor(tag, lang)
                                for tag in item.matched_profile_factors[:5]
                            )
                            st.caption(
                                f"Why this matched your profile: {human_tags}"
                                if lang == "en"
                                else f"Profilinizle eşleşme nedenleri: {human_tags}"
                            )

                        with st.expander(
                            "📜 Read Exact Official Gazette Quote"
                            if lang == "en"
                            else "📜 Birebir Resmî Gazete Alıntısını Gör"
                        ):
                            _render_wrapped_quote(item.quote)
                            if item.verification and item.verification.warning:
                                st.warning(item.verification.warning)

    # --- TAB 3: ARTICLE DIFF VIEWER ---
    with tab_diff:
        st.caption(
            "Color Legend: 🟥 Red strikethrough = Removed old rule   |   🟩 Green highlight = Added new rule"
            if lang == "en"
            else "Renk Rehberi: 🟥 Kırmızı üzeri çizili = Kaldırılan eski hüküm   |   🟩 Yeşil vurgulu = Eklenen yeni hüküm"
        )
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
            with st.expander(
                "Technical Diff Text (for Developers / Git)"
                if lang == "en"
                else "Teknik Diff Çıktısı (Geliştiriciler / Git için)"
            ):
                st.code(diff_result.unified_diff, language="diff")
        else:
            left, right = st.columns(2)
            old_input = left.text_area(
                "Previous Article Text" if lang == "en" else "Eski Madde Metni",
                value=(
                    "Ödeme hizmeti sağlayıcıları güvenlik olaylarını tespit anından itibaren "
                    "en geç 72 saat içinde yazılı olarak bildirmekle yükümlüdür."
                ),
                height=180,
            )
            new_input = right.text_area(
                "Amended (New) Article Text" if lang == "en" else "Değiştirilen (Yeni) Madde Metni",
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
                regulation_title="Custom Article Comparison"
                if lang == "en"
                else "Özel Madde Karşılaştırması",
                summary_language=lang,
            )
            st.success(diff_result.plain_summary)
            st.markdown(diff_result.html_diff, unsafe_allow_html=True)

    # --- TAB 4: POLICY GAP CHECK ---
    with tab_policy:
        _render_policy_gap_tab(lang, provider, issue)


if __name__ == "__main__":
    main()
