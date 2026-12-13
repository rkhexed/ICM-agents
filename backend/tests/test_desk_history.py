import shutil
from pathlib import Path

from apdesk import desk_history as dh

ROOT = Path(__file__).resolve().parents[2]
REL = "stages/04_code/CONTEXT.md"


def _desk(tmp_path):
    desk = tmp_path / "desk"
    shutil.copytree(ROOT / "desk", desk, ignore=shutil.ignore_patterns("__pycache__"))
    return {"desk": desk, "git_dir": tmp_path / "hist"}


def test_save_view_and_restore_keep_every_version(tmp_path):
    kw = _desk(tmp_path)
    v1 = (kw["desk"] / REL).read_text()
    c2 = dh.save(REL, v1 + "\nA new rule.\n", "kaushal", "Capex rule for 04_code", **kw)
    assert dh.save(REL, v1 + "\nA new rule.\n", "kaushal", "same text", **kw) is None  # no empty versions
    hist = dh.history(REL, **kw)
    assert [(h["author"], h["note"]) for h in hist] == [("kaushal", "Capex rule for 04_code"),
                                                         ("setup", "Desk as set up")]
    assert dh.read(REL, hist[-1]["commit"], **kw) == v1
    dh.restore(REL, hist[-1]["commit"], "kaushal", **kw)
    assert (kw["desk"] / REL).read_text() == v1
    assert len(dh.history(REL, **kw)) == 3 and dh.read(REL, c2, **kw).endswith("A new rule.\n")


def test_snapshot_commits_outside_edits_and_ignores_run_outputs(tmp_path):
    kw = _desk(tmp_path)
    first = dh.snapshot(**kw)
    (kw["desk"] / "stages/04_code/output/coding.json").write_text("{}")
    (kw["desk"] / "inbox/new.pdf").write_bytes(b"%PDF")
    assert dh.snapshot(**kw) == first  # outputs and the inbox are not versions of the desk
    (kw["desk"] / "_shared/coding_rules.md").write_text("edited in vim\n")
    second = dh.snapshot(**kw)
    assert second != first
    assert dh.history("_shared/coding_rules.md", **kw)[0]["author"] == "outside the app"
