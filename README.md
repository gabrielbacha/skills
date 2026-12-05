# Agent skills by Gabriel Bacha

[![skills.sh](https://skills.sh/b/gabrielbacha/skills)](https://skills.sh/gabrielbacha/skills)

Skills I use every day with Claude Code, Codex and Antigravity. Each one is a folder with a `SKILL.md` and, where it helps, small Python scripts. They work with any agent that reads [Agent Skills](https://skills.sh).

```bash
npx skills add gabrielbacha/skills
```

To install just one, add `--skill <name>`.

| Skill | What it does |
|---|---|
| [project-chats](skills/project-chats/SKILL.md) | Lets one agent read what you discussed with the others in the same project folder: Claude Code, Codex and Antigravity, from each app's local transcripts. Useful when you run the same question past two or three agents and want them to review each other's answers, or to continue one agent's work in another app. Read-only; no tool output, only your prompts, the final replies, plans and the files each turn changed. |
| [cleanup-markdown-files](skills/cleanup-markdown-files/SKILL.md) | Cleans Markdown, especially Notion exports, for Obsidian without changing a word you wrote. Broken tables, lists, indentation, `<aside>` blocks and stray whitespace get fixed; a verifier script compares the files before and after and fails if any authored content changed. |
| [find-implicit-state-machines](skills/find-implicit-state-machines/SKILL.md) | Finds the state machines hiding in an app as loose booleans, nullable fields and status strings. Reports each one with its states, transitions, the impossible states the code allows today, and a proposed explicit model. |

More skills ship with my products:

- [Section Variants](https://github.com/gabrielbacha/Obsidian-Section-Variants): `npx skills add gabrielbacha/Obsidian-Section-Variants` teaches your agent the plugin's syntax for parallel versions of a section in an Obsidian note.

## Requirements

Python 3.9 or newer for the scripts. project-chats reads transcripts from `~/.claude`, `~/.codex` and `~/.gemini/antigravity` on your machine and writes only a small cache to `~/.cache/project-chats`. Nothing is sent anywhere.

## Managing many skills

If you run skills across Claude Code, Codex and Antigravity, [Skillroom](https://mindfulapps.xyz/skillroom/?utm_source=github&utm_medium=referral&utm_campaign=agent_skills&utm_content=skills_readme) is a free desktop app I make for keeping them in order. It shows what each skill adds to every session, lets you set skills to Automatic, Manual or Parked, and keeps your local edits when a skill updates.

## License

[MIT](LICENSE)

---

Made by [Gabriel Bacha](https://www.gabrielbacha.com/?utm_source=github&utm_medium=referral&utm_campaign=agent_skills&utm_content=skills_readme) at [Mindful Apps](https://mindfulapps.xyz/?utm_source=github&utm_medium=referral&utm_campaign=agent_skills&utm_content=skills_readme). I also make [BaseStudio](https://basestudio.dev/?utm_source=github&utm_medium=referral&utm_campaign=agent_skills&utm_content=skills_readme), a local database app for Obsidian Bases, and [Obsidian plugins](https://mindfulapps.xyz/obsidian/?utm_source=github&utm_medium=referral&utm_campaign=agent_skills&utm_content=skills_readme).
