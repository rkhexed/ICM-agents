"""02_extract check: python _tools/validate_invoice.py <invoice.json>"""
import sys
from pathlib import Path

from apdesk.core import load_json, validate_invoice, write_check

path = Path(sys.argv[1])
inv, err = load_json(path)
sys.exit(write_check(path.parent, [err] if err else validate_invoice(inv)))
