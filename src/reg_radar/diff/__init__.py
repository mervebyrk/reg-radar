"""GitHub-style regulatory article diff engine."""

from reg_radar.diff.article_diff import (
    compute_article_diff,
    render_diff_html,
    summarize_diff_changes,
)

__all__ = [
    "compute_article_diff",
    "render_diff_html",
    "summarize_diff_changes",
]
