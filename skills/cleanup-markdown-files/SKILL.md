---
name: cleanup-markdown-files
description: Clean and normalize Markdown files, especially Notion exports, for readable Obsidian and broadly compatible rendering while preserving authored content. Use for Markdown formatting cleanup, broken lists or tables, accidental indentation, export artifacts, and whitespace repair; do not use for prose editing or factual rewriting.
license: MIT
metadata:
  short-description: Normalize Markdown without changing its content
  author: Gabriel Bacha
  homepage: https://github.com/gabrielbacha/skills
---

# Clean Up Markdown Files

Repair Markdown structure without rewriting what the author said.

This skill fixes file content only. Folder layout and file renames are out of scope.

## Non-negotiable preservation boundary

- Preserve every authored word, meaningful number, punctuation mark, capitalization choice, URL, link label, image label, attachment destination, and the order of the material.
- Do not correct spelling, grammar, diction, factual claims, or sentence spacing. A formatting request is not permission to edit prose.
- Markdown syntax may change only when the same intended structure is recoverable with certainty. Examples include indentation, list markers, heading markers, table delimiters, emphasis around an entire heading, and Notion wrapper tags.
- Treat YAML frontmatter, fenced or indented code, inline code, HTML blocks, Obsidian wikilinks/embeds, block IDs, and comments as protected syntax. Do not normalize their contents as ordinary prose.
- Do not guess missing links or attachment targets. Report them.
- Treat ambiguous empty list items, indentation, or container labels conservatively. Leave them unchanged and report them unless context makes their structural purpose clear.
- Operate only on paths the user authorized. Preserve unrelated changes.

## Workflow

1. Resolve the exact target files. For a directory, include Markdown files recursively unless the user narrows the scope.
2. Snapshot the originals outside the target tree, preferably in a `mktemp -d` directory. Never use a broad or unresolved path for cleanup.
3. Run the read-only auditor:

   ```bash
   python3 scripts/audit_markdown.py PATH [PATH ...]
   ```

4. Read [references/formatting-rules.md](references/formatting-rules.md) before repairing Notion exports, tables, callouts, tasks, links, HTML, or ambiguous indentation.
5. Classify every finding before editing. Distinguish accidental indentation from valid list continuations, blockquotes, and code.
6. Apply focused edits. Do not run a broad formatter that can reflow prose or rewrite the entire file.
7. Compare each edited file or directory with its snapshot:

   ```bash
   python3 scripts/verify_content_preserved.py BEFORE AFTER
   ```

8. If verification fails, inspect the first mismatch and restore the lost or changed authored content. Do not waive a mismatch merely because the output looks cleaner.
9. Rerun the auditor. Review any remaining warnings explicitly; some are intentional constructs that require human judgment.
10. When practical, inspect both source mode and rendered output. Report repaired structures, unresolved ambiguities, and any missing local assets.

Both helpers share the protected-block and table-boundary parser. Verification preserves exact protected comments/code/frontmatter, literal pipes, and table row/cell assignments. It accepts established-column literal-pipe escaping and joined Notion cell continuations, while ambiguous indented content remains protected.

Discovery skips symlink files, reports skipped paths, and prunes `.git`, `node_modules`, cache/virtual-environment, and archive directories before traversal. It does not read external symlink targets.

Both helpers accept `--json`. Exit codes are `0` for clean/equivalent, `1` for findings/differences, and `2` for invalid input or read errors.

## Core cleanup rules

- Normalize Notion non-breaking spaces to ordinary spaces and remove tabs, accidental trailing whitespace, and repeated blank lines. Preserve demonstrably meaningful structural whitespace: an intentional Markdown hard break and an indented blank spacer inside one list item.
- Do not hard-wrap prose. Keep each paragraph on one logical line unless the existing line boundary carries structure.
- Use one clear document-title H1 when the document has a title, then sequential heading levels. Remove accidental indentation and all bold markup from headings without changing heading text.
- Use `-` for unordered lists and four spaces for each nested level. Keep list continuations attached to their parent item, with no blank line between a list marker and its first indented continuation. When the continuation must render on the next visual line, end the parent item with exactly two spaces as an intentional Markdown hard break. Between later continuation paragraphs in the same item, keep a visual paragraph gap by putting exactly the continuation indentation on the otherwise blank line; a truly empty line breaks Obsidian's list guide. Remove duplicated ordered-list syntax such as `1. 1. Item`, but never remove a number that belongs to the authored sentence.
- Keep one blank line between distinct blocks. Do not insert blank lines between consecutive compact list items or consecutive table rows.
- Convert Notion `<aside>` blocks to Obsidian `> [!NOTE]` callouts. Keep all internal text and emoji in their original order.
- Never convert a table into headings, sections, prose, or lists. Keep valid pipe tables and repair broken ones in place: separator row, physical row boundaries, column counts, spacing, and accidental indentation.
- Keep multi-line content inside table cells with `<br>` separators. Preserve bullets inside cells as `- item<br>- item` rather than moving them outside the table.
- Preserve ordinary bracketed placeholders such as `[Add source]`; do not invent destinations or turn them into links.
- Normalize unambiguous task-list spacing, byte-order marks, mixed line endings, broken callout continuation markers, and literal table pipes only when authored content remains identical.
- Audit malformed links, unmatched delimiters, orphaned indentation, toggles, database-property remnants, page-ID suffixes, duplicate titles, and attachment alternatives. Do not automatically resolve these ambiguous cases.
- Never rename exported pages, rewrite internal links, convert property dumps to frontmatter, flatten toggles, fetch bookmark metadata, or relink attachments as part of formatting cleanup. These require separate explicit authorization and whole-tree validation.

The auditor is intentionally conservative. A reported issue is evidence to inspect, not blanket permission to modify it.
