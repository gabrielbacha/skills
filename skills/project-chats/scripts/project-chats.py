#!/usr/bin/env python3
"""Read Claude Code, Codex and Antigravity conversations for one project folder.

Read-only. Shows only the user's prompts, each agent's final reply per turn and
the files that turn changed (no tool calls, tool output or system text).

  project-chats.py new    --reader APP [--match TEXT] [--doc PATH ...] [--project DIR] [--exclude APP]
  project-chats.py latest [--match TEXT] [--project DIR] [--exclude APP] [--last N] [--full] [--include-runs]
  project-chats.py list   [--project DIR] [--since 7d] [--any-folder] [--include-runs]
  project-chats.py show   APP:ID [--last N] [--full]
  project-chats.py plan   [APP:ID] [--match TEXT] [--project DIR] [--exclude APP] [--include-runs]

APP is claude, codex or antigravity. `new` prints only what changed since this reader's
last `new`: turns, plan, and a diff of each --doc. Its cursor and the metadata cache are
machine-local, in ~/.cache/project-chats (transcripts are machine-local too).
"""
import argparse
import difflib
import glob
import hashlib
import json
import os
import re
import sqlite3
import sys
import time
from datetime import datetime, timezone
from urllib.parse import unquote, urlparse

HOME = os.path.expanduser("~")
CLAUDE_DIR = os.path.join(HOME, ".claude", "projects")
CODEX_DIR = os.path.join(HOME, ".codex", "sessions")
CODEX_INDEX = os.path.join(HOME, ".codex", "session_index.jsonl")
AGY_HOMES = [os.path.join(HOME, ".gemini", "antigravity"), os.path.join(HOME, ".gemini", "antigravity-cli")]
APPS = ("claude", "codex", "antigravity")
REPLY_CAP = 2000  # characters per reply unless --full
STATE_DIR = os.path.join(HOME, ".cache", "project-chats")
CACHE_FILE = os.path.join(STATE_DIR, "meta-cache.json")
RECENT = 86400  # a chat active in the last 24 h counts as a rival candidate


def load_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def save_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f)
    os.replace(tmp, path)


_cache = None
_cache_dirty = False


def cached(path, fn):
    """fn(path), cached by path, mtime and size, so unchanged transcripts are not parsed again."""
    global _cache, _cache_dirty
    if _cache is None:
        _cache = load_json(CACHE_FILE, {})
    st = os.stat(path)
    key = f"{st.st_mtime_ns}:{st.st_size}"
    hit = _cache.get(path)
    if hit and hit[0] == key:
        return hit[1]
    value = fn(path)
    _cache[path] = [key, value]
    _cache_dirty = True
    return value


def save_cache():
    if _cache_dirty:
        try:
            live = {p: v for p, v in _cache.items() if os.path.exists(p)}
            save_json(CACHE_FILE, live)
        except OSError:
            pass  # a cache that cannot be written only costs speed


def ts(value):
    """Parse an ISO time to epoch seconds; 0 when missing."""
    if not value:
        return 0.0
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00").replace(" ", "T")).timestamp()
    except ValueError:
        return 0.0


def fmt(epoch):
    return datetime.fromtimestamp(epoch).strftime("%Y-%m-%d %H:%M") if epoch else "?"


def in_project(folder, project):
    if not folder:
        return False
    folder = os.path.realpath(folder)
    return folder == project or folder.startswith(project + os.sep)


def human_text(text):
    """True for a prompt the user typed, false for injected system or command text."""
    t = (text or "").strip()
    return (bool(t) and not t.startswith("<") and not t.lower().startswith("[cccc]")
            and not t.startswith("# AGENTS.md instructions"))


# Writes inside the apps' own folders (plan files, Antigravity artifacts) are not project changes.
APP_DIRS = tuple(os.path.join(HOME, d) + os.sep for d in (".claude", ".codex", ".gemini"))


def add_file(turn, path):
    if turn is None or not path:
        return
    path = unquote(path[7:]) if path.startswith("file://") else path
    if path.startswith(APP_DIRS) or path in turn["files"]:
        return
    turn["files"].append(path)


