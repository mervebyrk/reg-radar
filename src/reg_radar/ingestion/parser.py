"""Structured article parser and text extractors for Turkish & English regulatory documents."""

from __future__ import annotations

import io
import re
from dataclasses import dataclass

from bs4 import BeautifulSoup
from pypdf import PdfReader

from reg_radar.models import ParsedArticle

# Matches Turkish & English statutory article headers at line boundaries:
# e.g. "MADDE 1 –", "MADDE 12/A -", "GEÇİCİ MADDE 1-", "EK MADDE 2 –", "Article 5 -"
ARTICLE_HEADER_RE = re.compile(
    r"(?m)^[ \t]*"
    r"(?P<label>(?:GEÇİCİ\s+MADDE|EK\s+MADDE|MADDE|ARTICLE)\s+\d+(?:/[A-Za-zÇĞİÖŞÜçğıöşü]+)?)"
    r"[ \t]*[-–—:.]?[ \t]*(?P<rest>.*)$",
    re.IGNORECASE,
)

# Captures common Turkish legislative amendment references inside an article body.
AMENDMENT_TARGET_RE = re.compile(
    r"([A-ZÇĞİÖŞÜ0-9][^\n.]{8,220}?(?:Yönetmeliğ(?:i|inin)|Tebliğ(?:i|inin)|Kanun(?:u|unun)|"
    r"Karar(?:ı|ının)|Usul ve Esaslar(?:ı|ının))[^\n.]{0,120}?"
    r"(?:maddesi(?:nin)?|fıkrası(?:nın)?|bendi(?:nin)?|eki(?:nin)?))",
    re.IGNORECASE,
)

TURKISH_LOWER_MAP = str.maketrans(
    {
        "İ": "i",
        "I": "ı",
        "Ş": "ş",
        "Ğ": "ğ",
        "Ü": "ü",
        "Ö": "ö",
        "Ç": "ç",
    }
)


def turkish_lower(text: str) -> str:
    """Lowercase text using Turkish locale rules ('İ' -> 'i', 'I' -> 'ı')."""
    return text.translate(TURKISH_LOWER_MAP).lower()


def clean_legal_text(text: str) -> str:
    """Normalize line breaks, non-breaking spaces, and noisy whitespace in legal text."""
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\xa0", " ")
    text = re.sub(r"[ \t]+", " ", text)
    lines = [line.strip() for line in text.split("\n")]
    # Collapse >2 consecutive blank lines while preserving paragraph separation.
    cleaned_lines: list[str] = []
    blank_count = 0
    for line in lines:
        if not line:
            blank_count += 1
            if blank_count <= 1:
                cleaned_lines.append("")
        else:
            blank_count = 0
            cleaned_lines.append(line)
    return "\n".join(cleaned_lines).strip()


def extract_text_from_html(html: str) -> str:
    """Extract clean readable legal text from a Resmî Gazete HTML page."""
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "noscript", "header", "footer", "nav"]):
        tag.decompose()
    raw = soup.get_text(separator="\n")
    return clean_legal_text(raw)


def extract_text_from_pdf_bytes(pdf_bytes: bytes) -> str:
    """Extract clean text from a PDF file using pypdf (or pymupdf4llm if available)."""
    try:
        import fitz  # type: ignore[import-not-found]
        import pymupdf4llm  # type: ignore[import-not-found]

        with fitz.open(stream=pdf_bytes, filetype="pdf") as doc:
            md_text = pymupdf4llm.to_markdown(doc)
            if md_text and md_text.strip():
                return clean_legal_text(md_text)
    except Exception:
        # Fallback to lightweight pypdf
        pass

    reader = PdfReader(io.BytesIO(pdf_bytes))
    pages: list[str] = []
    for page in reader.pages:
        extracted = page.extract_text() or ""
        if extracted.strip():
            pages.append(extracted)
    return clean_legal_text("\n\n".join(pages))


