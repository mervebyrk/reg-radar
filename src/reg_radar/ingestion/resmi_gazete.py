"""Daily Turkish Official Gazette (Resmî Gazete) scraper & offline demo loader."""

from __future__ import annotations

import json
import re
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import urljoin

import httpx
from bs4 import BeautifulSoup

from reg_radar.ingestion.parser import (
    extract_text_from_html,
    extract_text_from_pdf_bytes,
    parse_articles,
    turkish_lower,
)
from reg_radar.models import GazetteEntry, GazetteIssue

BASE_URL = "https://www.resmigazete.gov.tr"
DEFAULT_HEADERS = {
    "User-Agent": (
        "RegRadar/0.1 (+https://github.com/mervebyrk/reg-radar; open-source regulatory monitoring)"
    ),
    "Accept-Language": "tr-TR,tr;q=0.9,en-US;q=0.8,en;q=0.7",
}

ISSUE_NUMBER_RE = re.compile(
    r"(?:Say[ıi]\s*[:\-]?\s*(\d{4,6})|(\d{4,6})\s+Say[ıi]l[ıi])",
    re.IGNORECASE,
)
LEADING_BULLET_RE = re.compile(r"^[\s\-–—•\xa0]+")
CATEGORY_PATTERNS = [
    ("kanun", "KANUN"),
    ("cumhurbaşkanı kararı", "CUMHURBAŞKANI KARARI"),
    ("cumhurbaşkanlığı kararnamesi", "CUMHURBAŞKANLIĞI KARARNAMESİ"),
    ("yönetmeli", "YÖNETMELİK"),
    ("tebliğ", "TEBLİĞ"),
    ("kurul kararı", "KURUL KARARI"),
    ("genelge", "GENELGE"),
    ("anayasa mahkemesi", "YARGI KARARI"),
]


def build_daily_url(issue_date: date, duplicate_index: int | None = None) -> str:
    """Return the canonical Resmî Gazete daily archive URL for a given date.

    Examples:
        - 2026-04-15 -> https://www.resmigazete.gov.tr/eskiler/2026/04/20260415.htm
        - 2026-04-15 (M1) -> https://www.resmigazete.gov.tr/eskiler/2026/04/20260415M1.htm
    """
    yyyy = issue_date.strftime("%Y")
    mm = issue_date.strftime("%m")
    ymd = issue_date.strftime("%Y%m%d")
    suffix = f"M{duplicate_index}" if duplicate_index else ""
    return f"{BASE_URL}/eskiler/{yyyy}/{mm}/{ymd}{suffix}.htm"


def decode_gazette_bytes(content: bytes, declared_encoding: str | None = None) -> str:
    """Decode Resmî Gazete HTML bytes safely without mojibake on Turkish characters.

    Older and many current Resmî Gazete archive HTML pages use ``windows-1254`` /
    ``iso-8859-9`` instead of UTF-8. This helper checks HTML meta charset hints first,
    tries UTF-8 strictly, and falls back to ``windows-1254``.
    """
    head = content[:2048].decode("ascii", errors="ignore").lower()
    if "windows-1254" in head or "iso-8859-9" in head:
        return content.decode("windows-1254", errors="replace")
    if "utf-8" in head or "utf8" in head:
        try:
            return content.decode("utf-8")
        except UnicodeDecodeError:
            pass

    if declared_encoding and declared_encoding.lower() in {"windows-1254", "cp1254", "iso-8859-9"}:
        return content.decode("windows-1254", errors="replace")

    try:
        return content.decode("utf-8")
    except UnicodeDecodeError:
        return content.decode("windows-1254", errors="replace")


def _infer_category(title: str, current_heading: str) -> str:
    combined = turkish_lower(f"{current_heading} {title}")
    for needle, category in CATEGORY_PATTERNS:
        if needle in combined:
            return category
    if "karar" in combined:
        return "KARAR"
    return "DİĞER"


def _infer_authority(title: str) -> str:
    lower = turkish_lower(title)
    authority_hints = [
        ("merkez bankası", "Türkiye Cumhuriyet Merkez Bankası (TCMB)"),
        ("bankacılık düzenleme", "BDDK"),
        ("sermaye piyasası", "SPK"),
        ("kişisel verileri koruma", "KVKK"),
        ("ticaret bakanlığı", "Ticaret Bakanlığı"),
        ("hazine ve maliye", "Hazine ve Maliye Bakanlığı"),
        ("enerji piyasası", "EPDK"),
        ("bilgi teknolojileri ve iletişim", "BTK"),
        ("sağlık bakanlığı", "Sağlık Bakanlığı"),
        ("çevre, şehircilik", "Çevre, Şehircilik ve İklim Değişikliği Bakanlığı"),
    ]
    for needle, name in authority_hints:
        if needle in lower:
            return name
    return "T.C. Resmî Gazete"


