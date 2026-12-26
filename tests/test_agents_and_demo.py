"""Integration tests for ImpactAgent, PolicyGapAnalyzer, Ollama/Cloud providers, and Demo mode."""

from pathlib import Path

import httpx

from reg_radar.ingestion.resmi_gazete import load_demo_issue
from reg_radar.models import SectorId, VerificationStatus
from reg_radar.providers.cloud import GeminiProvider
from reg_radar.providers.ollama_local import OllamaProvider
from reg_radar.rag.impact_agent import ImpactAgent
from reg_radar.rag.policy_gap import PolicyGapAnalyzer


def test_demo_impact_agent_fintech_is_100_percent_verified() -> None:
    issue = load_demo_issue("2026-03-18")
    agent = ImpactAgent(provider=None)
    report = agent.analyze(issue, SectorId.FINTECH, output_language="en")

    assert not report.abstained
    assert len(report.action_items) >= 2
    assert report.verification_rate == 1.0
    for item in report.action_items:
        assert item.verification is not None
        assert item.verification.status == VerificationStatus.VERIFIED_EXACT


def test_demo_impact_agent_abstains_for_unrelated_sector() -> None:
    issue = load_demo_issue("2026-03-18")
    agent = ImpactAgent(provider=None)
    report = agent.analyze(issue, SectorId.HEALTHCARE, output_language="en")

    assert report.abstained is True
    assert report.action_items == []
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
    agent = ImpactAgent(provider=provider)
    report = agent.analyze(issue, SectorId.FINTECH, output_language="en")

    assert report.provider_name == "ollama/qwen3:8b"
    assert report.verification_rate == 1.0
    assert len(report.action_items) == 1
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
                            '{"summary": "KVKK updated cross-border SCC filing rules.",'
                            '"affected_sectors": ["AI Governance & Data Privacy (KVKK)"],'
                            '"abstained": false,'
                            '"abstention_reason": null,'
                            '"action_items": [{"title": "File SCCs within 5 business days",'
                            '"description": "Submit executed SCCs to KVKK within 5 business days.",'
                            '"severity": "high",'
                            '"deadline": "beş iş günü içinde",'
                            '"quote": "imzalanmasından itibaren beş iş günü içinde fiziki olarak veya kayıtlı elektronik posta (KEP) ya da Kurul tarafından belirlenen çevrimiçi modül üzerinden Kuruma bildirilir.",'
                            '"source_ref": "RG 18.03.2026 / Sayı: 33199 / MADDE 1",'
                            '"entry_id": "20260318-2"}]}'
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
    report = ImpactAgent(provider=provider).analyze(issue, SectorId.AI_PRIVACY, output_language="en")

    assert report.provider_name == "gemini/gemini-helium"
    assert report.verification_rate == 1.0
    assert len(report.action_items) == 1
    assert report.action_items[0].verification is not None
    assert report.action_items[0].verification.status == VerificationStatus.VERIFIED_EXACT
