# Markdown Cleanup Rules

Use this guide when a document contains Notion-export artifacts, broken tables, ambiguous indentation, or mixed block structures. The examples are synthetic.

## Preservation test

A repair is formatting-only when a reader receives the same authored text, punctuation, values, links, images, tables, and ordering before and after.

Allowed changes include Markdown delimiters, indentation, blank lines, list numbering syntax, table pipes, Notion wrapper tags, and non-breaking spaces. Disallowed changes include typo fixes, sentence rewrites, punctuation fixes, altered URLs, renamed link labels, moved paragraphs, summarized cells, or invented headings.

## Whitespace and block boundaries

- Replace `U+00A0` Notion spaces with ordinary spaces.
- Replace tabs used for layout with spaces appropriate to the block.
- Remove whitespace at line ends unless two spaces intentionally create a hard line break. In tables, trailing spaces are never needed.
- Collapse two or more blank lines between ordinary blocks to one.
- Put one blank line around headings, blockquotes, tables, thematic breaks, and lists when they meet another block type.
- Do not add blank lines between the rows of a table or between compact sibling list items.
- Do not hard-wrap or join authored prose merely to change line length.
- Remove a UTF-8 byte-order mark and normalize mixed `CRLF`/`LF` line endings to `LF`; retain exactly one final newline. These are encoding repairs, not prose edits.

## Protected regions

Do not apply ordinary Markdown cleanup inside YAML frontmatter, fenced or indented code, inline code, HTML comments, raw HTML containers, Obsidian block IDs, wikilinks, or embeds. Syntax-looking characters there may be literal data. Preserve code-fence length and language labels. Report an unclosed fence instead of guessing where it ends.

Valid HTML constructs such as `<details><summary>` toggles may be meaningful in Obsidian. Preserve them. Empty or redundant `<div>`, `<span>`, `<p>`, `<br>`, and orphaned closing tags may be reported, but remove them only when their lack of visible or structural effect is certain.

## Indentation and headings

Four leading spaces can turn a heading, table, image, or paragraph into a code block. Remove them only after checking that the block is not a child of a list item.

Before:

```markdown
    ## Project notes

    A paragraph that was accidentally indented by an export.
```

After:

```markdown
## Project notes

A paragraph that was accidentally indented by an export.
```

Keep indentation when it carries hierarchy, but do not put a blank line between a list item and its first continuation:

```markdown
1. Main decision  
    Explanation belonging to that decision.

    - Supporting point
```

Use a single H1 for a clear document title. Demote later H1 section headings to H2 and adjust descendants without skipping levels. If the hierarchy is uncertain, report it instead of guessing.

Bold markup never belongs inside a heading. Remove bold delimiters whether they wrap all or part of the heading, including bold text inside a linked heading:

```markdown
## **Planning**
```

becomes:

```markdown
## Planning
```

This changes syntax, not the visible heading text. Preserve italic text inside a heading unless the user also asks to remove it.

## Lists

Use `-` for unordered items and four spaces per nested level. Keep continuation paragraphs indented beneath their item.

Before:

```markdown
1. 1. First action  
    Explanation of the first action.
```

After:

```markdown
1. First action  
    Explanation of the first action.
```

Only remove the second marker when it duplicates exported list syntax. A sentence such as `1. Version 2.0 remains supported` retains `2.0`.

The two spaces after the parent item above are intentional: Obsidian renders a line break without creating a loose paragraph. Never place an empty line between the parent list item and its first indented continuation.

For a paragraph gap later inside that same list item, the visually blank source line must contain exactly the continuation indentation. With four-space continuations:

```markdown
1. Item  
    First paragraph
    
    Second paragraph
```

The line between the paragraphs contains four spaces. This is intentional structural whitespace, not trailing-whitespace damage. A truly empty line there makes Obsidian break the vertical list guide into separate segments.