def parse_fihrist_html(
    html: str,
    issue_date: date,
    source_url: str = "",
    duplicate_index: int | None = None,
) -> GazetteIssue:
    """Parse a daily Resmî Gazete table-of-contents (fihrist) HTML page into a GazetteIssue."""
    soup = BeautifulSoup(html, "html.parser")
    full_text = soup.get_text(" ", strip=True)
    issue_match = ISSUE_NUMBER_RE.search(full_text)
    issue_number = (
        (issue_match.group(1) or issue_match.group(2))
        if issue_match
        else issue_date.strftime("%Y%m%d")
    )

    ymd = issue_date.strftime("%Y%m%d")
    base_for_join = source_url or build_daily_url(issue_date, duplicate_index)

    current_section = "YÜRÜTME VE İDARE BÖLÜMÜ"
    current_subheading = ""
    entries: list[GazetteEntry] = []
    seen_urls: set[str] = set()

    # Walk headings and fihrist links in document order
    for element in soup.find_all(["div", "h1", "h2", "h3", "h4", "p", "a"]):
        classes = " ".join(element.get("class", [])).lower()
        if element.name != "a":
            text = element.get_text(" ", strip=True)
            if not text or len(text) > 120:
                continue
            if "html-title" in classes or "bölümü" in turkish_lower(text):
                current_section = text
            elif "html-subtitle" in classes or text.isupper() and len(text) >= 5:
                current_subheading = text
            continue

        href = (element.get("href") or "").strip()
        raw_title = re.sub(r"\s+", " ", element.get_text(" ", strip=True))
        title = LEADING_BULLET_RE.sub("", raw_title).strip()
        if not href or not title:
            continue

        # Filter to actual daily regulation items (.htm / .pdf belonging to this issue),
        # skipping announcement/auction pages under /ilanlar/
        lower_href = href.lower()
        is_announcement = "ilanlar/" in lower_href or "ilansayfasi" in lower_href
        is_item_link = not is_announcement and (
            (
                ymd in href
                and (
                    lower_href.endswith(".htm")
                    or lower_href.endswith(".html")
                    or lower_href.endswith(".pdf")
                )
                and not lower_href.endswith(f"{ymd}.htm")
            )
            or "fihrist-item" in classes
        )
        if not is_item_link:
            continue

        full_url = urljoin(base_for_join, href)
        if full_url in seen_urls:
            continue
        seen_urls.add(full_url)

        entry_id = Path(full_url.split("?")[0]).stem or f"{ymd}-{len(entries) + 1}"
        content_type = "pdf" if lower_href.endswith(".pdf") else "html"
        entries.append(
            GazetteEntry(
                entry_id=entry_id,
                title=title,
                section=current_section,
                category=_infer_category(title, current_subheading),
                issuing_authority=_infer_authority(title),
                url=full_url,
                content_type=content_type,
            )
        )

    return GazetteIssue(
        issue_date=issue_date,
        issue_number=issue_number,
        is_duplicate=duplicate_index is not None,
        duplicate_index=duplicate_index,
        source_url=base_for_join,
        entries=entries,
    )


