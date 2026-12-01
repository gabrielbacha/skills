"""Shared, pruned discovery for owned Markdown and vault audit inputs."""
from __future__ import annotations
import os
from pathlib import Path

EXCLUDED = {'.git', '.trash', 'node_modules', '__pycache__', '.venv', '_Archives', '_archives'}

class DiscoveryError(ValueError):
    pass

def scoped_walk(root: Path, report=None):
    root = root.expanduser()
    if root.is_symlink():
        if report: report(root, 'symlink skipped')
        return
    boundary = root.resolve()
    for directory, names, files in os.walk(root, topdown=True, followlinks=False):
        retained = []
        for name in sorted(names):
            path = Path(directory) / name
            if name in EXCLUDED or name.startswith('__archive_'):
                if report: report(path, 'excluded directory pruned')
                continue
            if path.is_symlink():
                if report: report(path, 'symlink skipped')
                continue
            if not path.resolve().is_relative_to(boundary):
                if report: report(path, 'external path skipped')
                continue
            retained.append(name)
            yield path
        names[:] = retained
        for name in sorted(files):
            path = Path(directory) / name
            if path.is_symlink():
                if report: report(path, 'symlink skipped')
                continue
            if not path.resolve().is_relative_to(boundary):
                if report: report(path, 'external path skipped')
                continue
            yield path

def markdown_files(root: Path, report=None):
    root = root.expanduser()
    if root.is_symlink():
        if report: report(root, 'symlink skipped')
        return []
    if not root.exists(): raise DiscoveryError(f'path does not exist: {root}')
    if root.is_file():
        if root.suffix.lower() not in {'.md', '.markdown'}: raise DiscoveryError(f'not a Markdown file: {root}')
        return [root]
    if not root.is_dir(): raise DiscoveryError(f'unsupported path type: {root}')
    return [path for path in scoped_walk(root, report) if path.is_file() and path.suffix.lower() in {'.md', '.markdown'}]
