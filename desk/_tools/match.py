"""03_match: python _tools/match.py <invoice.json> <out_dir>  (run from the workspace root)"""
import json
import sys
from pathlib import Path

from apdesk.core import (
    gl_candidates,
    load_json,
    load_records,
    match,
    read_frontmatter,
    validate_invoice,
    write_check,
)

inv_path, out = Path(sys.argv[1]), Path(sys.argv[2])
out.mkdir(parents=True, exist_ok=True)
inv, err = load_json(inv_path)
errors = [err] if err else validate_invoice(inv)
if errors:
    sys.exit(write_check(out, errors))
records = load_records(Path("_shared"))
policy = read_frontmatter(Path("_shared/ap_policy.md"))
(out / "exceptions.json").write_text(json.dumps(match(inv, records, policy), indent=1) + "\n")
(out / "gl_candidates.json").write_text(json.dumps(gl_candidates(inv, records), indent=1) + "\n")
sys.exit(write_check(out, []))
