"""Unit tests for deterministic citation verification guardrails & benchmark eval."""

from datetime import date

from evals.citation_eval import run_citation_eval

from reg_radar.models import (
    ActionItem,
    GazetteEntry,
    GazetteIssue,
    ImpactReport,
    SectorId,
    VerificationStatus,
)
from reg_radar.rag.guardrails import (
    verify_impact_report,
    verify_quote_against_text,
    verify_source_ref_against_issue,
)


def test_exact_and_turkish_case_verification() -> None:
    source = "OTOMATİK KARAR ALMA SÜREÇLERİNDE EK TEKNİK GÜVENLİK ÖNLEMLERİ SUNULUR."
    quote = "Otomatik karar alma süreçlerinde ek teknik güvenlik önlemleri sunulur."
    result = verify_quote_against_text(quote, source)
    assert result.status == VerificationStatus.VERIFIED_EXACT
    assert result.match_score == 1.0


def test_hallucinated_quote_is_flagged_unverified() -> None:
    source = "Standart sözleşme imzalanmasından itibaren beş iş günü içinde Kuruma bildirilir."
    hallucinated = "Tüm şirketler yıllık cirolarının yüzde beşini teminat olarak yatırmak zorundadır."
    result = verify_quote_against_text(hallucinated, source)
    assert result.status == VerificationStatus.UNVERIFIED
    assert result.warning is not None


def test_fabricated_source_ref_downgrades_verification() -> None:
    issue = GazetteIssue(
        issue_date=date(2026, 3, 18),
        issue_number="33199",
        entries=[
            GazetteEntry(
                entry_id="20260318-1",
                title="Test Yönetmeliği",
                raw_text="MADDE 1 – Ödeme kuruluşları kritik olayları 24 saat içinde bildirir.",
            )
        ],
    )
    ok, warn = verify_source_ref_against_issue("RG 01.01.2020 / Sayı: 99999 / MADDE 1", issue)
    assert not ok
    assert warn is not None

    report = ImpactReport(
        issue_date=date(2026, 3, 18),
        issue_number="33199",
        sector=SectorId.FINTECH,
        summary="Test",
        action_items=[
            ActionItem(
                title="Incident reporting",
                description="Notify within 24h",
                quote="Ödeme kuruluşları kritik olayları 24 saat içinde bildirir.",
                source_ref="RG 01.01.2020 / Sayı: 99999 / MADDE 1",
            )
        ],
    )
    verified = verify_impact_report(report, issue)
    assert verified.verification_rate == 0.0
    assert verified.action_items[0].verification is not None
    assert verified.action_items[0].verification.status == VerificationStatus.UNVERIFIED


def test_full_citation_eval_benchmark_passes_100_percent() -> None:
    metrics = run_citation_eval()
    assert metrics["total_cases"] >= 15
    assert metrics["failed"] == 0
    assert metrics["accuracy"] == 1.0
    assert metrics["hallucination_catch_rate"] == 1.0


def test_source_ref_supports_merged_multi_day_issue_range() -> None:
    issue = GazetteIssue(
        issue_date=date(2026, 12, 27),
        issue_number="33470–33473",
        entries=[],
    )
    ok_in_range, _ = verify_source_ref_against_issue("RG 25.12.2026 / Sayı: 33471 / MADDE 1", issue)
    ok_out_range, _ = verify_source_ref_against_issue("RG 01.01.2020 / Sayı: 99999 / MADDE 1", issue)
    assert ok_in_range is True
    assert ok_out_range is False
