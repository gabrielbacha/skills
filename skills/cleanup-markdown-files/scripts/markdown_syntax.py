"""Shared Markdown table boundaries and protected block detection."""
from __future__ import annotations
import re
SEPARATOR_CELL_RE = re.compile(r"^:?-{3,}:?$")
FENCE_RE = re.compile(r"^\s*(`{3,}|~{3,})(.*)$")
RAW_HTML_OPEN_RE = re.compile(r"^\s*<(pre|script|style|code|details)(?:\s|>|$)", re.IGNORECASE)
RAW_HTML_CLOSE_RE = re.compile(r"</(pre|script|style|code|details)\s*>", re.IGNORECASE)

def pipe_positions(line: str) -> list[int]:
    positions: list[int] = []
    escaped = False
    code_delimiter: str | None = None
    index = 0
    while index < len(line):
        char = line[index]
        if escaped:
            escaped = False
        elif char == "\\":
            escaped = True
        elif char == "`":
            end = index
            while end < len(line) and line[end] == "`":
                end += 1
            run = line[index:end]
            code_delimiter = None if code_delimiter == run else run if code_delimiter is None else code_delimiter
            index = end - 1
        elif char == "|" and code_delimiter is None:
            positions.append(index)
        index += 1
    return positions


def split_table_row(line: str) -> list[str] | None:
    positions = pipe_positions(line)
    if len(positions) < 2:
        return None
    stripped = line.strip()
    start = 1 if stripped.startswith("|") else 0
    end = -1 if stripped.endswith("|") else None
    core = stripped[start:end]
    cells: list[str] = []
    current: list[str] = []
    escaped = False
    code_delimiter: str | None = None
    index = 0
    while index < len(core):
        char = core[index]
        if escaped:
            current.append(char)
            escaped = False
        elif char == "\\":
            current.append(char)
            escaped = True
        elif char == "`":
            end_index = index
            while end_index < len(core) and core[end_index] == "`":
                end_index += 1
            run = core[index:end_index]
            current.append(run)
            code_delimiter = None if code_delimiter == run else run if code_delimiter is None else code_delimiter
            index = end_index - 1
        elif char == "|" and code_delimiter is None:
            cells.append("".join(current).strip())
            current = []
        else:
            current.append(char)
        index += 1
    cells.append("".join(current).strip())
    return cells


def is_separator_row(line: str) -> bool:
    cells = split_table_row(line)
    return bool(cells) and all(SEPARATOR_CELL_RE.fullmatch(cell.replace(" ", "")) for cell in cells)


def protected_line_numbers(lines: list[str], include_indent: bool = True) -> tuple[set[int], int | None]:
    """Find frontmatter, fenced code, and raw HTML container lines."""
    protected: set[int] = set()
    if lines and lines[0].lstrip("\ufeff") == "---":
        for index in range(len(lines)):
            protected.add(index)
            if index and lines[index].strip() in {"---", "..."}:
                break
    fence_marker: str | None = None
    fence_start: int | None = None
    html_tag: str | None = None
    in_comment = False
    for index, line in enumerate(lines):
        if index in protected:
            continue
        if fence_marker is not None:
            protected.add(index)
            if re.match(rf"^\s*{re.escape(fence_marker[0])}{{{len(fence_marker)},}}\s*$", line):
                fence_marker = None
                fence_start = None
            continue
        if html_tag is not None:
            protected.add(index)
            if re.search(rf"</{html_tag}\s*>", line, re.IGNORECASE): html_tag = None
            continue
        if in_comment or "<!--" in line:
            protected.add(index)
            in_comment = "-->" not in line
            continue
        fence = FENCE_RE.match(line)
        if fence:
            fence_marker = fence.group(1)
            fence_start = index
            protected.add(index)
            continue
        html_open = RAW_HTML_OPEN_RE.match(line)
        if html_open:
            protected.add(index)
            html_tag = html_open.group(1).lower()
            if RAW_HTML_CLOSE_RE.search(line):
                html_tag = None
    if not include_indent:
        return protected, (fence_start + 1 if fence_marker is not None and fence_start is not None else None)
    list_indent = None
    for index, line in enumerate(lines):
        if index in protected: continue
        marker = re.match(r"^( *)(?:[-+*]|\d+[.)])\s+", line)
        if marker: list_indent = len(marker.group(1)) + 4; continue
        if not line.strip(): continue
        indent = len(line) - len(line.lstrip(" "))
        if line.startswith("\t") or indent >= (list_indent + 4 if list_indent is not None else 4):
            protected.add(index)
        elif indent == 0:
            list_indent = None
    # Empty lines between two indented code lines belong to the same protected block.
    ordered = sorted(protected)
    for first, second in zip(ordered, ordered[1:]):
        if first + 1 < second and lines[first].startswith(("    ", "\t")) and lines[second].startswith(("    ", "\t")) and all(not lines[index].strip() for index in range(first + 1, second)):
            protected.update(range(first + 1, second))
    return protected, (fence_start + 1 if fence_marker is not None and fence_start is not None else None)


def indented_code_lines(lines):
    full, _ = protected_line_numbers(lines)
    basic, _ = protected_line_numbers(lines, include_indent=False)
    return full - basic
