"""Turn the output of a command into a PNG that looks like a terminal window, for the report.

    .venv/Scripts/python docs/report/termshot.py <text file> <png file> --title "kubectl get pods"

The text is shown as it was printed (ANSI colour codes are removed). The picture is drawn by a
Chromium browser in headless mode (Edge or Chrome), the same one docs/report/build.py uses, so
nothing is installed for it. The height follows the number of lines.
"""

from __future__ import annotations

import argparse
import html
import re
import subprocess
import tempfile
from pathlib import Path

from build import find_browser

ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
LINE_PX = 17
CHROME_PX = 64  # title bar and padding

PAGE = """<!doctype html><html><head><meta charset="utf-8"><style>
html, body {{ margin: 0; background: #ffffff; }}
.win {{ margin: 8px; border-radius: 8px; overflow: hidden; border: 1px solid #30363d; background: #0d1117; }}
.bar {{ height: 26px; background: #161b22; display: flex; align-items: center; gap: 7px; padding: 0 10px;
        font: 12px "Segoe UI", sans-serif; color: #8b949e; }}
.dot {{ width: 11px; height: 11px; border-radius: 50%; }}
.title {{ margin-left: 8px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
pre {{ margin: 0; padding: 10px 14px 12px; font: 12.5px/{line}px Consolas, "Cascadia Mono", monospace;
       color: #e6edf3; white-space: pre; }}
.p {{ color: #7ee787; }}
</style></head><body><div class="win"><div class="bar">
<span class="dot" style="background:#ff5f57"></span><span class="dot" style="background:#febc2e"></span>
<span class="dot" style="background:#28c840"></span><span class="title">{title}</span></div>
<pre>{text}</pre></div></body></html>"""


def render(text: str, title: str, width: int) -> tuple[str, int, int]:
    lines = ANSI.sub("", text).expandtabs(8).rstrip("\n").splitlines()
    escaped = []
    for line in lines:
        safe = html.escape(line)
        if line.startswith("$ "):  # the command itself, in the prompt colour
            safe = f'<span class="p">{safe}</span>'
        escaped.append(safe)
    return PAGE.format(title=html.escape(title), text="\n".join(escaped), line=LINE_PX), len(lines), width


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("text_file")
    parser.add_argument("png_file")
    parser.add_argument("--title", default="terminal")
    parser.add_argument("--width", type=int, help="pixels (default: fits the longest line)")
    args = parser.parse_args()

    text = Path(args.text_file).read_text(encoding="utf-8", errors="replace")
    longest = max((len(line) for line in ANSI.sub("", text).expandtabs(8).splitlines()), default=40)
    page, lines, width = render(text, args.title, args.width or max(560, min(1400, int(longest * 7.05) + 60)))
    height = CHROME_PX + lines * LINE_PX
    with tempfile.TemporaryDirectory() as folder:
        source = Path(folder) / "shot.html"
        source.write_text(page, encoding="utf-8")
        target = Path(args.png_file).resolve()
        target.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            [find_browser(), "--headless=new", "--disable-gpu", "--hide-scrollbars", f"--window-size={width},{height}",
             f"--screenshot={target}", source.as_uri()],
            capture_output=True, timeout=120, check=False,
        )
    if not target.is_file():
        raise SystemExit("the browser wrote no picture")
    print(f"{target} ({lines} lines)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