def new_turn(t, prompt):
    return {"time": t, "prompt": prompt.strip(), "reply": "", "files": []}


# ---------- Claude Code ----------

def claude_files():
    return glob.glob(os.path.join(CLAUDE_DIR, "*", "*.jsonl"))


def claude_meta(path):
    """(folder, title, first_prompt, entrypoint) from a Claude transcript."""
    folder = title = first = entry = None
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            try:
                e = json.loads(line)
            except ValueError:
                continue
            if e.get("type") == "custom-title" and e.get("customTitle"):
                title = e["customTitle"]  # the latest one is the sidebar title
            if not folder and e.get("cwd"):
                folder = e["cwd"]
            if not entry and e.get("entrypoint"):
                entry = e["entrypoint"]
            if not first and e.get("type") == "user" and not e.get("isMeta"):
                text = claude_user_text(e)
                if human_text(text):
                    first = text
    return folder, title, first, entry


def claude_user_text(e):
    c = (e.get("message") or {}).get("content")
    if isinstance(c, str):
        return c
    if isinstance(c, list) and not any(b.get("type") == "tool_result" for b in c if isinstance(b, dict)):
        return "\n".join(b.get("text", "") for b in c if isinstance(b, dict) and b.get("type") == "text")
    return ""


CLAUDE_WRITES = ("Edit", "Write", "MultiEdit", "NotebookEdit")


def claude_plan(path):
    """The last plan this Claude chat submitted with ExitPlanMode: (time, text, status) or None."""
    plan, results = None, {}
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            try:
                e = json.loads(line)
            except ValueError:
                continue
            c = (e.get("message") or {}).get("content")
            if not isinstance(c, list):
                continue
            for b in c:
                if not isinstance(b, dict):
                    continue
                if b.get("type") == "tool_use" and b.get("name") == "ExitPlanMode":
                    inp = b.get("input") or {}
                    text = inp.get("plan")
                    if not text and inp.get("planFilePath") and os.path.exists(inp["planFilePath"]):
                        text = open(inp["planFilePath"], encoding="utf-8", errors="replace").read()
                    if text:
                        plan = {"time": ts(e.get("timestamp")), "text": text, "id": b.get("id")}
                elif b.get("type") == "tool_result" and b.get("tool_use_id"):
                    results[b["tool_use_id"]] = json.dumps(b.get("content"))
    if not plan:
        return None
    r = results.get(plan["id"], "")
    status = ("approved by the user" if "approved your plan" in r else
              "rejected by the user (they may have asked for changes)" if "want to proceed" in r else
              "not answered yet")
    return plan["time"], plan["text"], status


def claude_turns(path):
    turns, cur = [], None
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            try:
                e = json.loads(line)
            except ValueError:
                continue
            if e.get("isSidechain"):
                continue
            if e.get("type") == "user" and not e.get("isMeta"):
                text = claude_user_text(e)
                if human_text(text):
                    cur = new_turn(ts(e.get("timestamp")), text)
                    turns.append(cur)
            elif e.get("type") == "assistant" and cur is not None:
                c = (e.get("message") or {}).get("content")
                if isinstance(c, list):
                    for b in c:
                        if isinstance(b, dict) and b.get("type") == "tool_use" and b.get("name") in CLAUDE_WRITES:
                            add_file(cur, (b.get("input") or {}).get("file_path") or (b.get("input") or {}).get("notebook_path"))
                    texts = [b.get("text", "") for b in c if isinstance(b, dict) and b.get("type") == "text"]
                    if any(t.strip() for t in texts):
                        cur["reply"] = "\n".join(texts).strip()  # keep the last text = final reply
    return turns


# ---------- Codex ----------

def codex_titles():
    """Sidebar titles of Codex threads by id (the last entry per id wins)."""
    titles = {}
    try:
        with open(CODEX_INDEX, encoding="utf-8", errors="replace") as f:
            for line in f:
                try:
                    e = json.loads(line)
                except ValueError:
                    continue
                if e.get("id") and e.get("thread_name"):
                    titles[e["id"]] = e["thread_name"]
    except OSError:
        pass
    return titles


