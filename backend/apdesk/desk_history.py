"""Version history for desk/, kept in git: every saved contract is a commit with an author and a note.

The history lives in its own git directory (.desk-history/, gitignored) with desk/ as the work tree,
so edits made through the app never mix with this project's own commits. Run outputs and the inbox
are excluded; contracts, shared rules, records and tools are tracked.
"""

import os
import subprocess
from pathlib import Path

from apdesk.arms.common import DESK, ROOT

GIT_DIR = ROOT / ".desk-history"
EXCLUDE = "inbox/*\n!inbox/.gitkeep\nstages/*/output/*\n!stages/*/output/.gitkeep\n__pycache__/\n"


def _git(*args: str, author: str = "desk", desk: Path = DESK, git_dir: Path = GIT_DIR) -> str:
    env = os.environ | {"GIT_AUTHOR_NAME": author, "GIT_AUTHOR_EMAIL": "", "GIT_COMMITTER_NAME": author,
                        "GIT_COMMITTER_EMAIL": ""}
    p = subprocess.run(["git", f"--git-dir={git_dir}", f"--work-tree={desk}", *args],
                       capture_output=True, text=True, env=env)
    if p.returncode:
        raise RuntimeError(p.stderr.strip() or p.stdout.strip())
    return p.stdout


def ensure(**kw) -> None:
    """Create the history on first use, with the desk as it stands as the first version."""
    git_dir = kw.get("git_dir", GIT_DIR)
    if (git_dir / "HEAD").exists():
        return
    _git("init", "-q", "-b", "main", **kw)
    (git_dir / "info").mkdir(exist_ok=True)
    (git_dir / "info/exclude").write_text(EXCLUDE)
    _git("add", "-A", **kw)
    _git("commit", "-q", "-m", "Desk as set up", author="setup", **kw)


def commit(paths: list[str], author: str, note: str, **kw) -> str | None:
    """Commit these desk-relative paths. Returns the new commit id, or None if nothing changed."""
    ensure(**kw)
    _git("add", "--", *paths, **kw)
    if not _git("diff", "--cached", "--name-only", **kw).strip():
        return None
    _git("commit", "-q", "-m", note, author=author, **kw)
    return _git("rev-parse", "HEAD", **kw).strip()


def save(rel: str, text: str, author: str, note: str, **kw) -> str | None:
    ensure(**kw)  # before writing, so the first edit is its own version, not part of the original
    (kw.get("desk", DESK) / rel).write_text(text)
    return commit([rel], author, note, **kw)


def history(rel: str, **kw) -> list[dict]:
    """Newest first: commit id, author, ISO time and note for every version of one file."""
    ensure(**kw)
    out = _git("log", "--format=%H%x1f%an%x1f%aI%x1f%s", "--", rel, **kw)
    return [dict(zip(("commit", "author", "at", "note"), ln.split("\x1f"))) for ln in out.splitlines()]


def version_counts(**kw) -> dict[str, int]:
    """How many versions each tracked file has."""
    ensure(**kw)
    counts: dict[str, int] = {}
    for ln in _git("log", "--name-only", "--format=", **kw).splitlines():
        if ln:
            counts[ln] = counts.get(ln, 0) + 1
    return counts


def read(rel: str, commit_id: str, **kw) -> str:
    return _git("show", f"{commit_id}:{rel}", **kw)


def restore(rel: str, commit_id: str, author: str, **kw) -> str | None:
    """Restoring is a new version, so the history never loses anything."""
    return save(rel, read(rel, commit_id, **kw), author, f"Restore {rel} to {commit_id[:7]}", **kw)


def snapshot(**kw) -> str:
    """The commit a new run should record. Edits made outside the app (in an editor) are committed
    first, so every run points at an exact, readable version of the desk."""
    ensure(**kw)
    if _git("status", "--porcelain", **kw).strip():
        _git("add", "-A", **kw)
        _git("commit", "-q", "-m", "Edits made outside the desk app", author="outside the app", **kw)
    return _git("rev-parse", "HEAD", **kw).strip()
