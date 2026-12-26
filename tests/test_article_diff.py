"""Unit tests for the GitHub-style legal article diff engine."""

from reg_radar.diff.article_diff import compute_article_diff


def test_compute_article_diff_detects_inline_word_and_threshold_changes() -> None:
    old_text = "Ödeme kuruluşları kritik olayları en geç 72 saat içinde yazılı olarak bildirir."
    new_text = "Ödeme kuruluşları kritik olayları en geç 24 saat içinde elektronik ortamda bildirir."

    diff = compute_article_diff(
        old_text,
        new_text,
        article_label="MADDE 1",
        regulation_title="Payment Services Regulation",
        source_ref="RG 18.03.2026 / Sayı: 33199 / MADDE 1",
        summary_language="en",
    )

    assert diff.added_words > 0
    assert diff.removed_words > 0
    assert 0.0 < diff.similarity_ratio < 1.0
    assert "72 saat" in diff.plain_summary
    assert "24 saat" in diff.plain_summary
    assert "<del class='mr-wdel'>" in diff.html_diff
    assert "<ins class='mr-wins'>" in diff.html_diff
    assert "--- previous/MADDE 1" in diff.unified_diff
    assert "+++ amended/MADDE 1" in diff.unified_diff


def test_compute_article_diff_escapes_html_injection() -> None:
    diff = compute_article_diff(
        "Eski <script>alert(1)</script> metin.",
        "Yeni <b>metin</b>.",
        article_label="MADDE 2",
    )
    assert "<script>" not in diff.html_diff
    assert "<b>" not in diff.html_diff
    assert "&lt;" in diff.html_diff
    assert "&gt;" in diff.html_diff
