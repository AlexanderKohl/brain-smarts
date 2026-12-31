#!/usr/bin/env python3
"""Portable AI Brain repository preflight validator.

Validates the mechanics repository (the brain root, where CONTRACT.md lives) and, when it is
present, the owner's memory repository checked out at `<root>/memory/` (CONTRACT §3.5).
Repository-root paths beginning `/memory/` resolve into the memory checkout. A missing memory
checkout is a warning, not an error: the mechanics can be validated on their own.

`--project <repository|path>` validates one project repository instead: the Markdown in its
`brain/` (raw evidence in `brain/raw/` skipped) and its task store, every failure an error
(P24, P25). From the brain root a repository's task store is checked too, its failures warnings.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from preflight_base import (
    MEMORY_DIR, MEMORY_PREFIX, LIBRARY_DIR, LIBRARY_PREFIX, in_memory, memory_root, in_library,
    library_root, layer_of, Result, message_layer, root_path, git_ignored, is_template_path, git,
    repository_changes, is_own_repository, git_failure, TIMESTAMP_RE,
)
from preflight_references import (
    SKELETON_PARTS, REFERENCE_KEYS, heading_exists, CLOSED_PROPOSAL, removed_files,
    validate_declared_references, is_local_only, is_reference_key,
    validate_mechanics_memory_references,
)
from preflight_governance import (
    ACCEPTED_PROPOSAL_STATUSES, PROPOSAL_ROOTS, changed_paths, is_protected, validate_governance,
)
from preflight_manifest import (
    MANIFEST_NAME, VALIDATOR_PATH, manifest_paths, validate_manifest, write_manifests,
    shareable_repositories, validate_personal_data,
)
from preflight_times import validate_typed_times, validate_unfilled
from stamp import NOW, fill
from preflight_tasks import (
    project_raw, project_store, raw_store_skipper, validate_project_store, validate_task_stores,
)


REQUIRED_MARKDOWN_FIELDS = {
    "id",
    "title",
    "type",
    "schema_version",
    "contract",
    "created",
    "updated",
}
# CONTRACT §8.2: a timestamp is never later than the moment it was written. Five minutes allow
# for clocks on different machines disagreeing slightly when repositories are synced.
FUTURE_TOLERANCE = timedelta(minutes=5)
# Control characters other than tab, line feed and carriage return: what a Windows path becomes when
# a layer reads its backslashes as escapes (`\b` a backspace, `\t` a tab is allowed and not caught).
CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
LOG_HEADING_RE = re.compile(r"^## (\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:Z|[+-]\d{2}:\d{2}))", re.M)
SEMVER_RE = re.compile(r"^\d+\.\d+\.\d+$")
KEY_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_-]*):(?:\s*(.*))?$")
FOLDER_HEADING_RE = re.compile(r"^#####\s+`([^`]+?)/`\s*$", re.MULTILINE)
IGNORED_DIRS = {".git", ".claude", "node_modules", "__pycache__", ".pytest_cache"}

# The owner value mechanics files may carry (CONTRACT §3.6).
GENERIC_OWNER = "brain-owner"
# Scratch folder at the brain root, git-ignored; skipped even when Git cannot be asked.
SCRATCH_DIR = "temp"


def parse_scalar(value: str) -> Any:
    value = value.strip()
    if not value:
        return ""
    if value in {"null", "~"}:
        return None
    if value == "[]":
        return []
    if value == "{}":
        return {}
    if value.lower() == "true":
        return True
    if value.lower() == "false":
        return False
    if (
        len(value) >= 2
        and value[0] == value[-1]
        and value[0] in {'"', "'"}
    ):
        return value[1:-1]
    return value


def read_front_matter(path: Path) -> tuple[dict[str, Any], str]:
    text = path.read_text(encoding="utf-8-sig")
    lines = text.splitlines()
    if not lines or lines[0] != "---":
        raise ValueError("missing opening YAML delimiter")
    try:
        closing = lines.index("---", 1)
    except ValueError as exc:
        raise ValueError("missing closing YAML delimiter") from exc

    # Until the commit writes the time, `{{now}}` counts as it (CONTRACT §8.2).
    if NOW in text:
        now = clock().isoformat(timespec="seconds")
        lines[1:closing] = [fill(line, now, True) for line in lines[1:closing]]
    metadata: dict[str, Any] = {}
    active_list: str | None = None
    nested_metadata = False
    for line in lines[1:closing]:
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if line == "metadata:":
            nested_metadata = True
            active_list = None
            continue
        if nested_metadata and line.startswith("  "):
            nested_line = line[2:]
            if nested_line.startswith("  - ") and active_list:
                if not isinstance(metadata[active_list], list):
                    metadata[active_list] = []
                metadata[active_list].append(parse_scalar(nested_line[4:]))
                continue
            nested_match = KEY_RE.match(nested_line)
            if not nested_match:
                active_list = None
                continue
            key, raw_value = nested_match.groups()
            raw_value = raw_value or ""
            metadata[key] = parse_scalar(raw_value)
            active_list = key if raw_value == "" else None
            continue
        nested_metadata = False
        # A list item may be indented ("  - x") or not ("- x"); both are the same YAML.
        if line.startswith("  - "):
            list_item: str | None = line[4:]
        elif line.startswith("- "):
            list_item = line[2:]
        else:
            list_item = None
        if list_item is not None and active_list:
            if not isinstance(metadata[active_list], list):
                metadata[active_list] = []
            metadata[active_list].append(parse_scalar(list_item))
            continue
        match = KEY_RE.match(line)
        if not match:
            active_list = None
            continue
        key, raw_value = match.groups()
        raw_value = raw_value or ""
        metadata[key] = parse_scalar(raw_value)
        active_list = key if raw_value == "" else None
    return metadata, text


def discover_root(start: Path) -> Path:
    candidate = start.resolve()
    if candidate.is_file():
        candidate = candidate.parent
    for directory in (candidate, *candidate.parents):
        if (directory / "CONTRACT.md").is_file():
            return directory
    for directory in (candidate, *candidate.parents):
        if (directory / "OWNER.md").is_file():
            raise FileNotFoundError(
                f"CONTRACT.md was not found, but {directory} looks like a memory checkout; "
                "clone it as the memory/ folder of a mechanics checkout and validate from there"
            )
    raise FileNotFoundError("CONTRACT.md was not found at or above the supplied path")


def ignored_paths(root: Path, paths: list[Path]) -> set[Path]:
    """The paths Git ignores, each asked of the repository that holds it. Memory and library paths
    are asked of their own repositories, because the mechanics repository ignores both folders."""
    nested = {}
    for layer, folder in (("memory", memory_root(root)), ("library", library_root(root))):
        nested[layer] = folder if folder is not None and is_own_repository(folder) else None
    groups: dict[Path, list[Path]] = {}
    for path in paths:
        layer = layer_of(path, root)
        if layer == "mechanics":
            groups.setdefault(root, []).append(path)
        elif nested[layer] is not None:
            groups.setdefault(nested[layer], []).append(path)
    ignored: set[Path] = set()
    for repo, members in groups.items():
        relatives = {path.relative_to(repo).as_posix(): path for path in members}
        answer = git_ignored(repo, list(relatives))
        if answer is None:
            continue
        ignored.update(relatives[value] for value in answer if value in relatives)
    return ignored


def markdown_paths(root: Path) -> list[Path]:
    """Markdown files to validate: not raw evidence in a raw store (P24), not tool state, not the
    scratch folder and not anything else Git ignores in the repository that holds it."""
    is_raw = raw_store_skipper(root)
    candidates = []
    # Skipped folders are never entered: walking a worktree or a dependency folder only to discard
    # every file in it took a third of the run.
    for folder, subfolders, files in os.walk(root):
        top = Path(folder) == root
        subfolders[:] = [name for name in subfolders
                         if name not in IGNORED_DIRS and not (top and name == SCRATCH_DIR)]
        for name in files:
            if os.path.normcase(name).endswith(".md") and name not in IGNORED_DIRS:
                path = Path(folder, name)
                if not is_raw(path):
                    candidates.append(path)
    ignored = ignored_paths(root, candidates)
    return sorted(path for path in candidates if path not in ignored)


def clock() -> datetime:
    """Now, as the validator runs; a test replaces it."""
    return datetime.now().astimezone()


def ahead_of_clock(value: str, now: datetime) -> str | None:
    """How far a timestamp is ahead of `now`, in words, when that is beyond the tolerance."""
    try:
        stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    gap = stamp - now
    if gap <= FUTURE_TOLERANCE:
        return None
    minutes = int(gap.total_seconds() // 60)
    return f"{minutes // 60} h {minutes % 60} min" if minutes >= 60 else f"{minutes} min"


def control_character(text: str) -> str | None:
    """Where the first forbidden control character is, and how many there are, or None."""
    found = CONTROL_RE.search(text)
    if not found:
        return None
    line = text.count("\n", 0, found.start()) + 1
    count = len(CONTROL_RE.findall(text))
    more = f" ({count} in the file)" if count > 1 else ""
    return f"control character U+{ord(found.group()):04X} on line {line}{more}"


def validate_markdown(
    root: Path, paths: list[Path], result: Result, label: Any = None
) -> dict[Path, dict[str, Any]]:
    """`label` names a file in messages (default: its repository-root path); a project repository
    passes its own, and names its owner freely, so the owner tripwire is off for it."""
    records: dict[Path, dict[str, Any]] = {}
    id_locations: dict[str, list[str]] = {}
    layer_ids: dict[str, set[str]] = {"mechanics": set(), "memory": set(), "library": set()}
    # A single-repository brain keeps /tasks/ at the root and names its owner everywhere; the
    # owner tripwire applies only to the split layout.
    split_layout = label is None and (memory_root(root) is not None or not (root / "tasks").is_dir())
    now = clock()

    for path in paths:
        display = label(path) if label else root_path(path, root)
        layer = layer_of(path, root)
        result.layer_markdown_files[layer] = result.layer_markdown_files.get(layer, 0) + 1
        try:
            metadata, text = read_front_matter(path)
        except (OSError, UnicodeError, ValueError) as exc:
            result.errors.append(f"{display}: {exc}")
            continue

        records[path] = metadata
        control = control_character(text)
        if control:
            result.errors.append(f"{display}: {control} (a backslash read as an escape?)")
        missing = sorted(REQUIRED_MARKDOWN_FIELDS - metadata.keys())
        if missing:
            result.errors.append(
                f"{display}: missing required metadata: {', '.join(missing)}"
            )

        if metadata.get("contract") != "/CONTRACT.md":
            result.errors.append(f"{display}: contract must be /CONTRACT.md")

        identifier = metadata.get("id")
        if identifier:
            id_locations.setdefault(str(identifier), []).append(display)
            layer_ids[layer].add(str(identifier))

        is_template = is_template_path(path, root)
        if not is_template:
            for key in ("created", "updated"):
                value = metadata.get(key)
                if value is not None and not TIMESTAMP_RE.fullmatch(str(value)):
                    result.errors.append(
                        f"{display}: {key} must be an ISO 8601 timestamp with seconds and timezone"
                    )
                elif value is not None and (gap := ahead_of_clock(str(value), now)):
                    result.errors.append(f"{display}: {key} {value} is {gap} ahead of the clock (CONTRACT §8.2)")
            if path.name == "LOG.md":
                for found in LOG_HEADING_RE.finditer(text):
                    gap = ahead_of_clock(found.group(1), now)
                    if gap:
                        result.errors.append(
                            f"{display}: log heading {found.group(1)} is {gap} ahead of the clock (CONTRACT §8.2)")
            # CONTRACT §3.4 / §3.6: mechanics files name no owner. A cheap tripwire only;
            # it cannot find personal data in prose.
            owner = metadata.get("owner")
            if split_layout and layer != "memory" and owner not in (None, "", GENERIC_OWNER):
                result.warnings.append(
                    f"{display}: mechanics file sets owner to a value other than {GENERIC_OWNER}"
                )

        if path.name == "README.md":
            documented = set(FOLDER_HEADING_RE.findall(text))
            actual = {
                child.name
                for child in path.parent.iterdir()
                if child.is_dir()
                and child.name not in IGNORED_DIRS
                and not child.name.startswith(".")
            }
            missing_folders = sorted(actual - documented)
            if missing_folders:
                result.warnings.append(
                    f"{display}: undocumented immediate folders: {', '.join(missing_folders)}"
                )

    for identifier, locations in sorted(id_locations.items()):
        if len(locations) > 1:
            result.errors.append(
                f"duplicate id {identifier}: {', '.join(locations)}"
            )

    result.unique_ids = len(id_locations)
    result.layer_unique_ids = {layer: len(ids) for layer, ids in layer_ids.items()}
    return records


def typed_times(repo: Path, records: dict[Path, dict[str, Any]], label: Any, result: Result, top: Path) -> None:
    """CONTRACT §8.2: a typed time that is off, and a `{{now}}` no hook replaced (preflight_times.py)."""
    validate_typed_times(repo, records, label, clock(), result.errors, top)
    validate_unfilled(repo, records, label, result.errors, top)


def validate_brain_times(root: Path, records: dict[Path, dict[str, Any]], result: Result) -> None:
    for repo in (root, library_root(root), memory_root(root)):
        if repo is not None and (repo == root or is_own_repository(repo)):
            typed_times(repo, records, lambda path: root_path(path, root), result, root)


def validate_contract(
    root: Path, records: dict[Path, dict[str, Any]], result: Result
) -> None:
    contract = records.get(root / "CONTRACT.md")
    if contract is None:
        result.errors.append("/CONTRACT.md: missing or unreadable")
        return
    version = contract.get("contract_version")
    if not version or not SEMVER_RE.fullmatch(str(version)):
        result.errors.append(
            "/CONTRACT.md: contract_version must use semantic versioning, for example 0.3.0"
        )
        return
    result.contract_version = str(version)


def validate_core(root: Path, errors: list[str]) -> None:
    """CONTRACT §1 and §15: the core's parts are current and short enough to be read whole, and every
    index row says when it applies."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import core

    rules = root / "RULES.md"
    # A brain whose rule index has no `Applies when` column reads the contract whole and has no core.
    if not rules.is_file() or not (root / "CONTRACT.md").is_file() or "| Applies when |" not in rules.read_text(encoding="utf-8"):
        return
    errors.extend(core.problems(rules.read_text(encoding="utf-8")))
    try:
        parts = core.render(root)
    except ValueError as exc:
        errors.append(f"/{core.PARTS[0]}: {exc}")
        return
    errors.extend(core.size_problems(parts))
    errors.extend(core.leftovers(root, parts))
    for name, text in parts.items():
        target = root / name
        if not target.is_file() or target.read_text(encoding="utf-8").replace("\r\n", "\n") != text:
            errors.append(f"/{name}: out of date with /CONTRACT.md and /RULES.md; run core.py build")


