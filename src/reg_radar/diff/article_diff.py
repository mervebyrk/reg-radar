"""GitHub-style line and inline word diff engine for legal articles."""

from __future__ import annotations

import difflib
import html
import re

from reg_radar.models import ArticleDiff, DiffLine, DiffToken

TOKEN_RE = re.compile(r"\s+|\w+|[^\w\s]", re.UNICODE)
NUMBER_UNIT_RE = re.compile(
    r"(?:%\s*\d+(?:[.,]\d+)?|\d+(?:[.,]\d+)?\s*(?:gün|iş günü|ay|yıl|saat|TL|milyon|milyar|%|percent|days|months|years))",
    re.IGNORECASE,
)


def _tokenize(text: str) -> list[str]:
    return TOKEN_RE.findall(text)


def _inline_word_diff(old_line: str, new_line: str) -> tuple[list[DiffToken], int, int]:
    """Compute fine-grained inline word-level diff tokens between two lines."""
    old_tokens = _tokenize(old_line)
    new_tokens = _tokenize(new_line)
    matcher = difflib.SequenceMatcher(a=old_tokens, b=new_tokens, autojunk=False)

    tokens: list[DiffToken] = []
    added = 0
    removed = 0
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            tokens.append(DiffToken(op="equal", text="".join(old_tokens[i1:i2])))
        elif tag == "delete":
            seg = "".join(old_tokens[i1:i2])
            tokens.append(DiffToken(op="delete", text=seg))
            removed += len([t for t in old_tokens[i1:i2] if t.strip()])
        elif tag == "insert":
            seg = "".join(new_tokens[j1:j2])
            tokens.append(DiffToken(op="insert", text=seg))
            added += len([t for t in new_tokens[j1:j2] if t.strip()])
        elif tag == "replace":
            old_seg = "".join(old_tokens[i1:i2])
            new_seg = "".join(new_tokens[j1:j2])
            tokens.append(DiffToken(op="delete", text=old_seg))
            tokens.append(DiffToken(op="insert", text=new_seg))
            removed += len([t for t in old_tokens[i1:i2] if t.strip()])
            added += len([t for t in new_tokens[j1:j2] if t.strip()])
    return tokens, added, removed


def summarize_diff_changes(old_text: str, new_text: str, language: str = "en") -> str:
    """Produce a concise deterministic plain-language summary of key legal edits."""
    old_nums = NUMBER_UNIT_RE.findall(old_text)
    new_nums = NUMBER_UNIT_RE.findall(new_text)
    removed_nums = [n for n in old_nums if n not in new_nums]
    added_nums = [n for n in new_nums if n not in old_nums]

    matcher = difflib.SequenceMatcher(a=old_text.split(), b=new_text.split(), autojunk=False)
    ratio_pct = round((1.0 - matcher.ratio()) * 100, 1)

    if language == "tr":
        parts = [f"Metnin yaklaşık %{ratio_pct} oranında değiştiği tespit edildi."]
        if removed_nums or added_nums:
            old_str = ", ".join(removed_nums[:4]) or "—"
            new_str = ", ".join(added_nums[:4]) or "—"
            parts.append(f"Sayısal/süre değişikliği: [{old_str}] → [{new_str}].")
        return " ".join(parts)

    parts = [f"Approximately {ratio_pct}% of the article text was modified."]
    if removed_nums or added_nums:
        old_str = ", ".join(removed_nums[:4]) or "—"
        new_str = ", ".join(added_nums[:4]) or "—"
        parts.append(f"Threshold/numeric change detected: [{old_str}] → [{new_str}].")
    return " ".join(parts)