def extract_amendment_target(article_text: str) -> str | None:
    """Detect whether an article amends an existing regulation and return the referenced target."""
    match = AMENDMENT_TARGET_RE.search(article_text)
    if not match:
        return None
    return re.sub(r"\s+", " ", match.group(1)).strip(" ,;:")


def parse_articles(raw_text: str) -> list[ParsedArticle]:
    """Split a regulatory act into structured article objects.

    Handles standard Turkish Official Gazette formatting ('MADDE 1 –', 'GEÇİCİ MADDE 1 –',
    'EK MADDE 2 –') as well as English 'Article N' layouts. If no explicit article markers
    are present, returns a single 'GENEL METİN' article containing the full text.
    """
    cleaned = clean_legal_text(raw_text)
    if not cleaned:
        return []

    matches = list(ARTICLE_HEADER_RE.finditer(cleaned))
    if not matches:
        return [
            ParsedArticle(
                article_number="GENEL METİN",
                heading="",
                text=cleaned,
                amended_target=extract_amendment_target(cleaned),
            )
        ]

    articles: list[ParsedArticle] = []
    for idx, match in enumerate(matches):
        start = match.start()
        end = matches[idx + 1].start() if idx + 1 < len(matches) else len(cleaned)
        chunk = cleaned[start:end].strip()

        label = re.sub(r"\s+", " ", match.group("label")).upper()
        # Look backwards one line for a short uppercase/title heading preceding the MADDE line
        heading = ""
        if idx == 0 and start > 0:
            preamble_lines = [ln.strip() for ln in cleaned[:start].splitlines() if ln.strip()]
            if preamble_lines and len(preamble_lines[-1]) <= 90:
                heading = preamble_lines[-1]
        elif idx > 0:
            prev_chunk_lines = [ln.strip() for ln in articles[-1].text.splitlines() if ln.strip()]
            if len(prev_chunk_lines) >= 2 and len(prev_chunk_lines[-1]) <= 80 and not prev_chunk_lines[-1].endswith("."):
                # Possible heading belonging to the current article
                candidate = prev_chunk_lines[-1]
                if not candidate.startswith("(") and not candidate[0].isdigit():
                    heading = candidate

        articles.append(
            ParsedArticle(
                article_number=label,
                heading=heading,
                text=chunk,
                amended_target=extract_amendment_target(chunk),
            )
        )
    return articles


@dataclass(frozen=True)
class PolicySection:
    """Logical section or paragraph extracted from an internal company policy document."""

    section_id: str
    heading: str
    text: str


def split_policy_sections(text: str) -> list[PolicySection]:
    """Split a Markdown or plain-text internal policy into verifiable sections."""
    cleaned = clean_legal_text(text)
    if not cleaned:
        return []

    sections: list[PolicySection] = []
    heading_re = re.compile(r"(?m)^(#{1,4}\s+.+|\d+\.\s+[A-ZÇĞİÖŞÜ][^\n]{2,90})$")
    matches = list(heading_re.finditer(cleaned))

    if not matches:
        paragraphs = [p.strip() for p in cleaned.split("\n\n") if p.strip()]
        return [
            PolicySection(
                section_id=f"P{i}",
                heading=f"Paragraph {i}",
                text=paragraph,
            )
            for i, paragraph in enumerate(paragraphs, start=1)
        ]

    if matches[0].start() > 0:
        intro = cleaned[: matches[0].start()].strip()
        if intro:
            sections.append(PolicySection(section_id="P0", heading="Introduction", text=intro))

    for idx, match in enumerate(matches):
        heading = match.group(1).lstrip("#").strip()
        body_start = match.end()
        body_end = matches[idx + 1].start() if idx + 1 < len(matches) else len(cleaned)
        body = cleaned[body_start:body_end].strip()
        if body:
            sections.append(
                PolicySection(
                    section_id=f"S{idx + 1}",
                    heading=heading,
                    text=body,
                )
            )
    return sections
