"""05_memo check: python _tools/check_memo.py <memo.md>  (run from the workspace root)"""
import re
import sys
from pathlib import Path

from apdesk.core import load_json, recommendation, write_check

path = Path(sys.argv[1])
exc, err = load_json(Path("stages/03_match/output/exceptions.json"))
first = path.read_text().strip().splitlines()[0] if path.exists() and path.read_text().strip() else ""
m = re.fullmatch(r"Recommendation:\s*(APPROVE|HOLD|REJECT)", first.strip("*# "))
if err:
    errors = [err]
elif not m:
    errors = [f"first line is not a recommendation: {first[:60]!r}"]
else:
    want = recommendation(exc["exceptions"])
    errors = [] if m.group(1) == want else [f"recommends {m.group(1)} but the exceptions call for {want}"]
sys.exit(write_check(path.parent, errors))
