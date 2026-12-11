"""04_code check: python _tools/check_accounts.py <coding.json>  (run from the workspace root)"""
import sys
from pathlib import Path

from apdesk.core import chart_accounts, check_accounts, load_json, write_check

path = Path(sys.argv[1])
coding, err = load_json(path)
inv, err2 = load_json(Path("stages/02_extract/output/invoice.json"))
errors = [e for e in (err, err2) if e]
if not errors:
    errors = check_accounts(coding, inv, chart_accounts(Path("_shared/chart_of_accounts.md")))
sys.exit(write_check(path.parent, errors))
