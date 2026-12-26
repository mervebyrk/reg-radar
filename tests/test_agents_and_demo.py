"""Integration tests for ImpactAgent, CompanyProfile filtering, PolicyGapAnalyzer, Ollama & Gemini."""

from pathlib import Path

import httpx

from reg_radar.ingestion.resmi_gazete import load_demo_issue
from reg_radar.models import (
    COMPANY_PROFILE_PRESETS,
    CompanyProfile,
    ImpactDirection,
    SectorId,
    VerificationStatus,
)
from reg_radar.providers.cloud import GeminiProvider
from reg_radar.providers.ollama_local import OllamaProvider
from reg_radar.rag.impact_agent import (
    ImpactAgent,
    classify_impact_direction,
    filter_entries_for_profile,
    filter_report_items,
)
from reg_radar.rag.policy_gap import PolicyGapAnalyzer


def test_company_profile_filters_out_forestry_noise_and_separates_risk_vs_opportunity() -> None:
    issue = load_demo_issue("2026-03-18")
    profile = COMPANY_PROFILE_PRESETS["fintech_startup"]

    matches, filtered_out = filter_entries_for_profile(issue, profile)
    matched_ids = [m.entry.entry_id for m in matches]
    assert "20260318-4" not in matched_ids  # Forestry regulation excluded as noise
    assert "20260318-1" in matched_ids  # TCMB payment rules
    assert "20260318-3" in matched_ids  # Fintech/AI 75% compliance grant
    assert filtered_out >= 1

    report = ImpactAgent(provider=None).analyze(
        issue, company_profile=profile, output_language="en"
    )
    assert not report.abstained
    assert report.company_name == "Acme Pay Tech A.Ş."
    assert report.filtered_out_count >= 1
    assert report.risk_count >= 2
    assert report.opportunity_count >= 2
    assert report.verification_rate == 1.0

    risks_only = filter_report_items(report, direction=ImpactDirection.RISK)
    opps_only = filter_report_items(report, direction=ImpactDirection.OPPORTUNITY)
    assert len(risks_only) == report.risk_count
    assert len(opps_only) == report.opportunity_count
    assert all(i.impact_direction == ImpactDirection.RISK for i in risks_only)
    assert all(i.impact_direction == ImpactDirection.OPPORTUNITY for i in opps_only)


def test_classify_impact_direction_distinguishes_grant_vs_obligation() -> None:
    grant_text = "Altyapı harcamalarının yüzde 75'i geri ödemesiz hibe olarak desteklenir ve damga vergisinden muaf tutulur."
    burden_text = "Ödeme kuruluşları kritik olayları en geç 24 saat içinde bildirmekle yükümlüdür ve kayıt saklanması zorunludur."
    assert classify_impact_direction(grant_text) == ImpactDirection.OPPORTUNITY
    assert classify_impact_direction(burden_text) == ImpactDirection.RISK


def test_demo_impact_agent_abstains_for_unrelated_company_profile() -> None:
    issue = load_demo_issue("2026-03-18")
    healthcare_profile = CompanyProfile(
        company_name="MedClinic A.Ş.",
        primary_sector=SectorId.HEALTHCARE,
        exclude_keywords=["ödeme", "orman", "hibe"],
    )
    report = ImpactAgent(provider=None).analyze(
        issue, company_profile=healthcare_profile, output_language="en"
    )

    assert report.abstained is True
    assert report.action_items == []
    assert report.filtered_out_count == len(issue.entries)
    assert report.abstention_reason is not None


def test_demo_policy_gap_analyzer_detects_and_verifies_conflicts() -> None:
    issue = load_demo_issue("2026-03-18")
    policy_path = Path(__file__).resolve().parents[1] / "data" / "demo" / "sample_kvkk_policy.md"
    policy_text = policy_path.read_text(encoding="utf-8")

    analyzer = PolicyGapAnalyzer(provider=None)
    report = analyzer.analyze(
        policy_text,
        issue,
        policy_filename="sample_kvkk_policy.md",
        output_language="en",
    )

    assert report.overall_status == "conflicts_found"
    assert len(report.conflicts) >= 2
    for conflict in report.conflicts:
        assert conflict.policy_verification is not None
        assert conflict.policy_verification.status in {
            VerificationStatus.VERIFIED_EXACT,
            VerificationStatus.VERIFIED_FUZZY,
        }
        assert conflict.regulation_verification is not None
        assert conflict.regulation_verification.status in {
            VerificationStatus.VERIFIED_EXACT,
            VerificationStatus.VERIFIED_FUZZY,
        }


