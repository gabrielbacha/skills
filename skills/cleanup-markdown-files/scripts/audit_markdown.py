#!/usr/bin/env python3
"""Conservatively audit Markdown structure without modifying files."""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from urllib.parse import unquote
sys.path.insert(0, str(Path(__file__).resolve().parent))
from markdown_paths import DiscoveryError, markdown_files
from markdown_syntax import pipe_positions, split_table_row, is_separator_row, protected_line_numbers, indented_code_lines

MARKDOWN_SUFFIXES = {".md", ".markdown"}
HEADING_RE = re.compile(r"^( *)(#{1,6})[ \t]+(.+?)\s*$")
LIST_RE = re.compile(r"^([ ]*)([-+*]|\d+[.)])(?:[ \t]+(.*))?$")
DUPLICATE_ORDERED_RE = re.compile(r"^\s*(?:>\s*)?\d+[.)]\s+\d+[.)]\s+\S")
IMAGE_RE = re.compile(r"!\[([^\]]*)\]\(([^)\s]+)(?:\s+[^)]*)?\)")
SEPARATOR_CELL_RE = re.compile(r"^:?-{3,}:?$")
FENCE_RE = re.compile(r"^\s*(`{3,}|~{3,})(.*)$")
RAW_HTML_OPEN_RE = re.compile(r"^\s*<(pre|script|style|code|details)(?:\s|>|$)", re.IGNORECASE)
RAW_HTML_CLOSE_RE = re.compile(r"</(pre|script|style|code|details)\s*>", re.IGNORECASE)
PAGE_ID_RE = re.compile(r"(?:^|\s)[0-9a-f]{32}(?=\.md(?:$|[#?])|$)", re.IGNORECASE)
PROPERTY_RE = re.compile(r"^[A-Za-z][A-Za-z0-9 _-]{0,40}:\s+\S")


@dataclass(frozen=True)
class Issue:
    path: str
    line: int
    category: str
    severity: str
    message: str
    excerpt: str


class InputError(Exception):
    pass


def collect_files(inputs: list[str]) -> list[Path]:
    files = {}
    def report(path, reason): print(f"discovery: {path}: {reason}", file=sys.stderr)
    try:
        for raw in inputs:
            for path in markdown_files(Path(raw), report): files[str(path.resolve())] = path
    except DiscoveryError as exc: raise InputError(str(exc)) from exc
    return [files[key] for key in sorted(files)]


def visible_excerpt(line: str, limit: int = 140) -> str:
    text = line.replace("\t", "\\t").replace("\u00a0", "\\u00a0")
    return text if len(text) <= limit else text[: limit - 1] + "…"


def local_image_destination(markdown_file: Path, destination: str) -> Path | None:
    if re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*:", destination) or destination.startswith("#"):
        return None
    clean = unquote(destination.strip("<>"))
    return (markdown_file.parent / clean).resolve()


def intentional_list_spacer(lines: list[str], index: int) -> int | None:
    """Return the required spacer indent for a blank line inside one list item."""
    if lines[index].strip() or index == 0 or index + 1 >= len(lines):
        return None
    previous = index - 1
    while previous >= 0 and not lines[previous].strip():
        previous -= 1
    following = index + 1
    while following < len(lines) and not lines[following].strip():
        following += 1
    if previous < 0 or following >= len(lines):
        return None
    previous_indent = len(lines[previous]) - len(lines[previous].lstrip(" "))
    following_indent = len(lines[following]) - len(lines[following].lstrip(" "))
    common_indent = min(previous_indent, following_indent)
    if common_indent == 0:
        return None
    for cursor in range(previous, -1, -1):
        candidate = lines[cursor]
        if not candidate.strip():
            continue
        candidate_indent = len(candidate) - len(candidate.lstrip(" "))
        candidate_list = LIST_RE.match(candidate)
        if candidate_list and candidate_indent < common_indent:
            return common_indent
        if candidate_indent < common_indent:
            return None
    return None