def render_diff_html(diff: ArticleDiff) -> str:
    """Render a clean, self-contained GitHub-style red/green HTML diff table."""
    rows: list[str] = []
    for line in diff.lines:
        old_no = "" if line.old_line_no is None else str(line.old_line_no)
        new_no = "" if line.new_line_no is None else str(line.new_line_no)

        if line.op == "equal":
            escaped = html.escape(line.new_text)
            rows.append(
                f"<tr class='mr-eq'><td class='mr-num'>{old_no}</td>"
                f"<td class='mr-num'>{new_no}</td><td class='mr-sign'> </td>"
                f"<td class='mr-code'>{escaped}</td></tr>"
            )
        elif line.op == "delete":
            escaped = html.escape(line.old_text)
            rows.append(
                f"<tr class='mr-del'><td class='mr-num'>{old_no}</td>"
                f"<td class='mr-num'></td><td class='mr-sign'>−</td>"
                f"<td class='mr-code'>{escaped}</td></tr>"
            )
        elif line.op == "insert":
            escaped = html.escape(line.new_text)
            rows.append(
                f"<tr class='mr-ins'><td class='mr-num'></td>"
                f"<td class='mr-num'>{new_no}</td><td class='mr-sign'>+</td>"
                f"<td class='mr-code'>{escaped}</td></tr>"
            )
        elif line.op == "replace":
            old_parts: list[str] = []
            new_parts: list[str] = []
            for tok in line.inline_tokens:
                esc = html.escape(tok.text)
                if tok.op == "equal":
                    old_parts.append(esc)
                    new_parts.append(esc)
                elif tok.op == "delete":
                    old_parts.append(f"<del class='mr-wdel'>{esc}</del>")
                elif tok.op == "insert":
                    new_parts.append(f"<ins class='mr-wins'>{esc}</ins>")
            rows.append(
                f"<tr class='mr-del'><td class='mr-num'>{old_no}</td>"
                f"<td class='mr-num'></td><td class='mr-sign'>−</td>"
                f"<td class='mr-code'>{''.join(old_parts)}</td></tr>"
            )
            rows.append(
                f"<tr class='mr-ins'><td class='mr-num'></td>"
                f"<td class='mr-num'>{new_no}</td><td class='mr-sign'>+</td>"
                f"<td class='mr-code'>{''.join(new_parts)}</td></tr>"
            )

    header = html.escape(
        f"{diff.regulation_title} — {diff.article_label}".strip(" —")
    )
    ref_badge = f"<span class='mr-ref'>{html.escape(diff.source_ref)}</span>" if diff.source_ref else ""

    return f"""<div class="mr-diff-wrap">
<style>
.mr-diff-wrap {{ font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace; border: 1px solid #d0d7de; border-radius: 8px; overflow: hidden; background: #ffffff; color: #1f2328; font-size: 13px; }}
.mr-diff-head {{ display: flex; justify-content: space-between; align-items: center; gap: 12px; padding: 10px 14px; background: #f6f8fa; border-bottom: 1px solid #d0d7de; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; }}
.mr-diff-title {{ font-weight: 600; font-size: 13px; color: #1f2328; }}
.mr-diff-stats {{ font-size: 12px; white-space: nowrap; }}
.mr-add-stat {{ color: #1a7f37; font-weight: 600; margin-right: 8px; }}
.mr-del-stat {{ color: #cf222e; font-weight: 600; }}
.mr-ref {{ background: #ddf4ff; color: #0969da; padding: 2px 8px; border-radius: 999px; font-size: 11px; font-weight: 600; margin-left: 8px; }}
.mr-table {{ width: 100%; border-collapse: collapse; table-layout: fixed; }}
.mr-table td {{ padding: 4px 8px; vertical-align: top; line-height: 1.55; word-wrap: break-word; white-space: pre-wrap; }}
.mr-num {{ width: 34px; text-align: right; color: #656d76; user-select: none; border-right: 1px solid #eaeef2; font-size: 11px; }}
.mr-sign {{ width: 20px; text-align: center; user-select: none; font-weight: 700; }}
.mr-del {{ background: #ffebe9; }}
.mr-del .mr-sign {{ color: #cf222e; }}
.mr-ins {{ background: #e6ffec; }}
.mr-ins .mr-sign {{ color: #1a7f37; }}
.mr-wdel {{ background: #ff818266; text-decoration: line-through; border-radius: 2px; padding: 0 2px; }}
.mr-wins {{ background: #abf2bc; text-decoration: none; font-weight: 600; border-radius: 2px; padding: 0 2px; }}
</style>
<div class="mr-diff-head">
  <div class="mr-diff-title">{header}{ref_badge}</div>
  <div class="mr-diff-stats">
    <span class="mr-add-stat">+{diff.added_words} words</span>
    <span class="mr-del-stat">−{diff.removed_words} words</span>
  </div>
</div>
<table class="mr-table">
{''.join(rows)}
</table>
</div>"""


