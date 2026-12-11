"""01_intake: python _tools/intake.py <invoice.pdf> <out.txt>"""
import sys
from pathlib import Path

from apdesk.core import pdf_to_text, write_check

pdf, out = Path(sys.argv[1]), Path(sys.argv[2])
out.parent.mkdir(parents=True, exist_ok=True)
text = pdf_to_text(pdf) if pdf.exists() else ""
out.write_text(text + "\n")
sys.exit(write_check(out.parent, [] if text else [f"no text extracted from {pdf}"]))
