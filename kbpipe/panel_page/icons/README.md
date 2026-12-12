# Panel icons

Only icons the page uses are here. `panel.py` turns every `.svg` into a `<symbol id="i-<name>">` at import; the file name is the id.
A test fails if a file is not used or a reference does not resolve.

- `ui/`: Lucide 1.91.0, ISC licence, https://github.com/lucide-icons/lucide. `alert.svg` and `eye.svg` are hand-made in the same style (same attributes) from the inline symbols of the previous page; they are not from the Lucide download.
- `brand/`: Simple Icons 16.40.0, https://github.com/simple-icons/simple-icons. The marks remain their owners' trademarks and only show what a step uses or which maker a car is from.
- Toyota and MG have no mark here: their published terms restrict reuse, so a letter badge ("MG", "T") and the name are shown.
- GitHub: black or white only, unmodified, beside the pull request link. GitHub's page also asks for permission for uses outside its listed ones.
- Mahindra and Tata list brand pages, but no readable rules were found there. Check by hand before the panel is made public.
- Downloaded 2026-12-12 (copied from `knowledge_base/reports/kbpipe/panel_v4_pictures/icons`); nothing is fetched at run time.
