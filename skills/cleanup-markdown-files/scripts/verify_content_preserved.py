#!/usr/bin/env python3
"""Verify that Markdown cleanup preserved authored content and references."""

from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
from dataclasses import asdict, dataclass
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from markdown_paths import DiscoveryError, markdown_files
from markdown_syntax import split_table_row, is_separator_row, protected_line_numbers as shared_protected_lines

MARKDOWN_SUFFIXES = {".md", ".markdown"}
SEPARATOR_CELL_RE = re.compile(r"^:?-{3,}:?$")
STRUCTURAL_PREFIX_RE = re.compile(r"^(?:>\s?|#{1,6}\s+|[-+*](?:\s+|$)|\d+[.)](?:\s+|$)|\[[ xX]\]\s+)")
HTML_COMMENT_RE = re.compile(r"<!--.*?-->", re.DOTALL)
FENCE_RE = re.compile(r"^\s*(`{3,}|~{3,})(.*)$")
RAW_HTML_OPEN_RE = re.compile(r"^\s*<(pre|script|style|code|details)(?:\s|>|$)", re.IGNORECASE)


@dataclass(frozen=True)
class Reference:
    kind: str
    label: str
    destination: str


@dataclass(frozen=True)
class Difference:
    path: str
    category: str
    message: str
    before_context: str = ""
    after_context: str = ""


class InputError(Exception):
    pass


def plain_inline(value: str) -> str:
    value = value.replace("\u00a0", " ")
    value = re.sub(r"(?:\*\*|__|~~|`)", "", value)
    return " ".join(value.split())


def multiline_table_headers(text: str) -> list[list[str]]:
    lines = text.splitlines()
    headers: list[list[str]] = []
    index = 0
    while index + 1 < len(lines):
        cells = split_table_row(lines[index])
        if cells is None or not is_separator_row(lines[index + 1]):
            index += 1
            continue
        multiline = bool(re.search(r"<br\s*/?>", lines[index], flags=re.IGNORECASE))
        cursor = index + 2
        while cursor < len(lines) and lines[cursor].strip():
            row = split_table_row(lines[cursor])
            if row is not None:
                if re.search(r"<br\s*/?>", lines[cursor], flags=re.IGNORECASE):
                    multiline = True
            elif lines[cursor].startswith((" ", "-", "+", "*")):
                multiline = True
            else:
                break
            cursor += 1
        if multiline:
            headers.append([plain_inline(cell) for cell in cells])
        index = max(index + 1, cursor)
    return headers


def protect_references(text: str) -> tuple[str, list[Reference]]:
    output: list[str] = []
    references: list[Reference] = []
    index = 0
    pattern = re.compile(r"(!?)\[\[([^\]]+)\]\]|(!?)\[([^\]]*)\]\(")
    while index < len(text):
        match = pattern.search(text, index)
        if not match:
            output.append(text[index:])
            break
        output.append(text[index : match.start()])
        if match.group(2) is not None:
            wiki_value = match.group(2)
            destination, separator, label = wiki_value.partition("|")
            kind = "wiki-image" if match.group(1) else "wikilink"
            references.append(Reference(kind, plain_inline(label) if separator else "", destination))
            output.append(f" ⟦REFERENCE:{len(references) - 1}⟧ ")
            index = match.end()
            continue
        cursor = match.end()
        depth = 1
        escaped = False
        while cursor < len(text) and depth:
            char = text[cursor]
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == "(":
                depth += 1
            elif char == ")":
                depth -= 1
            cursor += 1
        if depth:
            output.append(text[match.start() :])
            break
        destination = text[match.end() : cursor - 1]
        kind = "image" if match.group(3) else "link"
        references.append(Reference(kind, plain_inline(match.group(4)), destination))
        output.append(f" ⟦REFERENCE:{len(references) - 1}⟧ ")
        index = cursor
    return "".join(output), references


def protect_inline_code(text: str) -> tuple[str, list[Reference]]:
    references: list[Reference] = []
    pattern = re.compile(r"(?<!\\)(`+)([^`\n]*?)\1")

    def replace(match: re.Match[str]) -> str:
        references.append(Reference("inline-code", "", match.group(0)))
        return f" ⟦INLINE:{len(references) - 1}⟧ "

    return pattern.sub(replace, text), references


def protected_line_numbers(lines: list[str]) -> set[int]:
    return shared_protected_lines(lines)[0]


def remove_structural_prefixes(line: str) -> str:
    result = line.lstrip()
    while result.startswith(">"):
        result = re.sub(r"^>\s?", "", result, count=1)
    result = re.sub(r"^#{1,6}\s+", "", result, count=1)
    ordered = re.match(r"^(\d+[.)])\s+", result)
    if ordered:
        result = result[ordered.end():]
        duplicate = re.match(r"^(\d+[.)])\s+", result)
        if duplicate and duplicate.group(1) == ordered.group(1): result = result[duplicate.end():]
    else:
        result = re.sub(r"^[-+*](?:\s+|$)", "", result, count=1)
    return re.sub(r"^\[[ xX]\]\s+", "", result, count=1)