An empty marker may be an intentional template slot. Report `-` or `1.` with no content; do not delete or populate it automatically.

## Notion asides

Convert Notion asides to Obsidian callouts, not plain blockquotes.

Before:

```markdown
<aside>
💡 Important context

- First detail
- Second detail
</aside>
```

After:

```markdown
> [!NOTE]
> 💡 Important context
>
> - First detail
> - Second detail
```

Keep the entire former aside inside one callout. Use `NOTE` unless the source explicitly identifies another callout type.

Every continuation line and every visually blank line inside a callout must retain `>`. A bare empty line ends the callout:

```markdown
> [!NOTE]
> First paragraph
>
> Second paragraph
>
> - Nested point
```

Add a missing `>` only when surrounding quoted lines prove that the line belongs to the same callout.

## Tasks

Use `- [ ]` and `- [x]`, with one space after the checkbox. Normalize casing and spacing only when a line is unmistakably a task. Preserve its nesting and authored text. Report ambiguous bracketed text instead of turning it into a task.

## Tables

### Simple one-line tables

Keep a table when every logical row fits on one physical line. It must have one header row, one delimiter row, and the same number of cells in every row. Preserve valid alignment markers such as `:---` or `---:`. Existing cosmetic column padding may remain; do not create noisy alignment-only churn.

Escape an authored literal pipe inside a cell as `\|` when the table's established column count proves it is cell content. Do not escape structural delimiters. Inline-code pipes do not split cells.

Repair a row split across lines by joining only the fragments that demonstrably belong to that row. Preserve cell text and its column assignment.

### Multi-line tables

Never convert a table into another structure. Obsidian pipe tables require each logical row on one physical source line, so represent line breaks inside a cell with `<br>`.

```markdown
| Item | Benefits | Risks |
| --- | --- | --- |
| Example A | - First benefit<br>- Second benefit | - First risk |
| Example B | - Another benefit |  |
```

Rules for repairing a broken multi-line table:

1. Preserve the original header, row order, column order, and every empty cell.
2. Join physical source lines belonging to one cell with `<br>`; do not flatten or move their content.
3. Preserve bullet markers inside cells as `- item<br>- item`.
4. Keep each complete logical row on one physical source line.
5. Do not convert rows into headings, lists, prose, HTML tables, or separate sections.
6. If column boundaries cannot be recovered confidently, leave the table unchanged and report the ambiguity.

## Links, images, and placeholders

- Preserve link and image labels and destinations exactly, including URL encoding and query strings.
- Resolve a local image path relative to its Markdown file when auditing it.
- If the target is missing, report it. Do not search-and-substitute a similarly named file without confirming identity.
- Keep non-link placeholders such as `[Choose owner]` as authored text.
- Preserve existing Obsidian wikilinks and embeds unless the user explicitly requests link-style conversion.

## Final review

After editing, run the preservation verifier and auditor. Then inspect high-risk regions: repaired tables, list continuations, heading hierarchy, callouts, and local assets. A visually attractive result is not acceptable if verification shows changed content.

## Audit-only Notion and structural findings

Report these without automatic mutation unless the user separately authorizes the larger operation:

- exported page-ID suffixes and the relative links that depend on them;
- Notion toggles, bookmarks, embeds, or database-property dumps;
- duplicate visible titles, empty headings, headings trapped accidentally inside containers, and stray closing `#` markers;
- orphaned indentation, detached nested lists, incorrect continuation depth, and accidental list capture;
- malformed links, unmatched brackets, backticks, emphasis, HTML tags, or fences;
- missing attachments, capitalization mismatches, paths outside the target tree, and plausible alternative files;
- ambiguous thematic breaks or emphasis spanning blank lines.

Renaming files, rewriting links, converting properties to YAML, flattening toggles, fetching bookmark metadata, or selecting replacement attachments changes document behavior or identity. Handle those only as explicit migrations with a fresh snapshot and whole-tree link verification.
