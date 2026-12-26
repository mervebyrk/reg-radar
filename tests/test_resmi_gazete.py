"""Unit tests for Resmî Gazete URL building, windows-1254 decoding, and fihrist parsing."""

from datetime import date

import httpx

from reg_radar.ingestion.resmi_gazete import (
    ResmiGazeteClient,
    build_daily_url,
    decode_gazette_bytes,
    load_demo_issues,
    parse_fihrist_html,
)


def test_build_daily_url_regular_and_mukerrer() -> None:
    d = date(2026, 3, 18)
    assert build_daily_url(d) == "https://www.resmigazete.gov.tr/eskiler/2026/03/20260318.htm"
    assert build_daily_url(d, duplicate_index=1) == (
        "https://www.resmigazete.gov.tr/eskiler/2026/03/20260318M1.htm"
    )


def test_decode_gazette_bytes_windows_1254_turkish() -> None:
    html_str = (
        '<html><head><meta charset="windows-1254"></head>'
        "<body>Resmî Gazete Yönetmeliği — Şirketler ve Öğrenciler</body></html>"
    )
    raw_bytes = html_str.encode("windows-1254")
    decoded = decode_gazette_bytes(raw_bytes)
    assert "Yönetmeliği" in decoded
    assert "Şirketler ve Öğrenciler" in decoded


def test_parse_fihrist_html_extracts_entries_and_issue_number() -> None:
    fihrist_html = """
    <html>
      <body>
        <div>18 Mart 2026 ÇARŞAMBA — Sayı : 33199</div>
        <div class="html-title">YÜRÜTME VE İDARE BÖLÜMÜ</div>
        <div class="html-subtitle">YÖNETMELİKLER</div>
        <a class="fihrist-item" href="20260318-1.htm">
          Ödeme Hizmetleri ve Elektronik Para Yönetmeliğinde Değişiklik Yapılmasına Dair Yönetmelik
        </a>
        <a class="fihrist-item" href="20260318-2.pdf">
          Enerji Piyasası Düzenleme Kurumu Tebliği
        </a>
      </body>
    </html>
    """
    issue = parse_fihrist_html(fihrist_html, date(2026, 3, 18))
    assert issue.issue_number == "33199"
    assert len(issue.entries) == 2
    assert issue.entries[0].content_type == "html"
    assert issue.entries[0].url.endswith("/20260318-1.htm")
    assert issue.entries[1].content_type == "pdf"
    assert issue.entries[1].issuing_authority == "EPDK"


def test_resmi_gazete_client_with_mock_transport() -> None:
    fihrist = (
        '<html><head><meta charset="windows-1254"></head><body>'
        "Sayı : 33199 "
        '<a href="20260318-1.htm">Merkez Bankası Ödeme Hizmetleri Yönetmeliği</a>'
        "</body></html>"
    ).encode("windows-1254")
    article_page = (
        '<html><head><meta charset="windows-1254"></head><body>'
        "<p>MADDE 1 – Ödeme kuruluşları kritik olayları 24 saat içinde bildirir.</p>"
        "</body></html>"
    ).encode("windows-1254")

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("20260318.htm"):
            return httpx.Response(200, content=fihrist)
        if request.url.path.endswith("20260318-1.htm"):
            return httpx.Response(200, content=article_page)
        return httpx.Response(404)

    mock_http = httpx.Client(transport=httpx.MockTransport(handler))
    with ResmiGazeteClient(client=mock_http) as rg:
        issue = rg.fetch_daily_issue(date(2026, 3, 18))

    assert issue.issue_number == "33199"
    assert len(issue.entries) == 1
    assert len(issue.entries[0].articles) == 1
    assert "24 saat" in issue.entries[0].articles[0].text


def test_load_demo_issues_returns_bundled_dataset() -> None:
    issues = load_demo_issues()
    assert len(issues) >= 2
    assert all(len(issue.entries) >= 2 for issue in issues)


def test_parse_fihrist_html_handles_sayili_format_and_leading_dashes() -> None:
    live_style_html = """
    <html>
      <body>
        <div>26 Aralık 2026 Tarihli ve 33472 Sayılı Resmî Gazete</div>
        <a href="20261226-1.htm">––\xa0 6831 Sayılı Orman Kanunu Yönetmeliği</a>
      </body>
    </html>
    """
    issue = parse_fihrist_html(live_style_html, date(2026, 12, 26))
    assert issue.issue_number == "33472"
    assert len(issue.entries) == 1
    assert issue.entries[0].title == "6831 Sayılı Orman Kanunu Yönetmeliği"


def test_fetch_date_range_skips_404_holidays_and_applies_category_filter() -> None:
    day1_fihrist = (
        '<html><head><meta charset="windows-1254"></head><body>'
        "25 Aralık 2026 Tarihli ve 33471 Sayılı Resmî Gazete "
        '<a href="20261225-1.htm">Ödeme Hizmetleri Yönetmeliği</a>'
        '<a href="20261225-2.htm">Atama Kararı</a>'
        "</body></html>"
    ).encode("windows-1254")
    day1_article = (
        '<html><head><meta charset="windows-1254"></head><body>'
        "<p>MADDE 1 – Ödeme kuruluşları 24 saat içinde bildirim yapar.</p>"
        "</body></html>"
    ).encode("windows-1254")
    day3_fihrist = (
        '<html><head><meta charset="windows-1254"></head><body>'
        "27 Aralık 2026 Tarihli ve 33473 Sayılı Resmî Gazete "
        '<a href="20261227-1.htm">KVKK Veri Koruma Tebliği</a>'
        "</body></html>"
    ).encode("windows-1254")
    day3_article = (
        '<html><head><meta charset="windows-1254"></head><body>'
        "<p>MADDE 1 – Standart sözleşmeler çevrimiçi modül ile bildirilir.</p>"
        "</body></html>"
    ).encode("windows-1254")

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path.endswith("20261225.htm"):
            return httpx.Response(200, content=day1_fihrist)
        if path.endswith("20261225-1.htm"):
            return httpx.Response(200, content=day1_article)
        if path.endswith("20261226.htm"):
            return httpx.Response(404)  # Simulated holiday/no-issue day
        if path.endswith("20261227.htm"):
            return httpx.Response(200, content=day3_fihrist)
        if path.endswith("20261227-1.htm"):
            return httpx.Response(200, content=day3_article)
        return httpx.Response(404)

    mock_http = httpx.Client(transport=httpx.MockTransport(handler))
    with ResmiGazeteClient(client=mock_http) as rg:
        combined, published, skipped = rg.fetch_date_range(
            date(2026, 12, 25),
            date(2026, 12, 27),
            categories=["YÖNETMELİK", "TEBLİĞ"],
        )

    assert combined is not None
    assert len(published) == 2
    assert len(skipped) == 1
    assert combined.issue_number == "33471–33473"
    assert len(combined.entries) == 2
    assert all("Atama" not in e.title for e in combined.entries)
