"""Official Gazette ingestion and structured legal document parsing."""

from reg_radar.ingestion.parser import (
    clean_legal_text,
    extract_amendment_target,
    extract_text_from_html,
    extract_text_from_pdf_bytes,
    parse_articles,
    split_policy_sections,
)
from reg_radar.ingestion.resmi_gazete import (
    ResmiGazeteClient,
    build_daily_url,
    decode_gazette_bytes,
    load_demo_issue,
    load_demo_issues,
    parse_fihrist_html,
)

__all__ = [
    "ResmiGazeteClient",
    "build_daily_url",
    "clean_legal_text",
    "decode_gazette_bytes",
    "extract_amendment_target",
    "extract_text_from_html",
    "extract_text_from_pdf_bytes",
    "load_demo_issue",
    "load_demo_issues",
    "parse_articles",
    "parse_fihrist_html",
    "split_policy_sections",
]