def compute_article_diff(
    old_text: str,
    new_text: str,
    *,
    article_label: str = "MADDE",
    regulation_title: str = "",
    source_ref: str = "",
    summary_language: str = "en",
) -> ArticleDiff:
    """Compute a GitHub-style line & inline word diff between old and new legal article text."""
    old_lines = old_text.strip().splitlines()
    new_lines = new_text.strip().splitlines()
    matcher = difflib.SequenceMatcher(a=old_lines, b=new_lines, autojunk=False)

    diff_lines: list[DiffLine] = []
    added_words = 0
    removed_words = 0

    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            for offset in range(i2 - i1):
                line_text = old_lines[i1 + offset]
                diff_lines.append(
                    DiffLine(
                        op="equal",
                        old_line_no=i1 + offset + 1,
                        new_line_no=j1 + offset + 1,
                        old_text=line_text,
                        new_text=line_text,
                    )
                )
        elif tag == "delete":
            for idx in range(i1, i2):
                text = old_lines[idx]
                removed_words += len(text.split())
                diff_lines.append(
                    DiffLine(op="delete", old_line_no=idx + 1, new_line_no=None, old_text=text)
                )
        elif tag == "insert":
            for idx in range(j1, j2):
                text = new_lines[idx]
                added_words += len(text.split())
                diff_lines.append(
                    DiffLine(op="insert", old_line_no=None, new_line_no=idx + 1, new_text=text)
                )
        elif tag == "replace":
            pair_count = min(i2 - i1, j2 - j1)
            for offset in range(pair_count):
                o_text = old_lines[i1 + offset]
                n_text = new_lines[j1 + offset]
                inline_tokens, add_w, rem_w = _inline_word_diff(o_text, n_text)
                added_words += add_w
                removed_words += rem_w
                diff_lines.append(
                    DiffLine(
                        op="replace",
                        old_line_no=i1 + offset + 1,
                        new_line_no=j1 + offset + 1,
                        old_text=o_text,
                        new_text=n_text,
                        inline_tokens=inline_tokens,
                    )
                )
            for idx in range(i1 + pair_count, i2):
                text = old_lines[idx]
                removed_words += len(text.split())
                diff_lines.append(
                    DiffLine(op="delete", old_line_no=idx + 1, new_line_no=None, old_text=text)
                )
            for idx in range(j1 + pair_count, j2):
                text = new_lines[idx]
                added_words += len(text.split())
                diff_lines.append(
                    DiffLine(op="insert", old_line_no=None, new_line_no=idx + 1, new_text=text)
                )

    unified = "\n".join(
        difflib.unified_diff(
            old_lines,
            new_lines,
            fromfile=f"previous/{article_label}",
            tofile=f"amended/{article_label}",
            lineterm="",
        )
    )
    similarity = round(
        difflib.SequenceMatcher(a=old_text.strip(), b=new_text.strip(), autojunk=False).ratio(),
        4,
    )

    result = ArticleDiff(
        article_label=article_label,
        regulation_title=regulation_title,
        source_ref=source_ref,
        old_text=old_text.strip(),
        new_text=new_text.strip(),
        lines=diff_lines,
        added_words=added_words,
        removed_words=removed_words,
        similarity_ratio=similarity,
        unified_diff=unified,
        plain_summary=summarize_diff_changes(old_text, new_text, language=summary_language),
    )
    result.html_diff = render_diff_html(result)
    return result