def codex_files():
    return glob.glob(os.path.join(CODEX_DIR, "**", "rollout-*.jsonl"), recursive=True)


PATCH_FILE = re.compile(r"\*\*\* (?:Add|Update|Delete) File: ([^\n\\\\\"]+)")


def codex_events(path):
    """Yield (time, kind, role, phase, value) in file order (Codex CLI and desktop app).
    kind is "msg" (value: text), "file" (value: path) or "plan" (value: plan text)."""
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            try:
                e = json.loads(line)
            except ValueError:
                continue
            t, p = ts(e.get("timestamp")), e.get("payload") or {}
            if e.get("type") == "response_item":
                if p.get("type") == "message" and p.get("role") in ("user", "assistant"):
                    text = "\n".join(c.get("text", "") for c in p.get("content") or [] if isinstance(c, dict))
                    yield t, "msg", p["role"], p.get("phase"), text
                    m = re.search(r"<proposed_plan>\s*(.*?)\s*</proposed_plan>", text, re.S)
                    if p["role"] == "assistant" and m:
                        yield t, "plan", None, None, m.group(1)
                elif p.get("type") in ("custom_tool_call", "function_call"):
                    for path_ in PATCH_FILE.findall(str(p.get("input") or p.get("arguments") or "")):
                        yield t, "file", None, None, path_.strip()
            elif e.get("type") == "event_msg" and p.get("type") == "item_completed":
                item = p.get("item") or {}
                if item.get("type") == "FileChange":
                    for path_ in item.get("changes") or {}:
                        yield t, "file", None, None, path_
                elif item.get("type") == "Plan" and item.get("text"):
                    yield t, "plan", None, None, item["text"]


def codex_messages(path):
    for t, kind, role, phase, value in codex_events(path):
        if kind == "msg":
            yield t, role, phase, value


def codex_plan(path):
    plans = [(t, v) for t, kind, _, _, v in codex_events(path) if kind == "plan"]
    return (plans[-1][0], plans[-1][1], None) if plans else None


def codex_meta(path):
    folder = first = None
    cccc = run = False
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            try:
                e = json.loads(line)
            except ValueError:
                continue
            if e.get("type") == "session_meta":
                p = e.get("payload") or {}
                folder = p.get("cwd")
                cccc = p.get("originator") == "cccc-actor"
                run = p.get("source") == "exec"  # `codex exec`: a headless run, not a sidebar chat
                if isinstance(p.get("source"), dict) and "subagent" in p["source"]:
                    return None, None, None, False, False  # internal subagent run, not a chat with the user
                break
    for _, role, _, text in codex_messages(path):
        if role == "user" and human_text(text):
            first = text
            break
    return folder, None, first, cccc, run


def codex_turns(path):
    turns, cur = [], None
    for t, kind, role, phase, text in codex_events(path):
        if kind == "file":
            add_file(cur, text)
            continue
        if kind != "msg":
            continue
        if role == "user":
            if human_text(text):
                cur = new_turn(t, text)
                cur["final"] = False
                turns.append(cur)
        elif cur is not None and text.strip():
            if phase == "final_answer" or not cur["final"]:
                cur["reply"] = text.strip()
                cur["final"] = phase == "final_answer"
    return turns


# ---------- Antigravity ----------

def agy_conversations():
    """Yield (home, id, folder, title, last_modified) from each Antigravity home's summaries DB."""
    for home in AGY_HOMES:
        db = os.path.join(home, "conversation_summaries.db")
        if not os.path.exists(db):
            continue
        try:
            # immutable=1: open strictly read-only; the app keeps no WAL file beside this DB
            con = sqlite3.connect(f"file:{db}?immutable=1", uri=True)
            rows = con.execute(
                "select conversation_id, title, preview, workspace_uris, last_modified_time from conversation_summaries"
            ).fetchall()
            con.close()
        except sqlite3.Error as err:
            print(f"antigravity: cannot read {db}: {err}", file=sys.stderr)
            continue
        for cid, title, preview, uris, modified in rows:
            folders = []
            try:
                for u in json.loads(uris or "[]"):
                    folders.append(unquote(urlparse(u).path))
            except ValueError:
                pass
            yield home, cid, folders, title or preview, ts(modified)


