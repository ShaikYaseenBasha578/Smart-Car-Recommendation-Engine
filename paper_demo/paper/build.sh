#!/bin/bash
# Build carrec_demo_paper.pdf: numbers -> LaTeX (tectonic reruns as needed) -> digit check -> page report.
set -euo pipefail
cd "$(dirname "$0")"
PY=../../.venv/bin/python
$PY make_numbers.py
/opt/homebrew/bin/tectonic -X compile --keep-logs main.tex 2>&1 | tee tectonic_build.log
cp main.pdf carrec_demo_paper.pdf
$PY check_digits.py main.tex
$PY - <<'P'
from pypdf import PdfReader
r = PdfReader("carrec_demo_paper.pdf")
print("pages:", len(r.pages))
hit = next((i for i, p in enumerate(r.pages, 1)
            if any(l.strip().upper() == "REFERENCES" for l in (p.extract_text() or "").splitlines())), None)
print("References heading starts on page:", hit)
P