def run(root: Path, writing: bool) -> Result:
    result = Result()
    result.memory_present = memory_root(root) is not None
    if not result.memory_present:
        result.warnings.append(
            f"{MEMORY_PREFIX} memory checkout absent; validated the mechanics repository only"
        )
    paths = markdown_paths(root)
    result.markdown_files = len(paths)
    records = validate_markdown(root, paths, result)
    validate_brain_times(root, records, result)
    validate_contract(root, records, result)
    validate_declared_references(root, records, result)
    validate_mechanics_memory_references(root, records, result)
    validate_task_stores(root, records, result)
    validate_governance(root, records, result, clock())
    validate_personal_data(root, result)
    from conflict_markers import validate_conflict_markers
    validate_conflict_markers(root, result)
    from checks_b import validate_knowledge_provenance, validate_knowledge_review_dates, validate_pointer_files
    from checks_b import validate_learning_views
    validate_pointer_files(root, result.errors)
    validate_knowledge_provenance(root, result.errors, subjects=True)
    validate_knowledge_review_dates(root, result.errors, subjects=True)
    from state import validate_knowledge_sizes
    validate_knowledge_sizes(root, result.errors)
    validate_learning_views(root, result.errors)
    from file_sizes import validate_file_sizes
    validate_file_sizes(root, result.errors)
    validate_core(root, result.errors)
    from state import validate_state_sizes
    validate_state_sizes(root, result.errors)
    validate_manifest(root, result, writing)
    if writing:
        write_manifests(root, result)
    return result


