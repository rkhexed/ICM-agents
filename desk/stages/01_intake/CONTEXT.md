---
type: script
---
# 01_intake - invoice PDF to text

One job: pull the text layer out of this run's invoice PDF.

## Inputs
| Source | File | Section | Why |
|---|---|---|---|
| Working (this run) | `../../inbox/invoice.pdf` | all | the invoice to turn into text |

## Process
1. Run `python _tools/intake.py inbox/invoice.pdf stages/01_intake/output/invoice.txt`

## Outputs
- `invoice.txt` -> `output/`

## Check
`intake.py` writes `check.md`: fail if the PDF has no text layer (a scanned image needs OCR, which this desk does not do yet).