def agy_transcript(home, cid):
    """transcript_full.jsonl when it exists: transcript.jsonl cuts each reply over ~4,100
    characters to its first and last ~2,000, with a `<truncated N bytes>` marker between."""
    logs = os.path.join(home, "brain", cid, ".system_generated", "logs")
    full = os.path.join(logs, "transcript_full.jsonl")
    return full if os.path.exists(full) else os.path.join(logs, "transcript.jsonl")


AGY_WRITE = re.compile(r"^(?:Created file (\S+) with requested content|"
                       r"The following changes were made by the \w+ tool to: (.+?)\. If relevant)", re.M)
AGY_PLAN_FILES = ("implementation_plan.md", "task.md", "walkthrough.md")


AGY_WRITE_TOOLS = ("write_file", "edit_file", "write_to_file", "replace_file_content", "multi_replace_file_content")


def agy_tool_file(turn, call):
    """Newer transcripts log edits as tool calls; the argument values are JSON-encoded strings."""
    if not isinstance(call, dict) or call.get("name") not in AGY_WRITE_TOOLS or not isinstance(call.get("args"), dict):
        return
    for key in ("Path", "TargetFile", "AbsolutePath"):
        value = call["args"].get(key)
        if isinstance(value, str):
            try:
                value = json.loads(value) if value.startswith('"') else value
            except ValueError:
                pass
            add_file(turn, value)
            return


def agy_plan(path):
    """Antigravity's plan artifacts beside the transcript: (time, text, status) or None."""
    brain = os.path.dirname(os.path.dirname(os.path.dirname(path)))
    parts, newest = [], 0
    for name in AGY_PLAN_FILES:
        f = os.path.join(brain, name)
        if os.path.exists(f):
            newest = max(newest, os.path.getmtime(f))
            parts.append(f"--- {name} ---\n" + open(f, encoding="utf-8", errors="replace").read().strip())
    return (newest, "\n\n".join(parts), None) if parts else None


def agy_turns(path):
    turns, cur = [], None
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if r.get("type") == "USER_INPUT":
                text = r.get("content", "")
                m = re.search(r"<USER_REQUEST>\s*(.*?)\s*</USER_REQUEST>", text, re.S)
                text = m.group(1) if m else text
                if human_text(text):
                    cur = new_turn(ts(r.get("created_at")), text)
                    turns.append(cur)
            elif r.get("type") == "PLANNER_RESPONSE" and cur is not None and not (r.get("content") or "").strip():
                for tc in r.get("tool_calls") or []:
                    agy_tool_file(cur, tc)
            elif r.get("type") == "CODE_ACTION" and cur is not None:  # older transcript format
                for m in AGY_WRITE.finditer(r.get("content") or ""):
                    add_file(cur, (m.group(1) or m.group(2)).rstrip("."))
            elif r.get("type") == "PLANNER_RESPONSE" and cur is not None and (r.get("content") or "").strip():
                for tc in r.get("tool_calls") or []:
                    agy_tool_file(cur, tc)
                cur["reply"] = r["content"].strip()
    return turns


# ---------- common ----------

def conversations(project, any_folder=False):
    """All conversations as dicts: app, id, path, folder, title, last, cccc."""
    out = []
    for path in claude_files():
        if os.path.basename(path).startswith("agy-"):
            continue  # a two-line copy of an Antigravity chat in Claude's format, not a Claude chat
        try:
            folder, title, first, entry = cached(path, claude_meta)
        except OSError:
            continue
        if any_folder or in_project(folder, project):
            out.append({"app": "claude", "id": os.path.basename(path)[:-6], "path": path, "folder": folder,
                        "title": title, "first": first, "last": os.path.getmtime(path),
                        "cccc": (title or "").startswith("cccc-actor"),
                        "run": (entry or "").startswith("sdk")})  # `claude -p` or the SDK: started by a program
    ctitles = codex_titles()
    for path in codex_files():
        try:
            folder, _, first, cccc, run = cached(path, codex_meta)
        except OSError:
            continue
        if any_folder or in_project(folder, project):
            cid = re.sub(r"^rollout-[\dT-]+?-([0-9a-f-]{36})\.jsonl$", r"\1", os.path.basename(path))
            out.append({"app": "codex", "id": cid, "path": path, "folder": folder, "title": ctitles.get(cid), "first": first,
                        "last": os.path.getmtime(path), "cccc": cccc, "run": run})
    for home, cid, folders, title, modified in agy_conversations():
        path = agy_transcript(home, cid)
        if not os.path.exists(path):
            continue
        if any_folder or any(in_project(f, project) for f in folders):
            out.append({"app": "antigravity", "id": cid, "path": path, "folder": folders[0] if folders else None,
                        "title": title, "last": max(modified, os.path.getmtime(path)), "cccc": False, "run": False})
    out.sort(key=lambda c: c["last"], reverse=True)
    return out