def table_model(text: str):
    lines = text.splitlines()
    protected = protected_line_numbers(lines)
    tables, output = [], []
    index = 0
    while index < len(lines):
        header = split_table_row(lines[index])
        if index in protected or not header or index + 1 >= len(lines) or not is_separator_row(lines[index + 1]):
            output.append(lines[index]); index += 1; continue
        width = len(header)
        rows = [header]
        cursor = index + 2
        while cursor < len(lines) and lines[cursor].strip():
            raw = lines[cursor]
            cells = split_table_row(raw)
            if cells is None: break
            cursor += 1
            while len(cells) < width and cursor < len(lines) and lines[cursor].strip() and not lines[cursor].lstrip().startswith("|"):
                raw += "<br>" + lines[cursor].strip(); cursor += 1; cells = split_table_row(raw) or cells
            if len(cells) > width:
                cells = cells[:width - 1] + [" | ".join(cells[width - 1:])]
            rows.append(cells)
        canonical_rows = tuple(tuple(plain_inline(re.sub(r"<br\s*/?>", "\n", cell, flags=re.I).replace("\\|", "|")) for cell in row) for row in rows)
        tables.append(canonical_rows); output.append(f"⟦TABLE:{len(tables) - 1}⟧")
        index = cursor
    return "\n".join(output), tables


def canonicalize(text: str, repeated_labels: set[str] | None = None) -> tuple[str, list[Reference]]:
    text = unicodedata.normalize("NFC", text).replace("\u00a0", " ").replace("\r\n", "\n").replace("\r", "\n").lstrip("\ufeff")
    comments = [Reference("html-comment", "", match.group(0)) for match in HTML_COMMENT_RE.finditer(text)]
    def comment_marker(match): return "⟦COMMENT⟧" + "\n" * match.group(0).count("\n")
    text = HTML_COMMENT_RE.sub(comment_marker, text)
    protected_indexes = protected_line_numbers(text.splitlines())
    inline_protected, inline_references = protect_inline_code(text)
    protected, references = protect_references(inline_protected)
    references = comments + inline_references + references
    protected, _tables = table_model(protected)
    protected_indexes = protected_line_numbers(protected.splitlines())
    labels = repeated_labels or set()
    chunks: list[str] = []

    for line_index, raw_line in enumerate(protected.splitlines()):
        if line_index in protected_indexes:
            chunks.append("⟦PROTECTED⟧" + raw_line)
            continue
        stripped = raw_line.strip()
        if not stripped or stripped in {"<aside>", "</aside>"}:
            continue
        if is_separator_row(raw_line) or re.fullmatch(r"\s*(?:-{3,}|\*{3,}|_{3,})\s*", raw_line):
            continue
        line = re.sub(r"<br\s*/?>", " | ", raw_line, flags=re.IGNORECASE)
        line = re.sub(r"(?<=\|)\s*(?:[-+*]|\d+[.)])\s+", " ", line)
        line = remove_structural_prefixes(line)
        if re.fullmatch(r"\[![A-Za-z0-9_-]+\][+-]?", line.strip()):
            continue
        structural_label = re.fullmatch(r"\s*[-+*]\s+(?:\*\*|__)(.+?)(?:\*\*|__)\s*", raw_line)
        label_candidate = plain_inline(structural_label.group(1)) if structural_label else ""
        if label_candidate in labels:
            continue
        line = line.replace("\\|", "|")
        line = re.sub(r"(?:\*\*|__|~~|`)", "", line)
        line = " ".join(line.split())
        if line:
            chunks.append(line)
    return " ".join(chunks), references


def context_at(value: str, index: int, radius: int = 55) -> str:
    start = max(0, index - radius)
    end = min(len(value), index + radius)
    prefix = "…" if start else ""
    suffix = "…" if end < len(value) else ""
    return prefix + value[start:end] + suffix


def first_mismatch(before: str, after: str) -> int:
    limit = min(len(before), len(after))
    for index in range(limit):
        if before[index] != after[index]:
            return index
    return limit


