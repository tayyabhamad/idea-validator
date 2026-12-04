"""The registry: versions and content hashes of prompt, rubric and config files."""

from __future__ import annotations

import hashlib
from pathlib import Path

import httpx
from iv_agentops.config import registry_dirs
from iv_agentops.registry import scan, version_of
from iv_agentops.service import OpsService

from ivcommon.settings import settings

PROMPT = b"## system\nYou name niches.\n## user\n{{terms}}\n"
RUBRIC = b"dimension: risk\nversion: 1\nanchors: {0: bad, 5: good}\n"
CONFIG = b"# rules\nengine_version: m11@v1\nweights_version: w1\n"


def write(root: Path, relative: str, content: bytes) -> Path:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    return path


def tree(tmp_path: Path) -> dict[str, Path]:
    write(tmp_path, "prompts/analyst/niche_namer@v1.md", PROMPT)
    write(tmp_path, "prompts/analyst/niche_namer@v2.md", PROMPT + b"Be brief.\n")
    write(tmp_path, "rubrics/risk@v1.yaml", RUBRIC)
    write(tmp_path, "config/verdict.yaml", CONFIG)
    write(tmp_path, "config/analyst.yaml", b"seed: 42\nother_version: x9\nanalyst_version: a1\n")
    write(tmp_path, "config/notes.txt", b"no version here\n")
    return {"prompt": tmp_path / "prompts", "rubric": tmp_path / "rubrics", "config": tmp_path / "config"}


def test_every_file_is_listed_with_its_version_and_sha256(tmp_path: Path) -> None:
    entries = scan(tree(tmp_path))

    assert [(entry["kind"], entry["path"], entry["name"], entry["version"]) for entry in entries] == [
        ("config", "analyst.yaml", "analyst", "a1"),  # the file's own `<name>_version` field wins over another one
        ("config", "notes.txt", "notes", ""),
        ("config", "verdict.yaml", "verdict", "m11@v1"),  # the first version field
        ("prompt", "analyst/niche_namer@v1.md", "analyst/niche_namer", "v1"),  # from the file name
        ("prompt", "analyst/niche_namer@v2.md", "analyst/niche_namer", "v2"),
        ("rubric", "risk@v1.yaml", "risk", "v1"),  # the file name wins over the `version` field
    ]
    hashes = {entry["path"]: entry["sha256"] for entry in entries}
    assert hashes["analyst/niche_namer@v1.md"] == hashlib.sha256(PROMPT).hexdigest()
    assert hashes["risk@v1.yaml"] == hashlib.sha256(RUBRIC).hexdigest()
    assert hashes["verdict.yaml"] == hashlib.sha256(CONFIG).hexdigest()
    assert hashes["analyst/niche_namer@v1.md"] != hashes["analyst/niche_namer@v2.md"]
    assert next(entry["bytes"] for entry in entries if entry["path"] == "risk@v1.yaml") == len(RUBRIC)


def test_a_changed_file_changes_its_hash_and_nothing_else(tmp_path: Path) -> None:
    dirs = tree(tmp_path)
    before = {entry["path"]: entry["sha256"] for entry in scan(dirs)}

    write(tmp_path, "rubrics/risk@v1.yaml", RUBRIC + b"# edited\n")
    after = {entry["path"]: entry["sha256"] for entry in scan(dirs)}

    assert [path for path in before if before[path] != after[path]] == ["risk@v1.yaml"]
    assert after["risk@v1.yaml"] == hashlib.sha256(RUBRIC + b"# edited\n").hexdigest()


def test_hidden_entries_of_a_mounted_configmap_are_skipped(tmp_path: Path) -> None:
    dirs = tree(tmp_path)
    write(tmp_path, "config/..data/verdict.yaml", CONFIG)
    write(tmp_path, "config/..2026_12_04_06_00_00.123/verdict.yaml", CONFIG)
    write(tmp_path, "config/.hidden", b"x")

    assert [entry["path"] for entry in scan(dirs) if entry["kind"] == "config"] == [
        "analyst.yaml", "notes.txt", "verdict.yaml",
    ]


def test_version_of_reads_a_yaml_field_only_from_yaml(tmp_path: Path) -> None:
    assert version_of(Path("score@v1.2.md"), b"") == ("score", "v1.2")
    assert version_of(Path("kb.yaml"), b"version: 3\n") == ("kb", "3")
    assert version_of(Path("kb.yaml"), b"- just\n- a list\n") == ("kb", "")
    assert version_of(Path("kb.yaml"), b"key: [unclosed\n") == ("kb", "")
    assert version_of(Path("readme.md"), b"version: 3\n") == ("readme", "")


def test_the_repository_registry_holds_the_real_files() -> None:
    dirs = registry_dirs()
    entries = {(entry["kind"], entry["path"]): entry for entry in scan(dirs)}

    assert set(dirs) == {"prompt", "rubric", "config"}
    questions = entries["prompt", "orchestrator/questions@v1.md"]
    assert questions["version"] == "v1"
    assert questions["sha256"] == hashlib.sha256((dirs["prompt"] / "orchestrator/questions@v1.md").read_bytes()).hexdigest()
    assert entries["rubric", "risk@v1.yaml"]["version"] == "v1"
    assert entries["config", "agentops.yaml"]["version"] == "o1"
    assert entries["config", "analyst.yaml"]["version"] == "a1"
    assert all(len(entry["sha256"]) == 64 for entry in entries.values())


async def test_registry_endpoint(client: httpx.AsyncClient, ops: OpsService, tmp_path: Path) -> None:
    ops.dirs = tree(tmp_path)

    body = (await client.get("/registry")).json()

    assert body["counts"] == {"config": 3, "prompt": 2, "rubric": 1}
    assert (body["rubrics_version"], body["prompts_version"]) == (settings.rubrics_version, settings.prompts_version)
    assert {"kind": "rubric", "path": "risk@v1.yaml", "name": "risk", "version": "v1",
            "sha256": hashlib.sha256(RUBRIC).hexdigest(), "bytes": len(RUBRIC)} in body["files"]