def turns_of(conv):
    return {"claude": claude_turns, "codex": codex_turns, "antigravity": agy_turns}[conv["app"]](conv["path"])


def plan_of(conv):
    return {"claude": claude_plan, "codex": codex_plan, "antigravity": agy_plan}[conv["app"]](conv["path"])


def origin(conv):
    """How the chat was started, for the muted ref line; empty for a normal sidebar chat."""
    if conv["cccc"]:
        return "run by CCCC"
    if conv["run"]:
        return "run by an agent or script, not in the sidebar"
    return ""


def rel(path, folder):
    if folder and in_project(path, os.path.realpath(folder)):
        return os.path.relpath(os.path.realpath(path), os.path.realpath(folder))
    return path


APP_NAMES = {"claude": "Claude", "codex": "Codex", "antigravity": "Antigravity"}


def label(conv):
    """The chat's sidebar title; untitled chats fall back to their first prompt."""
    if conv.get("title"):
        return one_line(conv["title"], 80)
    first = conv.get("first")
    if conv.get("run"):
        return f"run started by another agent: {one_line(first, 60)}" if first else "run started by another agent"
    return f"untitled: {one_line(first, 60)}" if first else "untitled"


def one_line(text, n=90):
    t = " ".join((text or "").split())
    return t if len(t) <= n else t[: n - 1] + "…"


def print_conv(conv, last, full, rivals=()):
    turns = turns_of(conv)
    shown = turns if last <= 0 else turns[-last:]
    print(f"=== {APP_NAMES[conv['app']]} chat \"{label(conv)}\" | last active {fmt(conv['last'])}")
    tag = f", {origin(conv)}" if origin(conv) else ""
    print(f"    (ref {conv['app']}:{conv['id']}{tag})")
    print_rivals(rivals)
    has_plan = "yes, run `plan " + f"{conv['app']}:{conv['id'][:8]}` to read it" if plan_of(conv) else "none"
    print(f"    folder: {conv['folder']} | {len(turns)} turns, showing {len(shown)} | plan: {has_plan}\n")
    for t in shown:
        print_turn(conv, t, full)


def print_plan(conv):
    plan = plan_of(conv)
    name = APP_NAMES[conv["app"]]
    if not plan:
        print(f"=== {name} chat \"{label(conv)}\": no plan\n")
        return
    when, text, status = plan
    print(f"=== {name} plan in chat \"{label(conv)}\" | written {fmt(when)}")
    tag = f", {origin(conv)}" if origin(conv) else ""
    print(f"    (ref {conv['app']}:{conv['id']}{tag})")
    print(f"    status: {status or 'unknown; check the chat with `show` for what the user said about it'}\n")
    print(text.strip() + "\n")


def pick(convs, app, match, include_runs):
    """The chat to read for one app: the most recent with prompts, whose title contains `match`.
    Returns (conv, rivals): rivals are the other candidates active in the last 24 h, so a wrong pick shows."""
    mine = [x for x in convs if x["app"] == app and (include_runs or not (x["cccc"] or x["run"]))]
    if match:
        mine = [x for x in mine if match.lower() in label(x).lower()]
    conv = next((x for x in mine if turns_of(x)), None)
    if conv is None:
        return None, []
    rivals = [x for x in mine if x is not conv and x["last"] >= time.time() - RECENT
              and (x["app"] == "antigravity" or x["first"])]
    return conv, rivals