def project_markdown_paths(checkout: Path) -> list[Path]:
    """The Markdown of a project repository's brain/: not brain/raw/ evidence (P24), not tool
    state, not anything the repository's Git ignores."""
    candidates = [path for path in (checkout / "brain").rglob("*.md")
                  if not any(part in IGNORED_DIRS for part in path.relative_to(checkout).parts)
                  and not project_raw(checkout, path)]
    ignored = git_ignored(checkout, [p.relative_to(checkout).as_posix() for p in candidates]) or set()
    return sorted(p for p in candidates if p.relative_to(checkout).as_posix() not in ignored)


def run_project(root: Path, target: str) -> Result:
    """`--project`: one project repository's brain/ Markdown and its task store; failures are errors."""
    result = Result()
    result.memory_present = memory_root(root) is not None
    try:
        store = project_store(root, target)
    except LookupError as exc:
        result.errors.append(str(exc))
        return result
    checkout, name = store.checkout, store.repository
    paths = project_markdown_paths(checkout)
    result.markdown_files = len(paths)

    def label(path: Path) -> str:
        return f"{name}:{path.relative_to(checkout).as_posix()}"

    records = validate_markdown(checkout, paths, result, label=label)
    typed_times(checkout, records, label, result, checkout)
    try:
        version = read_front_matter(root / "CONTRACT.md")[0].get("contract_version")
        result.contract_version = str(version) if version else None
    except (OSError, UnicodeError, ValueError):
        result.errors.append("/CONTRACT.md: missing or unreadable")
    validate_project_store(root, store, result)
    return result


