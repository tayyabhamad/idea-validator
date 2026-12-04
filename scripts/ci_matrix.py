#!/usr/bin/env python3
"""Print the job matrices of .github/workflows/pr-checks.yml, read from the repository itself.

Usage:
    python scripts/ci_matrix.py                    print the two matrices (for people)
    python scripts/ci_matrix.py --github-output    also write them to the file named in $GITHUB_OUTPUT

Outputs:
    images   every row of scripts/services.txt: {"name", "dockerfile", "context"}
             The workflow builds and scans each one. A row whose Dockerfile does not exist yet is
             still listed, so its build fails instead of being silently left out.
    unit     every Python module folder (services/*, jobs/*, libs/*) that has tests:
             {"name", "path", "requirements"}; "requirements" is "" when the folder has no
             requirements.txt.

A Python service without tests is reported as a warning (an annotation on the workflow run).
Standard library only.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SERVICES_FILE = ROOT / "scripts" / "services.txt"
MODULE_PARENTS = ("libs", "services", "jobs")


def read_services() -> list[dict[str, str]]:
    rows = []
    for line in SERVICES_FILE.read_text(encoding="utf-8").splitlines():
        fields = line.split("#", 1)[0].split()
        if len(fields) >= 4:
            rows.append({"name": fields[0], "kind": fields[1], "dockerfile": fields[2], "context": fields[3]})
    return rows


def image_matrix(rows: list[dict[str, str]]) -> list[dict[str, str]]:
    return [{"name": row["name"], "dockerfile": row["dockerfile"], "context": row["context"]} for row in rows]


def unit_matrix() -> tuple[list[dict[str, str]], list[str]]:
    """Folders with tests, and the Python module folders that have none."""
    matrix: list[dict[str, str]] = []
    untested: list[str] = []
    for parent in MODULE_PARENTS:
        base = ROOT / parent
        if not base.is_dir():
            continue
        for folder in sorted(path for path in base.iterdir() if path.is_dir()):
            relative = folder.relative_to(ROOT).as_posix()
            has_tests = any((folder / "tests").glob("test_*.py"))
            requirements = folder / "requirements.txt"
            if has_tests:
                matrix.append(
                    {
                        "name": folder.name,
                        "path": relative,
                        "requirements": f"{relative}/requirements.txt" if requirements.is_file() else "",
                    }
                )
            elif requirements.is_file():
                untested.append(relative)
    return matrix, untested


def main() -> int:
    rows = read_services()
    if not rows:
        print(f"::error::no rows in {SERVICES_FILE.relative_to(ROOT).as_posix()}")
        return 1
    images = image_matrix(rows)
    unit, untested = unit_matrix()

    for row in rows:
        if not (ROOT / row["dockerfile"]).is_file():
            print(f"::warning::{row['dockerfile']} does not exist yet: the image build of '{row['name']}' will fail")
    for folder in untested:
        print(f"::warning::{folder} has a requirements.txt but no tests/test_*.py")
    if not unit:
        print("::error::no folder with tests was found")
        return 1

    outputs = {"images": json.dumps(images, separators=(",", ":")), "unit": json.dumps(unit, separators=(",", ":"))}
    print(f"images ({len(images)}): {', '.join(item['name'] for item in images)}")
    print(f"unit   ({len(unit)}): {', '.join(item['path'] for item in unit)}")

    if "--github-output" in sys.argv[1:]:
        target = os.environ.get("GITHUB_OUTPUT")
        if not target:
            print("::error::GITHUB_OUTPUT is not set")
            return 1
        with open(target, "a", encoding="utf-8") as handle:
            for key, value in outputs.items():
                handle.write(f"{key}={value}\n")
    else:
        for key, value in outputs.items():
            print(f"{key}={value}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