def audit_file(path: Path) -> list[Issue]:
    try:
        raw = path.read_bytes()
        text = raw.decode("utf-8")
    except (OSError, UnicodeError) as exc:
        raise InputError(f"cannot read {path}: {exc}") from exc

    lines = text.splitlines()
    protected, unclosed_fence_line = protected_line_numbers(lines)
    indented = indented_code_lines(lines)
    issues: list[Issue] = []

    def add(line_number: int, category: str, severity: str, message: str) -> None:
        excerpt = visible_excerpt(lines[line_number - 1]) if 0 < line_number <= len(lines) else ""
        issues.append(Issue(str(path), line_number, category, severity, message, excerpt))

    blank_start: int | None = None
    previous_heading_level: int | None = None
    h1_lines: list[int] = []

    if text.startswith("\ufeff"):
        add(1, "utf8-bom", "warning", "UTF-8 byte-order mark should be removed")
    crlf = raw.count(b"\r\n")
    bare_lf = raw.count(b"\n") - crlf
    if crlf and bare_lf:
        add(1, "mixed-line-endings", "warning", "file mixes CRLF and LF line endings")
    if b"\r" in raw.replace(b"\r\n", b""):
        add(1, "stray-carriage-return", "error", "file contains a carriage return outside CRLF")
    if text and not text.endswith(("\n", "\r")):
        add(len(lines), "missing-final-newline", "info", "file has no final newline")
    if unclosed_fence_line is not None:
        add(unclosed_fence_line, "unclosed-code-fence", "error", "code fence is not closed; do not guess where it ends")
    if PAGE_ID_RE.search(path.name):
        add(1, "notion-page-id", "info", "Notion page ID in filename is identity-bearing; rename only as a separately authorized link migration")
    for html_index, html_line in enumerate(lines):
        if re.match(r"^\s*<(?:details|summary)(?:\s|>|$)", html_line, re.IGNORECASE):
            add(html_index + 1, "notion-toggle", "info", "toggle HTML is meaningful; preserve unless flattening is explicitly requested")
            break

    for index, line in enumerate(lines, start=1):
        if index - 1 in protected:
            blank_start = None
            if index - 1 in indented:
                heading = HEADING_RE.match(line)
                if heading:
                    add(index, "indented-heading", "warning", "indented syntax is protected as code; deindent only after explicit review")
                    if "**" in heading.group(3) or "__" in heading.group(3): add(index, "redundant-heading-emphasis", "warning", "indented heading-like code contains emphasis; review its intended block")
                else: add(index, "orphaned-indentation", "warning", "indented code is protected; review whether its indentation is intentional")
            continue
        if not line.strip():
            if blank_start is None:
                blank_start = index
        else:
            if blank_start is not None and index - blank_start > 1:
                add(blank_start, "excess-blank-lines", "warning", f"{index - blank_start} consecutive blank lines")
            blank_start = None

        if "\u00a0" in line:
            add(index, "notion-nbsp", "warning", "Notion non-breaking space should be reviewed and normalized")
        if "\t" in line:
            add(index, "tab-indentation", "warning", "tab character used in Markdown layout")
        hard_break_parent = LIST_RE.match(line.rstrip())
        next_is_continuation = False
        if hard_break_parent and index < len(lines) and lines[index].strip():
            next_indent = len(lines[index]) - len(lines[index].lstrip(" "))
            next_is_continuation = next_indent > len(hard_break_parent.group(1)) and not LIST_RE.match(lines[index])
        intentional_list_break = line.endswith("  ") and not line.endswith("   ") and next_is_continuation
        spacer_indent = intentional_list_spacer(lines, index - 1)
        intentional_spacer = spacer_indent is not None and line == " " * spacer_indent
        if spacer_indent is not None and not intentional_spacer:
            add(index, "broken-list-guide", "error", f"blank line inside a list item must contain exactly {spacer_indent} spaces to keep Obsidian's guide continuous")
        if line.endswith((" ", "\t")) and not intentional_list_break and not intentional_spacer:
            message = "trailing whitespace; confirm it is not an intentional hard break"
            add(index, "trailing-whitespace", "warning", message)
        if line.strip() in {"<aside>", "</aside>"}:
            add(index, "notion-aside", "warning", "Notion aside wrapper should be converted to an Obsidian callout")
        if re.match(r"^\s*</?(?:div|span|p)(?:\s|>|$)", line, re.IGNORECASE):
            add(index, "notion-html-wrapper", "info", "HTML wrapper may be an export remnant; remove only if it has no visible effect")
        if re.match(r"^\s*</(?:aside|div|span|p)>\s*$", line, re.IGNORECASE):
            add(index, "possible-orphan-html-close", "info", "closing HTML tag may be orphaned; review without guessing")
        if re.search(r"<br\s*/?>", line, re.IGNORECASE) and split_table_row(line) is None and not line.lstrip().startswith(">"):
            add(index, "html-break-outside-table", "info", "HTML line break outside a table may be a Notion export remnant")
        heading = HEADING_RE.match(line)
        if re.match(r"^ {0,3}#{1,6}[^#\s]", line):
            add(index, "heading-missing-space", "error", "heading marker is not followed by whitespace")
        if heading:
            indent, hashes, title = heading.groups()
            level = len(hashes)
            if len(indent) >= 4:
                add(index, "indented-heading", "warning", "four-space indentation may render this heading as code; verify list ownership")
            if index > 1 and lines[index - 2].strip():
                add(index, "missing-blank-before-heading", "warning", "heading directly follows another nonblank block")
            if index < len(lines) and lines[index].strip():
                add(index, "missing-blank-after-heading", "warning", "heading directly precedes another nonblank block")
            if "**" in title or re.search(r"__.+?__", title):
                add(index, "redundant-heading-emphasis", "info", "bold markup should be removed from headings")
            if level == 1:
                h1_lines.append(index)
            if previous_heading_level is not None and level > previous_heading_level + 1:
                add(index, "skipped-heading-level", "warning", f"heading jumps from H{previous_heading_level} to H{level}")
            previous_heading_level = level
        elif re.fullmatch(r" {0,3}#{1,6}\s*", line):
            add(index, "empty-heading", "warning", "heading has no authored text; review before removing")

        list_match = LIST_RE.match(line)
        if list_match:
            indent, marker, content = list_match.groups()
            if marker in {"*", "+"}:
                add(index, "noncanonical-bullet", "info", "use '-' for a consistent unordered-list marker")
            if len(indent) % 4:
                add(index, "list-indentation", "warning", "nested list indentation is not a multiple of four spaces")
            if content is None or not content.strip():
                add(index, "empty-list-item", "warning", "empty list item may be an intentional template slot; review manually")
        stripped_line = line.lstrip()
        if re.match(r"^(?:[-+*]\s+)?\[(?: |x|X)?\]\S", stripped_line) or re.match(r"^[-+*]\s+\[\]\s*", stripped_line):
            add(index, "malformed-task-list", "warning", "task checkbox spacing or marker is malformed; normalize only if task intent is certain")
        if DUPLICATE_ORDERED_RE.match(line):
            add(index, "duplicate-ordered-marker", "warning", "ordered-list marker appears duplicated")

        for image in IMAGE_RE.finditer(line):
            destination = image.group(2)
            target = local_image_destination(path, destination)
            if target is not None and not target.exists():
                add(index, "missing-local-image", "error", f"local image target does not exist: {destination}")
        if PAGE_ID_RE.search(line):
            add(index, "notion-page-id", "info", "Notion page ID is identity-bearing; rename only as a separately authorized link migration")
        if line.count("`") % 2 and not FENCE_RE.match(line):
            add(index, "unbalanced-inline-code", "info", "inline-code delimiter may be unmatched; review without inserting syntax")

    if blank_start is not None and len(lines) + 1 - blank_start > 1:
        add(blank_start, "excess-blank-lines", "warning", f"{len(lines) + 1 - blank_start} trailing blank lines")
    if len(h1_lines) > 1:
        for line_number in h1_lines[1:]:
            add(line_number, "multiple-h1", "warning", "document contains more than one H1")

    for index in range(1, len(lines)):
        if index in protected or index - 1 in protected:
            continue
        previous = lines[index - 1]
        current = lines[index]
        if not previous.strip() or not current.strip():
            continue
        previous_list = LIST_RE.match(previous)
        current_list = LIST_RE.match(current)
        if current_list and not previous_list and len(current_list.group(1)) == 0:
            if split_table_row(previous) is None and not HEADING_RE.match(previous):
                add(index + 1, "missing-blank-before-list", "warning", "top-level list directly follows another block")
        if previous_list and not current_list:
            previous_indent = len(previous_list.group(1))
            current_indent = len(current) - len(current.lstrip(" "))
            if current_indent <= previous_indent and split_table_row(current) is None:
                add(index + 1, "missing-blank-after-list", "warning", "another block directly follows a list")

    for index, line in enumerate(lines):
        if index in protected:
            continue
        parent = LIST_RE.match(line)
        if not parent or index + 1 >= len(lines) or lines[index + 1].strip():
            continue
        cursor = index + 1
        while cursor < len(lines) and not lines[cursor].strip():
            cursor += 1
        if cursor >= len(lines):
            continue
        continuation = lines[cursor]
        continuation_indent = len(continuation) - len(continuation.lstrip(" "))
        if continuation_indent > len(parent.group(1)) and not LIST_RE.match(continuation):
            add(index + 2, "loose-list-continuation", "error", "blank line separates a list item from its first indented continuation")

    index = 0
    while index + 1 < len(lines):
        if index in protected or index + 1 in protected:
            index += 1
            continue
        header = split_table_row(lines[index])
        if header is None or not is_separator_row(lines[index + 1]):
            index += 1
            continue
        expected = len(header)
        separator = split_table_row(lines[index + 1]) or []
        if len(separator) != expected:
            add(index + 2, "table-column-count", "error", f"separator has {len(separator)} cells; expected {expected}")
        if lines[index].startswith("    "):
            add(index + 1, "indented-table", "warning", "four-space indentation may render this table as code; verify list ownership")
        if index > 0 and lines[index - 1].strip():
            add(index + 1, "missing-blank-before-table", "warning", "table directly follows another nonblank block")
        cursor = index + 2
        while cursor < len(lines) and lines[cursor].strip():
            row = split_table_row(lines[cursor])
            if row is None:
                if lines[cursor].startswith((" ", "-", "+", "*")):
                    add(cursor + 1, "multiline-table-cell", "error", "physical line interrupts a table row; keep the table and join cell lines with <br>")
                    cursor += 1
                    continue
                break
            if len(row) != expected:
                add(cursor + 1, "table-column-count", "error", f"row has {len(row)} cells; expected {expected}")
            if not lines[cursor].strip().endswith("|"):
                add(cursor + 1, "table-open-row", "warning", "table row has no closing pipe and may be split")
            cursor += 1
        if cursor < len(lines) and lines[cursor].strip():
            add(cursor + 1, "missing-blank-after-table", "warning", "another block directly follows the table")
        index = max(index + 1, cursor)

    for index, line in enumerate(lines):
        if index in protected or line.strip():
            continue
        previous = index - 1
        following = index + 1
        while previous >= 0 and not lines[previous].strip():
            previous -= 1
        while following < len(lines) and not lines[following].strip():
            following += 1
        if previous >= 0 and following < len(lines) and lines[previous].lstrip().startswith(">") and lines[following].lstrip().startswith(">") and line != ">":
            add(index + 1, "broken-callout-gap", "error", "blank line inside a blockquote or callout must retain '>'")

    for index, line in enumerate(lines):
        if index in protected or not line.startswith("    ") or not line.strip():
            continue
        previous = index - 1
        while previous >= 0 and not lines[previous].strip():
            previous -= 1
        if previous < 0 or (not LIST_RE.match(lines[previous]) and not lines[previous].startswith(("    ", ">"))):
            add(index + 1, "orphaned-indentation", "warning", "four-space block has no clear list, quote, or code parent")

    property_lines = [index for index, line in enumerate(lines[:20]) if index not in protected and PROPERTY_RE.match(line.lstrip("\ufeff"))]
    if len(property_lines) >= 2:
        add(property_lines[0] + 1, "possible-notion-properties", "info", "leading property-like lines may be a Notion database export; do not convert to frontmatter automatically")

    issues.sort(key=lambda issue: (issue.line, issue.category))
    return issues


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Audit Markdown formatting without changing files.")
    parser.add_argument("paths", nargs="+", help="Markdown files or directories to inspect recursively")
    parser.add_argument("--json", action="store_true", help="emit machine-readable JSON")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        files = collect_files(args.paths)
        if not files:
            raise InputError("no Markdown files found")
        by_file = {str(path): audit_file(path) for path in files}
    except InputError as exc:
        if args.json:
            print(json.dumps({"error": str(exc)}, ensure_ascii=False, indent=2))
        else:
            print(f"error: {exc}", file=sys.stderr)
        return 2

    total = sum(len(items) for items in by_file.values())
    if args.json:
        payload = {
            "files": [
                {"path": path, "issue_count": len(items), "issues": [asdict(item) for item in items]}
                for path, items in by_file.items()
            ],
            "summary": {"files": len(by_file), "issues": total},
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        for path, items in by_file.items():
            print(f"{path}: {len(items)} issue(s)")
            for item in items:
                print(f"  {item.line}: [{item.severity}] {item.category}: {item.message}")
                if item.excerpt:
                    print(f"      {item.excerpt}")
        print(f"Summary: {len(by_file)} file(s), {total} issue(s)")
    return 1 if total else 0


if __name__ == "__main__":
    raise SystemExit(main())