class ResmiGazeteClient:
    """HTTP client for fetching and parsing live Turkish Official Gazette issues."""

    def __init__(
        self,
        timeout: float = 20.0,
        client: httpx.Client | None = None,
    ) -> None:
        self._owns_client = client is None
        self._client = client or httpx.Client(
            timeout=timeout,
            headers=DEFAULT_HEADERS,
            follow_redirects=True,
        )

    def close(self) -> None:
        if self._owns_client:
            self._client.close()

    def __enter__(self) -> ResmiGazeteClient:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def fetch_daily_issue(
        self,
        issue_date: date,
        *,
        duplicate_index: int | None = None,
        fetch_contents: bool = True,
        max_entries: int | None = 15,
        categories: list[str] | None = None,
        keyword_filter: str = "",
    ) -> GazetteIssue:
        """Fetch a daily Official Gazette issue with optional category/keyword filtering."""
        url = build_daily_url(issue_date, duplicate_index)
        response = self._client.get(url)
        response.raise_for_status()
        html = decode_gazette_bytes(response.content, response.encoding)
        issue = parse_fihrist_html(
            html=html,
            issue_date=issue_date,
            source_url=url,
            duplicate_index=duplicate_index,
        )

        # Optional pre-download filters (by category and/or comma-separated title keywords)
        filtered_entries = list(issue.entries)
        if categories:
            allowed_cats = {turkish_lower(c) for c in categories}
            filtered_entries = [
                e for e in filtered_entries if turkish_lower(e.category) in allowed_cats
            ]
        if keyword_filter.strip():
            terms = [
                turkish_lower(k.strip()) for k in keyword_filter.split(",") if k.strip()
            ]
            if terms:
                filtered_entries = [
                    e
                    for e in filtered_entries
                    if any(
                        t in turkish_lower(f"{e.title} {e.issuing_authority} {e.category}")
                        for t in terms
                    )
                ]
        issue.entries = filtered_entries

        if not fetch_contents:
            return issue

        targets = issue.entries[:max_entries] if max_entries is not None else issue.entries
        for entry in targets:
            if not entry.url:
                continue
            try:
                entry_text = self.fetch_entry_text(entry.url, entry.content_type)
                entry.raw_text = entry_text
                entry.articles = parse_articles(entry_text)
            except httpx.HTTPError:
                # Skip transient single-entry failures without aborting the entire daily digest
                continue
        return issue

    def fetch_date_range(
        self,
        start_date: date,
        end_date: date,
        *,
        max_entries_per_day: int = 8,
        categories: list[str] | None = None,
        keyword_filter: str = "",
        max_days: int = 14,
    ) -> tuple[GazetteIssue | None, list[date], list[date]]:
        """Fetch Official Gazette issues across a date range, gracefully skipping holidays/404s.

        Returns:
            ``(combined_issue_or_none, published_dates, skipped_dates)``
        """
        if start_date > end_date:
            start_date, end_date = end_date, start_date

        # Cap range length for predictable performance
        span = (end_date - start_date).days + 1
        if span > max_days:
            start_date = end_date - timedelta(days=max_days - 1)

        published_dates: list[date] = []
        skipped_dates: list[date] = []
        collected_issues: list[GazetteIssue] = []

        cursor = end_date
        while cursor >= start_date:
            try:
                day_issue = self.fetch_daily_issue(
                    cursor,
                    fetch_contents=True,
                    max_entries=max_entries_per_day,
                    categories=categories,
                    keyword_filter=keyword_filter,
                )
                published_dates.append(cursor)
                collected_issues.append(day_issue)
            except httpx.HTTPStatusError as exc:
                if exc.response is not None and exc.response.status_code == 404:
                    skipped_dates.append(cursor)
                else:
                    raise
            cursor -= timedelta(days=1)

        if not collected_issues:
            return None, published_dates, skipped_dates

        if len(collected_issues) == 1:
            return collected_issues[0], published_dates, skipped_dates

        # Merge multiple daily issues newest-first into a single analyzable GazetteIssue
        merged_entries: list[GazetteEntry] = []
        issue_numbers: list[str] = []
        for iss in collected_issues:
            issue_numbers.append(iss.issue_number)
            for entry in iss.entries:
                # Prefix date so multi-day provenance stays visible
                if not entry.title.startswith("["):
                    entry.title = f"[{iss.issue_date.strftime('%d.%m.%Y')} #{iss.issue_number}] {entry.title}"
                merged_entries.append(entry)

        combined = GazetteIssue(
            issue_date=collected_issues[0].issue_date,
            issue_number=f"{issue_numbers[-1]}–{issue_numbers[0]}",
            source_url=collected_issues[0].source_url,
            entries=merged_entries,
        )
        return combined, published_dates, skipped_dates

    def fetch_entry_text(self, url: str, content_type: str = "html") -> str:
        """Download and extract clean text from a single Official Gazette HTML or PDF entry."""
        response = self._client.get(url)
        response.raise_for_status()
        resp_ct = response.headers.get("content-type", "").lower()
        if content_type == "pdf" or "application/pdf" in resp_ct or url.lower().endswith(".pdf"):
            return extract_text_from_pdf_bytes(response.content)
        html = decode_gazette_bytes(response.content, response.encoding)
        return extract_text_from_html(html)


def _default_demo_dir() -> Path:
    """Resolve the repository's ``data/demo`` directory reliably from package or CWD."""
    cwd_candidate = Path.cwd() / "data" / "demo"
    if cwd_candidate.exists():
        return cwd_candidate
    # src/reg_radar/ingestion/resmi_gazete.py -> repo root is 4 levels up
    repo_candidate = Path(__file__).resolve().parents[3] / "data" / "demo"
    return repo_candidate


def load_demo_issues(demo_dir: Path | None = None) -> list[GazetteIssue]:
    """Load all bundled offline demo Official Gazette issues sorted newest-first."""
    directory = demo_dir or _default_demo_dir()
    if not directory.exists():
        return []

    issues: list[GazetteIssue] = []
    for path in sorted(directory.glob("issue_*.json"), reverse=True):
        payload = json.loads(path.read_text(encoding="utf-8"))
        issue = GazetteIssue.model_validate(payload)
        for entry in issue.entries:
            if entry.raw_text and not entry.articles:
                entry.articles = parse_articles(entry.raw_text)
        issues.append(issue)
    return issues


def load_demo_issue(issue_date: str | date | None = None, demo_dir: Path | None = None) -> GazetteIssue:
    """Load a specific demo issue by date (ISO string or date), or the latest demo issue."""
    issues = load_demo_issues(demo_dir=demo_dir)
    if not issues:
        raise FileNotFoundError(
            f"No demo issues found in {demo_dir or _default_demo_dir()}. "
            "Ensure data/demo/issue_*.json files are present."
        )
    if issue_date is None:
        return issues[0]

    target = date.fromisoformat(issue_date) if isinstance(issue_date, str) else issue_date
    for issue in issues:
        if issue.issue_date == target:
            return issue
    raise FileNotFoundError(f"Demo issue for date {target.isoformat()} not found.")
