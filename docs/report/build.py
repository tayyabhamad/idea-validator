"""Build the project report: docs/report/report.md -> out/report.html -> out/report.pdf.

    .venv/Scripts/python docs/report/build.py            # the report with the screenshots
    .venv/Scripts/python docs/report/build.py --check    # also fail when the body is over 10 pages

The Markdown is turned into one HTML page (package `markdown`, see requirements.txt here) and
printed to PDF by a Chromium browser in headless mode (Edge or Chrome, whichever is installed).
Nothing is fetched from the network: the style sheet is in this file and the images are local.

The body ends at the heading "Screenshots". The brief limits the body to 10 pages and does not
count the screenshots, so `--check` prints the body alone and counts its pages.

`team.local.md` (not committed) is put on the cover when it exists: names and roll numbers stay
out of the repository.

A line `[[include: a.md or b.md]]` is replaced by the first of the listed files that exists (paths
from the repository root), or by nothing. The report uses it for the two results that need hand
work first: the tables appear in the PDF as soon as their result files are written.
"""

from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
from pathlib import Path

import markdown

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
OUT = HERE / "out"
SOURCE = HERE / "report.md"
TEAM = HERE / "team.local.md"
BODY_END = "## Screenshots"
MAX_BODY_PAGES = 10
INCLUDE = re.compile(r"^\[\[include:\s*(.+?)\s*\]\]\s*$", re.M)

BROWSERS = (
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    "/usr/bin/chromium",
    "/usr/bin/chromium-browser",
    "/usr/bin/google-chrome",
)

STYLE = """
@page { size: A4; margin: 16mm 16mm 17mm 16mm; }
* { box-sizing: border-box; }
html { font-family: "Segoe UI", "Helvetica Neue", Arial, sans-serif; font-size: 9.6pt; line-height: 1.38; color: #1b1f24; }
body { margin: 0; }
h1 { font-size: 20pt; margin: 0 0 2pt; letter-spacing: -0.2pt; }
h2 { font-size: 13pt; margin: 14pt 0 5pt; padding-bottom: 2pt; border-bottom: 1px solid #c9d1d9; break-after: avoid; }
h3 { font-size: 10.6pt; margin: 9pt 0 3pt; break-after: avoid; }
p { margin: 0 0 5pt; }
ul, ol { margin: 0 0 5pt; padding-left: 16pt; }
li { margin: 0 0 1.5pt; }
code { font-family: Consolas, "Cascadia Mono", monospace; font-size: 8.6pt; background: #f2f4f7; padding: 0 2pt; border-radius: 2pt; }
pre { background: #f2f4f7; padding: 6pt 8pt; border-radius: 3pt; font-size: 8.2pt; line-height: 1.3; white-space: pre-wrap; break-inside: avoid; }
pre code { background: none; padding: 0; }
table { border-collapse: collapse; width: 100%; margin: 4pt 0 7pt; font-size: 8.8pt; break-inside: avoid; }
th, td { border: 1px solid #c9d1d9; padding: 2.5pt 5pt; text-align: left; vertical-align: top; }
th { background: #eef1f5; font-weight: 600; }
td.num, th.num { text-align: right; font-variant-numeric: tabular-nums; }
.cover { margin: 0 0 8pt; padding: 0 0 6pt; border-bottom: 2px solid #1b1f24; }
.cover .sub { color: #4b5563; font-size: 10pt; }
.team { margin-top: 4pt; font-size: 9.4pt; }
.note { color: #4b5563; font-size: 8.8pt; }
figure { margin: 6pt 0 8pt; break-inside: avoid; }
figure img, figure svg { max-width: 100%; height: auto; display: block; margin: 0 auto; }
figcaption { font-size: 8.6pt; color: #4b5563; margin-top: 3pt; text-align: center; }
.shots { break-before: page; }
.shot { break-inside: avoid; margin: 0 0 6pt; }
.shot img { max-width: 100%; max-height: 106mm; border: 1px solid #c9d1d9; display: block; margin: 0 auto; }
.shot p { font-size: 8.8pt; color: #374151; margin: 3pt 0 0; text-align: center; }
.shot.tall img { max-height: 232mm; }  /* a long page (verdict card, dashboard): one per page */
"""

PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>{title}</title><style>{style}</style></head>
<body>{body}</body></html>
"""


def render(text: str) -> str:
    """Markdown to an HTML fragment. Raw HTML in the source (figures, SVG) is kept."""
    return markdown.markdown(text, extensions=["tables", "fenced_code", "attr_list", "md_in_html", "sane_lists"])


def with_includes(text: str) -> str:
    """Replace every include line by the first of its files that exists."""

    def first_existing(match: re.Match[str]) -> str:
        for name in match.group(1).split(" or "):
            path = ROOT / name.strip()
            if path.is_file():
                return path.read_text(encoding="utf-8").strip()
        return ""

    return INCLUDE.sub(first_existing, text)


def split_body(text: str) -> tuple[str, str]:
    """The body (counted against the page limit) and the screenshots part after it."""
    index = text.find(f"\n{BODY_END}")
    if index < 0:
        return text, ""
    return text[:index], text[index:]


def with_team(text: str) -> str:
    """Put the uncommitted team block on the cover, where the source has the marker for it."""
    team = render(TEAM.read_text(encoding="utf-8")) if TEAM.is_file() else ""
    return text.replace("<!-- team -->", f'<div class="team">{team}</div>' if team else "")


def write_html(text: str, target: Path) -> None:
    body, shots = split_body(with_team(text))
    html = render(body)
    if shots:
        html += f'<section class="shots">{render(shots)}</section>'
    title = next((line[2:].strip() for line in text.splitlines() if line.startswith("# ")), "Report")
    target.write_text(PAGE.format(title=title, style=STYLE, body=html), encoding="utf-8")


def find_browser() -> str:
    for candidate in BROWSERS:
        if Path(candidate).is_file():
            return candidate
    for name in ("msedge", "chrome", "chromium"):
        found = shutil.which(name)
        if found:
            return found
    raise SystemExit("no Edge or Chrome found: open out/report.html in a browser and print it to PDF")


def print_pdf(html: Path, pdf: Path) -> None:
    command = [find_browser(), "--headless=new", "--disable-gpu", "--no-pdf-header-footer", f"--print-to-pdf={pdf}", html.as_uri()]
    done = subprocess.run(command, capture_output=True, text=True, timeout=180, check=False)
    if not pdf.is_file():
        raise SystemExit(f"the browser wrote no PDF:\n{done.stderr[-800:]}")


def page_count(pdf: Path) -> int:
    """Pages of a PDF, read from its page objects (enough for a file this browser wrote)."""
    return len(re.findall(rb"/Type\s*/Page\b", pdf.read_bytes()))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help=f"fail when the body is longer than {MAX_BODY_PAGES} pages")
    args = parser.parse_args()

    text = with_includes(SOURCE.read_text(encoding="utf-8"))
    OUT.mkdir(exist_ok=True)
    for name in ("img", "screenshots"):  # the page refers to its pictures by relative path
        if (HERE / name).is_dir():
            shutil.copytree(HERE / name, OUT / name, dirs_exist_ok=True)

    write_html(text, OUT / "report.html")
    print_pdf(OUT / "report.html", OUT / "report.pdf")
    print(f"{OUT / 'report.pdf'}: {page_count(OUT / 'report.pdf')} pages in all")

    body, _ = split_body(text)
    write_html(body, OUT / "body.html")
    print_pdf(OUT / "body.html", OUT / "body.pdf")
    pages = page_count(OUT / "body.pdf")
    print(f"body without screenshots: {pages} pages (limit {MAX_BODY_PAGES})")
    if args.check and pages > MAX_BODY_PAGES:
        print("the body is too long", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
