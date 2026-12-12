"""Puts the icon files into template.html and writes pictures.html (one file, loads nothing from the internet)."""
import re, pathlib
here = pathlib.Path(__file__).parent
out = []
for f in sorted(here.glob("icons/*/*.svg")):
    s = f.read_text()
    inner = re.sub(r"<title>.*?</title>", "", re.search(r"<svg[^>]*>(.*)</svg>", s, re.S).group(1), flags=re.S).strip()
    out.append(f'<symbol id="i-{f.stem}" viewBox="0 0 24 24">{re.sub(chr(92)+"s+", " ", inner)}</symbol>')
(here / "pictures.html").write_text((here / "template.html").read_text().replace("__SPRITE__", "".join(out)))
print(len(out), "icons")