def test_ollama_provider_native_structured_output_with_mock_http() -> None:
    issue = load_demo_issue("2026-03-18")
    mock_response_json = {
        "message": {
            "content": (
                '{"summary": "TCMB tightened security incident notification to 24 hours.",'
                '"affected_sectors": ["Fintech & Payments"],'
                '"abstained": false,'
                '"abstention_reason": null,'
                '"action_items": [{"title": "Shorten incident SLA to 24h",'
                '"description": "Update SOC playbooks for TCMB electronic reporting.",'
                '"impact_direction": "risk",'
                '"relevance_score": 95,'
                '"company_rationale": "Increases SOC workload for Acme Pay Tech due to its TCMB payment license.",'
                '"matched_profile_factors": ["activity:payment_emoney_license", "regulator:TCMB"],'
                '"severity": "high",'
                '"deadline": "90 gün",'
                '"quote": "kritik güvenlik olaylarını tespit anından itibaren en geç 24 saat içinde Türkiye Cumhuriyet Merkez Bankasına ve ilgili kullanıcılara elektronik ortamda bildirmekle yükümlüdür.",'
                '"source_ref": "RG 18.03.2026 / Sayı: 33199 / MADDE 1",'
                '"entry_id": "20260318-1"}]}'
            )
        }
    }

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/chat"
        return httpx.Response(200, json=mock_response_json)

    provider = OllamaProvider(
        model="qwen3:8b",
        client=httpx.Client(transport=httpx.MockTransport(handler)),
    )
    report = ImpactAgent(provider=provider).analyze(
        issue, company_profile=COMPANY_PROFILE_PRESETS["fintech_startup"], output_language="en"
    )

    assert report.provider_name == "ollama/qwen3:8b"
    assert report.verification_rate == 1.0
    assert report.risk_count == 1
    assert report.action_items[0].impact_direction == ImpactDirection.RISK
    assert report.action_items[0].verification is not None
    assert report.action_items[0].verification.status == VerificationStatus.VERIFIED_EXACT


def test_gemini_provider_interactions_v1_uses_header_auth_and_store_false() -> None:
    issue = load_demo_issue("2026-03-18")
    mock_interaction = {
        "id": "int_test_123",
        "status": "completed",
        "steps": [
            {
                "type": "model_output",
                "content": [
                    {
                        "type": "text",
                        "text": (
                            '{"summary": "New 75% compliance grant available for Acme Pay Tech.",'
                            '"affected_sectors": ["Fintech & Payments"],'
                            '"abstained": false,'
                            '"abstention_reason": null,'
                            '"action_items": [{"title": "Apply for 75% cybersecurity compliance grant",'
                            '"description": "Submit infrastructure upgrade expenses up to 2.5M TL.",'
                            '"impact_direction": "opportunity",'
                            '"relevance_score": 92,'
                            '"company_rationale": "Directly offsets Acme Pay Tech costs for mandatory 2FA and log retention upgrades.",'
                            '"matched_profile_factors": ["activity:rd_grants_incentives", "keyword:hibe"],'
                            '"severity": "medium",'
                            '"deadline": "30/09/2026",'
                            '"quote": "altyapı harcamalarının yüzde 75\'i 2.500.000 TL üst limite kadar geri ödemesiz hibe olarak desteklenir.",'
                            '"source_ref": "RG 18.03.2026 / Sayı: 33199 / MADDE 1",'
                            '"entry_id": "20260318-3"}]}'
                        ),
                    }
                ],
            }
        ],
    }

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v1/interactions"
        assert "key=" not in str(request.url)
        assert request.headers.get("x-goog-api-key") == "test-secret-key"
        body = request.read().decode("utf-8")
        assert '"store":false' in body or '"store": false' in body
        return httpx.Response(200, json=mock_interaction)

    provider = GeminiProvider(
        api_key="test-secret-key",
        model="gemini-helium",
        client=httpx.Client(transport=httpx.MockTransport(handler)),
    )
    report = ImpactAgent(provider=provider).analyze(
        issue, company_profile=COMPANY_PROFILE_PRESETS["fintech_startup"], output_language="en"
    )

    assert report.provider_name == "gemini/gemini-helium"
    assert report.verification_rate == 1.0
    assert report.opportunity_count == 1
    assert report.action_items[0].impact_direction == ImpactDirection.OPPORTUNITY
    assert report.action_items[0].verification is not None
    assert report.action_items[0].verification.status == VerificationStatus.VERIFIED_EXACT
