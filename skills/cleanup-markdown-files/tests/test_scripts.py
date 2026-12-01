#!/usr/bin/env python3
"""Behavioral tests for the Markdown cleanup helper scripts."""

from __future__ import annotations

import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parents[1]


def load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


audit = load_module("audit_markdown", SKILL_ROOT / "scripts" / "audit_markdown.py")
verify = load_module("verify_content_preserved", SKILL_ROOT / "scripts" / "verify_content_preserved.py")


class AuditTests(unittest.TestCase):
    def test_clean_file_has_no_findings(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "clean.md"
            path.write_text(
                "# Title\n\nParagraph.\n\n- First\n    - Nested\n- Second\n\n| A | B |\n| --- | --- |\n| One | Two |\n",
                encoding="utf-8",
            )
            self.assertEqual(audit.audit_file(path), [])

    def test_intentional_list_hard_break_is_clean(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "list.md"
            path.write_text("# Title\n\n1. Item  \n    Continuation\n", encoding="utf-8")
            self.assertEqual(audit.audit_file(path), [])

    def test_detects_empty_intra_item_spacer_that_breaks_obsidian_guide(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "list.md"
            path.write_text("# Title\n\n1. Item  \n    First paragraph\n\n    Second paragraph\n", encoding="utf-8")
            categories = {item.category for item in audit.audit_file(path)}
        self.assertIn("broken-list-guide", categories)

    def test_indented_intra_item_spacer_is_clean(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "list.md"
            path.write_text("# Title\n\n1. Item  \n    First paragraph\n    \n    Second paragraph\n", encoding="utf-8")
            self.assertEqual(audit.audit_file(path), [])

    def test_detects_heading_hierarchy_errors(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "headings.md"
            path.write_text("# Title\n\n### Skipped\n\n# Another H1\n", encoding="utf-8")
            categories = {item.category for item in audit.audit_file(path)}
        self.assertIn("skipped-heading-level", categories)
        self.assertIn("multiple-h1", categories)

    def test_detects_export_artifacts_and_broken_structure(self):
        content = """# Title

Text\u00a0with a Notion space.  

    ### **Indented**

1. 1. Duplicate marker

2. Parent

    Continuation

-

<aside>
Note
</aside>

| Item | Notes |
| --- | --- |
| A | - One
    - Two |
"""
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "broken.md"
            path.write_text(content, encoding="utf-8")
            categories = {item.category for item in audit.audit_file(path)}
        expected = {
            "notion-nbsp",
            "trailing-whitespace",
            "indented-heading",
            "redundant-heading-emphasis",
            "duplicate-ordered-marker",
            "empty-list-item",
            "notion-aside",
            "table-open-row",
            "multiline-table-cell",
            "loose-list-continuation",
        }
        self.assertTrue(expected <= categories, expected - categories)

    def test_detects_missing_local_image(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "note.md"
            path.write_text("# Title\n\n![Diagram](missing%20file.png)\n", encoding="utf-8")
            categories = {item.category for item in audit.audit_file(path)}
        self.assertIn("missing-local-image", categories)

    def test_protects_frontmatter_code_and_details(self):
        content = """---
title: '# Not a heading'
---

```markdown
#Not a heading
- [] Not a task
```

<details>
<summary>#Not a heading</summary>
- [] Not a task
</details>
"""
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "protected.md"
            path.write_text(content, encoding="utf-8")
            categories = {item.category for item in audit.audit_file(path)}
        self.assertEqual(categories, {"notion-toggle"})

    def test_detects_encoding_callout_task_and_properties(self):
        content = "\ufeffStatus: Active\r\nOwner: Person\n\n- []Broken\n\n> [!NOTE]\n> First\n\n> Second\n"
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "export.md"
            path.write_bytes(content.encode("utf-8"))
            categories = {item.category for item in audit.audit_file(path)}
        expected = {"utf8-bom", "mixed-line-endings", "malformed-task-list", "broken-callout-gap", "possible-notion-properties"}
        self.assertTrue(expected <= categories, expected - categories)

    def test_detects_page_ids_orphaned_indentation_and_unclosed_fence(self):
        content = "# Title\n\n    Orphaned paragraph\n\n```text\ncontent\n"
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "Page 0123456789abcdef0123456789abcdef.md"
            path.write_text(content, encoding="utf-8")
            categories = {item.category for item in audit.audit_file(path)}
        expected = {"notion-page-id", "orphaned-indentation", "unclosed-code-fence"}
        self.assertTrue(expected <= categories, expected - categories)


class PreservationTests(unittest.TestCase):
    def compare(self, before_text: str, after_text: str):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            before = root / "before.md"
            after = root / "after.md"
            before.write_text(before_text, encoding="utf-8")
            after.write_text(after_text, encoding="utf-8")
            return verify.compare_file(before, after, "note.md")

    def test_accepts_whitespace_list_heading_and_aside_repairs(self):
        before = """# **Title**

<aside>
💡 Text\u00a0here
</aside>

1. 1. First action
"""
        after = """# Title

> 💡 Text here

1. First action
"""
        self.assertEqual(self.compare(before, after), [])

    def test_accepts_callout_wrapper_and_heading_link_bold_removal(self):
        before = "# [**Linked heading**](https://example.com)\n\n<aside>\n💡 Note\n</aside>\n"
        after = "# [Linked heading](https://example.com)\n\n> [!NOTE]\n> 💡 Note\n"
        self.assertEqual(self.compare(before, after), [])

    def test_accepts_deindented_thematic_break(self):
        before = "# Title\n\n- Template\n\n    Before\n\n    ---\n\n    After\n"
        after = "# Title\n\n**Template**\n\nBefore\n\n---\n\nAfter\n"
        self.assertEqual(self.compare(before, after), [])

    def test_accepts_normalized_empty_list_marker(self):
        self.assertEqual(self.compare("- \n", "-\n"), [])

    def test_accepts_bom_line_endings_task_case_and_escaped_table_pipe(self):
        before = "\ufeff# Title\r\n\r\n- [X] Task\r\n\r\n| A | B |\r\n| --- | --- |\r\n| One | Alpha | Beta |\r\n"
        after = "# Title\n\n- [x] Task\n\n| A | B |\n| --- | --- |\n| One | Alpha \\| Beta |\n"
        self.assertEqual(self.compare(before, after), [])

    def test_rejects_changes_inside_protected_regions_and_inline_code(self):
        cases = [
            ("---\ntitle: Original\n---\n", "---\ntitle: Changed\n---\n"),
            ("```text\n- literal\n```\n", "```text\nliteral\n```\n"),
            ("Use `- literal` here.\n", "Use `literal` here.\n"),
            ("<details>\nOriginal\n</details>\n", "<details>\nChanged\n</details>\n"),
        ]
        for before, after in cases:
            with self.subTest(after=after):
                self.assertTrue(self.compare(before, after))

    def test_accepts_multiline_table_repair(self):
        before = """| Item | Benefits | Risks |
| --- | --- | --- |
| Example A | - First benefit
- Second benefit | - First risk |
| Example B | - Another benefit | |
"""
        after = """| Item | Benefits | Risks |
| --- | --- | --- |
| Example A | - First benefit<br>- Second benefit | - First risk |
| Example B | - Another benefit | |
"""
        self.assertEqual(self.compare(before, after), [])

    def test_rejects_word_punctuation_number_and_order_changes(self):
        cases = [
            ("# Title\n\nAlpha beta.\n", "# Title\n\nAlpha gamma.\n"),
            ("# Title\n\nAlpha beta.\n", "# Title\n\nAlpha beta\n"),
            ("# Title\n\nVersion 2 remains.\n", "# Title\n\nVersion 3 remains.\n"),
            ("# Title\n\nAlpha.\n\nBeta.\n", "# Title\n\nBeta.\n\nAlpha.\n"),
        ]
        for before, after in cases:
            with self.subTest(after=after):
                categories = {item.category for item in self.compare(before, after)}
                self.assertIn("authored-content-changed", categories)

    def test_rejects_link_label_destination_and_image_changes(self):
        cases = [
            ("[Label](https://example.com/a)", "[Renamed](https://example.com/a)"),
            ("[Label](https://example.com/a)", "[Label](https://example.com/b)"),
            ("![Alt](asset.png)", "![Alt](other.png)"),
        ]
        for before, after in cases:
            with self.subTest(after=after):
                categories = {item.category for item in self.compare(before, after)}
                self.assertIn("reference-changed", categories)

    def test_preserves_obsidian_wikilinks_and_embeds(self):
        self.assertEqual(self.compare("[[Folder/Note|Alias]]", "[[Folder/Note|Alias]]"), [])
        cases = [
            ("[[Folder/Note|Alias]]", "[[Folder/Other|Alias]]"),
            ("![[image.png]]", "![[other.png]]"),
        ]
        for before, after in cases:
            with self.subTest(after=after):
                categories = {item.category for item in self.compare(before, after)}
                self.assertIn("reference-changed", categories)

    def test_directory_comparison_rejects_missing_or_added_files(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            before = root / "before"
            after = root / "after"
            before.mkdir()
            after.mkdir()
            (before / "kept.md").write_text("# Kept\n", encoding="utf-8")
            (before / "missing.md").write_text("# Missing\n", encoding="utf-8")
            (after / "kept.md").write_text("# Kept\n", encoding="utf-8")
            (after / "added.md").write_text("# Added\n", encoding="utf-8")
            categories = {item.category for item in verify.compare_paths(before, after)}
        self.assertEqual(categories, {"missing-file", "added-file"})


class SyntaxBoundaryTests(unittest.TestCase):
    compare = PreservationTests.compare
    def test_indented_code_preserves_interior_blank_lines(self):
        self.assertTrue(self.compare("    first = 1\n\n    second = 2\n", "    first = 1\n    second = 2\n"))
    def test_comment_markers_inside_code_do_not_change_block_detection(self):
        from markdown_syntax import protected_line_numbers
        protected, unclosed = protected_line_numbers(["```text", "<!-- literal code", "```", "Ordinary prose"])
        self.assertEqual(protected, {0, 1, 2}); self.assertIsNone(unclosed)
    def test_changed_html_comments_are_rejected(self):
        self.assertTrue(self.compare("Text <!-- keep directive --> after.\n", "Text <!-- changed directive --> after.\n"))
    def test_indented_code_content_and_indentation_are_exact(self):
        self.assertTrue(self.compare("    call(1)\n", "    call(2)\n"))
        self.assertTrue(self.compare("    call(1)\n", "call(1)\n"))
    def test_table_cells_cannot_move_text_even_when_word_order_is_equal(self):
        self.assertTrue(self.compare("| A | B |\n| --- | --- |\n| Alpha | Beta |\n", "| A | B |\n| --- | --- |\n| Alpha Beta | |\n"))
    def test_literal_pipe_and_authored_numeric_prefix_are_not_deleted(self):
        self.assertTrue(self.compare("Alpha | Beta\n", "Alpha Beta\n"))
        self.assertTrue(self.compare("1. 2. Authored sentence\n", "1. Authored sentence\n"))
    def test_inline_code_pipe_stays_in_the_same_cell(self):
        self.assertEqual(self.compare("| A | B |\n| --- | --- |\n| `a|b` | Keep |\n", "| A | B |\n| --- | --- |\n| `a|b` | Keep |\n"), [])

class DiscoveryBoundaryTests(unittest.TestCase):
    def test_external_symlinks_are_reported_and_never_read(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "root"; root.mkdir()
            outside = Path(directory) / "external.md"; outside.write_text("PRIVATE SYNTHETIC MARKER")
            (root / "outside.md").symlink_to(outside)
            (root / "own.md").write_text("# Own\n")
            self.assertEqual([p.name for p in audit.collect_files([str(root)])], ["own.md"])
            self.assertEqual(set(verify.file_map(root)), {"own.md"})
            with self.assertRaises(verify.InputError): verify.compare_paths(root / "outside.md", outside)
    def test_excluded_trees_are_pruned_before_iteration(self):
        from unittest.mock import patch
        import markdown_paths
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name in ["node_modules", ".git", "__archive_old"]:
                (root / name).mkdir(); (root / name / "skip.md").write_text("skip")
            (root / "own.md").write_text("own")
            walked = []; real_walk = markdown_paths.os.walk
            def observing_walk(*args, **kwargs):
                for entry in real_walk(*args, **kwargs): walked.append(Path(entry[0]).name); yield entry
            with patch.object(markdown_paths.os, "walk", observing_walk):
                self.assertEqual([p.name for p in audit.collect_files([str(root)])], ["own.md"])
            self.assertEqual(walked, [root.name])

if __name__ == "__main__":
    unittest.main()
