"""Unit tests for legal article and policy parsing."""

from reg_radar.ingestion.parser import (
    extract_amendment_target,
    extract_text_from_html,
    parse_articles,
    split_policy_sections,
    turkish_lower,
)


def test_turkish_lower_handles_dotted_and_dotless_i() -> None:
    assert turkish_lower("İSTANBUL VE IĞDIR") == "istanbul ve ığdır"


def test_parse_articles_splits_madde_and_gecici_madde() -> None:
    sample = """
    ÖDEME HİZMETLERİ YÖNETMELİĞİ

    MADDE 1 – 1/12/2021 tarihli Yönetmeliğin 19 uncu maddesi değiştirilmiştir.
    Kritik güvenlik olayları 24 saat içinde bildirilir.

    GEÇİCİ MADDE 1 – Kuruluşlar teknik uyumu 90 gün içinde tamamlar.

    MADDE 2 – Bu Yönetmelik yayımı tarihinde yürürlüğe girer.
    """
    articles = parse_articles(sample)
    assert len(articles) == 3
    assert articles[0].article_number == "MADDE 1"
    assert articles[1].article_number == "GEÇİCİ MADDE 1"
    assert articles[2].article_number == "MADDE 2"
    assert articles[0].amended_target is not None
    assert "19 uncu maddesi" in articles[0].amended_target


def test_extract_amendment_target_returns_none_when_no_reference() -> None:
    assert extract_amendment_target("Bu Yönetmelik yayımı tarihinde yürürlüğe girer.") is None


def test_extract_text_from_html_strips_scripts_and_styles() -> None:
    html = """
    <html>
      <head><style>body { color: red; }</style><script>alert(1)</script></head>
      <body><h1>MADDE 1</h1><p>Türkçe karakterler: ğüşiöç İŞĞÜÖÇ</p></body>
    </html>
    """
    text = extract_text_from_html(html)
    assert "alert(1)" not in text
    assert "color: red" not in text
    assert "Türkçe karakterler: ğüşiöç İŞĞÜÖÇ" in text


def test_split_policy_sections_markdown() -> None:
    md = """
    # Privacy Policy

    ## 1. Data Transfers
    Personal data is transferred under explicit consent within 30 days.

    ## 2. Security Incidents
    Incidents are reported within 72 hours.
    """
    sections = split_policy_sections(md)
    assert len(sections) >= 2
    assert any("Data Transfers" in s.heading for s in sections)
    assert any("Security Incidents" in s.heading for s in sections)
