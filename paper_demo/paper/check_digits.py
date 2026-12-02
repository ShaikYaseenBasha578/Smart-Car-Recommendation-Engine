#!/usr/bin/env python3
"""Fail if main.tex body text contains a digit sequence outside the allow-list.

Stripped before checking: comments; \\cite/\\ref/\\label/\\input/\\includegraphics/\\bibliography... arguments;
\\begin{..}[opts] option brackets; length expressions (0.9\\linewidth, 3.3in, 5mm...); macro names;
regions between '% digits-ok-begin' and '% digits-ok-end' (the relaxation-cost table, whose values are
quoted from services/recsys/relax.py and checked by hand); the argument of \\q{...} (quoted query text); \\url{...}; the phrase '95th percentile'.
Allowed after stripping: the preamble, '@5'-style metric suffixes, years 19xx/20xx, 'Figure N' / 'Table N' / 'Section N', 'demo-v1'.
"""
import re
import sys
from pathlib import Path

src = (Path(__file__).parent / (sys.argv[1] if len(sys.argv) > 1 else "main.tex")).read_text()
t = re.sub(r"(?m)^[ \t]*% digits-ok-begin.*?^[ \t]*% digits-ok-end[^\n]*$", "", src, flags=re.S | re.M)
t = re.sub(r"(?<!\\)%.*", "", t)
t = t.split("\\begin{document}", 1)[-1]  # preamble holds macro definitions (#1) and layout only
t = re.sub(r"@\d+", "", t)  # metric names such as Jaccard@5
t = re.sub(r"\\(?:cite[a-z]*|nocite|ref|autoref|label|input|includegraphics|bibliography|bibliographystyle|usepackage|"
           r"documentclass|usetikzlibrary)\s*(\[[^\]]*\])?\s*\{[^}]*\}", "", t)
t = re.sub(r"\\q\{[^{}]*\}", "", t)
t = re.sub(r"\\url\{[^}]*\}", "", t)  # URLs (video id, repository name)
t = re.sub(r"\b95th percentile\b", "", t)  # name of a statistic, not a result
t = re.sub(r"\\begin\{[^}]*\}(\[[^\]]*\])?(\{[^}]*\})?", "", t)
t = re.sub(r"[-+]?\d*\.?\d+\s*(?:\\(?:column|text|line)width|in|mm|pt|em|ex|cm)\b", "", t)
t = re.sub(r"\\[A-Za-z]+", " ", t)
t = re.sub(r"(Figure|Fig\.|Table|Section|Sec\.)[~\s]+\d+", "", t)
t = re.sub(r"demo-v1", "", t)
t = re.sub(r"\b(?:19|20)\d\d\b", "", t)
bad = [(m.group(0), t[max(0, m.start() - 30):m.end() + 30].replace("\n", " ")) for m in re.finditer(r"\d+", t)]
if bad:
    print("DIGIT CHECK FAILED: digits in body text outside allow-list:")
    for d, ctx in bad:
        print(f"  {d!r} in ...{ctx}...")
    sys.exit(1)
print("digit check: ok")