# What Git tells its hooks about the repository being committed. The validator asks several
# repositories, each by its folder; with these set, Git would answer every question for that one.
HOOK_SETTINGS = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_PREFIX", "GIT_COMMON_DIR", "GIT_OBJECT_DIRECTORY")


def main() -> int:
    for name in HOOK_SETTINGS:
        os.environ.pop(name, None)
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--write-manifest", action="store_true")
    parser.add_argument("--json", action="store_true", dest="as_json")
    parser.add_argument("--layer", choices=("mechanics", "library", "memory"),
                        help="report only this repository's errors and warnings (the pre-commit hook)")
    parser.add_argument("--project", metavar="REPOSITORY|PATH",
                        help="validate one project repository's brain/ and task store instead (P25)")
    args = parser.parse_args()
    if args.project and args.write_manifest:
        print("FAIL: --write-manifest writes the brain's manifests; it does not go with --project", file=sys.stderr)
        return 1

    try:
        root = discover_root(args.root)
    except FileNotFoundError as exc:
        brain = os.environ.get("BRAIN_ROOT")
        if not (args.project and brain and (Path(brain) / "CONTRACT.md").is_file()):
            print(f"FAIL: {exc}", file=sys.stderr)
            return 1
        root = Path(brain).resolve()

    result = run_project(root, args.project) if args.project else run(root, args.write_manifest)
    if args.layer:
        # A commit is judged on its own repository: another repository's problem, or another
        # session's, never blocks it.
        result.errors = [e for e in result.errors if message_layer(e) == args.layer]
        result.warnings = [w for w in result.warnings if message_layer(w) == args.layer]
    payload = {
        "status": "pass" if result.passed else "fail",
        "root": str(root),
        "project": args.project,
        "contract_version": result.contract_version,
        "memory_present": result.memory_present,
        "markdown_files": result.markdown_files,
        "unique_ids": result.unique_ids,
        "errors": result.errors,
        "warnings": result.warnings,
    }
    if args.as_json:
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    else:
        memory_note = "memory present" if result.memory_present else "memory absent"
        print(
            f"{payload['status'].upper()}: contract {result.contract_version}; {memory_note}; "
            f"{result.markdown_files} Markdown files; {result.unique_ids} unique IDs"
        )
        for error in result.errors:
            print(f"ERROR: {error}")
        for warning in result.warnings:
            print(f"WARNING: {warning}")
    return 0 if result.passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