def print_rivals(rivals):
    if rivals:
        names = ", ".join(f"\"{label(x)}\" (ref {x['app']}:{x['id'][:8]})" for x in rivals[:3])
        more = f" and {len(rivals) - 3} more" if len(rivals) > 3 else ""
        print(f"    other recent chats of this app here: {names}{more}. Wrong pick? Pass a narrower --match.")


def print_turn(conv, t, full, note=""):
    reply = t["reply"] or "(no text reply)"
    if not full and len(reply) > REPLY_CAP:
        reply = reply[:REPLY_CAP] + f"\n[… {len(t['reply']) - REPLY_CAP} more characters; use --full]"
    print(f"[{fmt(t['time'])}] User:{note}\n{t['prompt']}\n")
    print(f"{conv['app']}:\n{reply}\n")
    if t["files"]:
        print("files changed: " + ", ".join(rel(p, conv["folder"]) for p in t["files"]) + "\n")


def print_new(conv, rivals, seen):
    """Turns after the cursor, plus the last seen turn again if it grew (it was still running).
    Returns the new cursor for this chat."""
    turns = turns_of(conv)
    prev = seen.get("chat", {})
    fresh = []
    for t in turns:
        sig = [len(t["reply"]), len(t["files"])]
        if t["time"] > prev.get("time", 0):
            fresh.append((t, ""))
        elif t["time"] == prev.get("time") and sig != prev.get("sig"):
            fresh.append((t, " (seen before; the reply or files changed since)"))
    print(f"=== {APP_NAMES[conv['app']]} chat \"{label(conv)}\" | last active {fmt(conv['last'])}")
    print(f"    (ref {conv['app']}:{conv['id']})")
    print_rivals(rivals)
    plan = plan_of(conv)
    plan_time = plan[0] if plan else 0
    if plan and plan_time > seen.get("plan", 0):
        print(f"    plan: {'new or changed' if seen else 'exists'}; run `plan {conv['app']}:{conv['id'][:8]}` to read it")
    if not prev:
        print(f"    first read of this chat: showing the last {min(len(turns), 20)} of {len(turns)} turns")
        fresh = [(t, "") for t in turns[-20:]]
    elif not fresh:
        print(f"    no new turns since {fmt(prev.get('time', 0))}")
    print()
    for t, note in fresh:
        print_turn(conv, t, True, note)
    last = turns[-1] if turns else None
    chat = {"time": last["time"], "sig": [len(last["reply"]), len(last["files"])]} if last else prev
    return {"chat": chat, "plan": plan_time}


def print_doc_diff(path, reader):
    """Unified diff of a shared doc against this reader's copy from its last read, then save the copy."""
    path = os.path.realpath(os.path.expanduser(path))
    snap = os.path.join(STATE_DIR, "docs", reader, hashlib.sha1(path.encode()).hexdigest() + ".txt")
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            now = f.read()
    except OSError:
        print(f"=== doc {path}: cannot read it\n")
        return
    try:
        with open(snap, encoding="utf-8") as f:
            before = f.read()
    except OSError:
        before = None
    if before is None:
        print(f"=== doc {path}: first read; read the whole file\n")
    elif before == now:
        print(f"=== doc {path}: unchanged since your last read\n")
    else:
        diff = difflib.unified_diff(before.splitlines(), now.splitlines(), "at your last read", "now", lineterm="", n=1)
        print(f"=== doc {path}: changed since your last read (your own edits show here too)")
        print("\n".join(diff) + "\n")
    os.makedirs(os.path.dirname(snap), exist_ok=True)
    with open(snap, "w", encoding="utf-8") as f:
        f.write(now)


