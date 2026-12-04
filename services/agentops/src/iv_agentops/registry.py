"""The registry: every prompt, rubric and config file with its version and the SHA-256 of its content."""

from __future__ import annotations

import hashlib
import os
import re
from pathlib import Path
from typing import Any

import yaml

_NAME_VERSION = re.compile(r"^(?P<name>.+)@(?P<version>v[\w.]+)$")


def version_of(path: Path, content: bytes) -> tuple[str, str]:
    """(name, version). The version is the `@vN` part of the file name, else a version field in a YAML file."""
    match = _NAME_VERSION.match(path.stem)
    if match:
        return match["name"], match["version"]
    if path.suffix in (".yaml", ".yml"):
        try:
            data = yaml.safe_load(content.decode("utf-8"))
        except (yaml.YAMLError, UnicodeDecodeError):
            data = None
        if isinstance(data, dict):
            fields = {
                str(key): str(value) for key, value in data.items()
                if (key == "version" or str(key).endswith("_version")) and isinstance(value, str | int | float)
            }
            # `version`, then the file's own field (`analyst_version` in analyst.yaml), then the first one found
            for key in ("version", f"{path.stem}_version", *fields):
                if key in fields:
                    return path.stem, fields[key]
    return path.stem, ""


def _files(root: Path) -> list[Path]:
    """Files under `root`. Hidden entries are skipped: a mounted ConfigMap keeps its data in `..data`."""
    found: list[Path] = []
    for folder, folders, names in os.walk(root, followlinks=True):
        folders[:] = sorted(name for name in folders if not name.startswith("."))
        found.extend(Path(folder) / name for name in sorted(names) if not name.startswith("."))
    return found


def scan(dirs: dict[str, Path]) -> list[dict[str, Any]]:
    """One entry per file, sorted by kind and path. `dirs` maps a kind (prompt, rubric, config) to its folder."""
    entries: list[dict[str, Any]] = []
    for kind, root in sorted(dirs.items()):
        for path in _files(root):
            content = path.read_bytes()
            name, version = version_of(path, content)
            relative = path.relative_to(root)
            entries.append({
                "kind": kind,
                "path": relative.as_posix(),
                "name": (relative.parent / name).as_posix(),
                "version": version,
                "sha256": hashlib.sha256(content).hexdigest(),
                "bytes": len(content),
            })
    return entries