def compare_file(before: Path, after: Path, display_path: str) -> list[Difference]:
    try:
        before_text = before.read_bytes().decode("utf-8")
        after_text = after.read_bytes().decode("utf-8")
    except (OSError, UnicodeError) as exc:
        raise InputError(f"cannot read comparison pair {before} / {after}: {exc}") from exc

    header_groups = multiline_table_headers(before_text)
    repeated_labels = {label for headers in header_groups for label in headers[1:] if label}
    _, before_tables = table_model(before_text)
    _, after_tables = table_model(after_text)
    before_value, before_refs = canonicalize(before_text)
    after_value, after_refs = canonicalize(after_text, repeated_labels)
    differences: list[Difference] = []
    if before_tables != after_tables:
        differences.append(Difference(display_path, "table-cell-changed", "table rows or cell assignments changed", repr(before_tables), repr(after_tables)))
    before_protected = protected_line_numbers(before_text.splitlines())
    after_protected = protected_line_numbers(after_text.splitlines())
    before_blocks = [line for index, line in enumerate(before_text.splitlines(keepends=True)) if index in before_protected]
    after_blocks = [line for index, line in enumerate(after_text.splitlines(keepends=True)) if index in after_protected]
    if before_blocks != after_blocks:
        differences.append(Difference(display_path, "protected-region-changed", "protected comments/code/frontmatter bytes changed", repr(before_blocks), repr(after_blocks)))

    if before_refs != after_refs:
        mismatch = next(
            (index for index, pair in enumerate(zip(before_refs, after_refs)) if pair[0] != pair[1]),
            min(len(before_refs), len(after_refs)),
        )
        before_ref = asdict(before_refs[mismatch]) if mismatch < len(before_refs) else None
        after_ref = asdict(after_refs[mismatch]) if mismatch < len(after_refs) else None
        differences.append(
            Difference(
                display_path,
                "reference-changed",
                f"link/image sequence differs at reference {mismatch + 1}",
                json.dumps(before_ref, ensure_ascii=False),
                json.dumps(after_ref, ensure_ascii=False),
            )
        )

    if before_value != after_value:
        index = first_mismatch(before_value, after_value)
        differences.append(
            Difference(
                display_path,
                "authored-content-changed",
                f"normalized authored content first differs at character {index + 1}",
                context_at(before_value, index),
                context_at(after_value, index),
            )
        )
    return differences


def file_map(path: Path) -> dict[str, Path]:
    def report(item, reason): print(f"discovery: {item}: {reason}", file=sys.stderr)
    try: files = markdown_files(path, report)
    except DiscoveryError as exc: raise InputError(str(exc)) from exc
    return {candidate.name if path.is_file() else str(candidate.relative_to(path)): candidate for candidate in files}


def compare_paths(before: Path, after: Path) -> list[Difference]:
    if before.is_symlink() or after.is_symlink(): raise InputError("symlink comparison input skipped; external targets are not read")
    if not before.exists():
        raise InputError(f"before path does not exist: {before}")
    if not after.exists():
        raise InputError(f"after path does not exist: {after}")
    if before.is_file() != after.is_file():
        raise InputError("before and after must both be files or both be directories")
    if before.is_file():
        if before.suffix.lower() not in MARKDOWN_SUFFIXES:
            raise InputError(f"not a Markdown file: {before}")
        if after.suffix.lower() not in MARKDOWN_SUFFIXES:
            raise InputError(f"not a Markdown file: {after}")
        return compare_file(before, after, after.name)

    before_files = file_map(before)
    after_files = file_map(after)
    differences: list[Difference] = []
    for relative in sorted(before_files.keys() - after_files.keys()):
        differences.append(Difference(relative, "missing-file", "Markdown file is missing from the after path"))
    for relative in sorted(after_files.keys() - before_files.keys()):
        differences.append(Difference(relative, "added-file", "Markdown file was added to the after path"))
    for relative in sorted(before_files.keys() & after_files.keys()):
        differences.extend(compare_file(before_files[relative], after_files[relative], relative))
    return differences


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Verify that Markdown formatting cleanup preserved authored content.")
    parser.add_argument("before", help="original Markdown file or directory")
    parser.add_argument("after", help="cleaned Markdown file or matching directory")
    parser.add_argument("--json", action="store_true", help="emit machine-readable JSON")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        differences = compare_paths(Path(args.before).expanduser(), Path(args.after).expanduser())
    except InputError as exc:
        if args.json:
            print(json.dumps({"error": str(exc)}, ensure_ascii=False, indent=2))
        else:
            print(f"error: {exc}", file=sys.stderr)
        return 2

    if args.json:
        print(
            json.dumps(
                {"equivalent": not differences, "difference_count": len(differences), "differences": [asdict(item) for item in differences]},
                ensure_ascii=False,
                indent=2,
            )
        )
    elif differences:
        for item in differences:
            print(f"{item.path}: {item.category}: {item.message}")
            if item.before_context or item.after_context:
                print(f"  before: {item.before_context}")
                print(f"  after:  {item.after_context}")
        print(f"Result: content differs ({len(differences)} difference(s))")
    else:
        print("Result: authored content and references are preserved")
    return 1 if differences else 0


if __name__ == "__main__":
    raise SystemExit(main())