def parse_since(s):
    m = re.fullmatch(r"(\d+)([hd])", s)
    if not m:
        sys.exit("--since must look like 48h or 7d")
    return time.time() - int(m.group(1)) * (3600 if m.group(2) == "h" else 86400)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    n = sub.add_parser("new", help="only what changed since this reader's last `new`")
    n.add_argument("--reader", choices=APPS, required=True, help="your own app; it is also excluded")
    n.add_argument("--match", help="part of the other chat's sidebar title")
    n.add_argument("--doc", action="append", default=[], help="a shared doc to diff since your last read")
    n.add_argument("--project", default=os.getcwd())
    n.add_argument("--exclude", choices=APPS, action="append", default=[])
    n.add_argument("--include-runs", action="store_true")
    a = sub.add_parser("latest")
    a.add_argument("--match", help="part of the other chat's sidebar title")
    a.add_argument("--project", default=os.getcwd())
    a.add_argument("--exclude", choices=APPS, action="append", default=[])
    a.add_argument("--last", type=int, default=20)
    a.add_argument("--full", action="store_true")
    a.add_argument("--include-runs", action="store_true", help="also CCCC and agent-started runs")
    b = sub.add_parser("list")
    b.add_argument("--project", default=os.getcwd())
    b.add_argument("--since", default="30d")
    b.add_argument("--any-folder", action="store_true")
    b.add_argument("--include-runs", action="store_true", help="also CCCC and agent-started runs")
    c = sub.add_parser("show")
    c.add_argument("ref", help="APP:ID from `list`")
    c.add_argument("--last", type=int, default=20)
    c.add_argument("--full", action="store_true")
    d = sub.add_parser("plan")
    d.add_argument("ref", nargs="?", help="APP:ID; default: the latest chat of each other app")
    d.add_argument("--match", help="part of the other chat's sidebar title")
    d.add_argument("--project", default=os.getcwd())
    d.add_argument("--exclude", choices=APPS, action="append", default=[])
    d.add_argument("--include-runs", action="store_true")
    args = ap.parse_args()

    if getattr(args, "ref", None):
        app, _, cid = args.ref.partition(":")
        match = [x for x in conversations("/", any_folder=True) if x["app"] == app and x["id"].startswith(cid)]
        if not match:
            sys.exit(f"no conversation {args.ref}")
        if args.cmd == "plan":
            print_plan(match[0])
        else:
            print_conv(match[0], 0 if args.full else args.last, args.full)
        return

    project = os.path.realpath(os.path.expanduser(args.project))
    if args.cmd == "list":
        since = parse_since(args.since)
        rows = [x for x in conversations(project, args.any_folder) if x["last"] >= since
                and (x["app"] == "antigravity" or x["first"])  # skip sessions with no prompt from the user
                and (args.include_runs or not x["run"])]
        if not rows:
            print(f"no conversations for {project} since {args.since}")
        for x in rows:
            tag = ", cccc" if x["cccc"] else ", agent run" if x["run"] else ""
            where = f" | {x['folder']}" if args.any_folder else ""
            print(f"{fmt(x['last'])}  {APP_NAMES[x['app']]:<11}  \"{label(x)}\"{where}   (ref {x['app']}:{x['id'][:8]}{tag})")
        return

    # new / latest / plan: the most recent matching conversation of each other app in this folder
    if args.cmd == "new":
        args.exclude.append(args.reader)
        cursor_file = os.path.join(STATE_DIR, f"cursor-{args.reader}.json")
        cursors = load_json(cursor_file, {})
    found = False
    convs = conversations(project)
    for app in APPS:
        if app in args.exclude:
            continue
        conv, rivals = pick(convs, app, args.match, args.include_runs)
        if conv is None:
            what = f" with \"{args.match}\" in its title" if args.match else " with prompts"
            print(f"=== {APP_NAMES[app]}: no conversation{what} in {project}\n")
            continue
        found = True
        if args.cmd == "plan":
            print_plan(conv)
        elif args.cmd == "new":
            key = f"{conv['app']}:{conv['id']}"
            cursors[key] = print_new(conv, rivals, cursors.get(key, {}))
        else:
            print_conv(conv, args.last, args.full, rivals)
    if args.cmd == "new":
        for doc in args.doc:
            print_doc_diff(doc, args.reader)
        save_json(cursor_file, cursors)
    if not found:
        print("No other agent has a matching conversation in this folder. Open the other app on this exact folder, "
              "or run `list --any-folder` to pick one by title.")


if __name__ == "__main__":
    try:
        main()
    except BrokenPipeError:
        sys.stderr.close()
    finally:
        save_cache()
