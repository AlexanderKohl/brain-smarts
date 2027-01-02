"""Development cards for delegate-work: the frozen specification a build packet points at.

A development card is written by a design worker from `templates/card.template.md`, checked
mechanically by `check-card`, checked on paper by another model and recorded by `paper-check`.
`new-packet --card` names it by path and hash (`prepare`); `validate-result` refuses a result
whose card or tests-first result changed afterwards (`frozen_errors`) and checks the Definition
of Done (`validate_dod`) and the grammar of `question` results (`validate_questions`); `answer`
records the conductor's answers to a worker's questions.

This module imports `delegation` at module top, as results.py does; delegation.py imports this
module only inside functions, and this module imports `results` only inside `prepare`.
Standard library only. Cards live under /temp/delegation/cards/ and are instrumentation.
"""

from __future__ import annotations

import hashlib
import os
import re
from pathlib import Path

from delegation import (parse_front_matter, render_front_matter, sections, has_content, template_body, resolve,
                        root_path, within, run_dir, load, now_stamp, discover_root, RUNS_SUBDIR,
                        SKILL_PATH)
from packet_text import card_slug, no_paper_check, read_inline_risks

CARDS_SUBDIR = Path("temp") / "delegation" / "cards"
REQUIRED_CARD_SECTIONS = ["Intent", "Surface", "Contract", "Examples", "Unhappy paths", "Sequences and state",
                          "Screen states", "Tests", "Out of scope", "Slices", "Risk", "Open questions",
                          "Housekeeping"]
RISK_AREAS = {"stored-data", "logins-permissions", "money", "credentials", "personal-data"}
CARD_LEVELS = {"ordinary", "whole-build"}
CARD_ROLES = {"build", "test-writer"}
MAX_ROUNDS = 2

FRONT_MATTER_RE = re.compile(r"\A---\r?\n(.*?)\r?\n---\r?\n?", re.DOTALL)
EXAMPLE_RE = re.compile(r"^### E(\d+) \((happy|unhappy), (read|write|command|none)\)\s*$")
STEP_RE = re.compile(r"^(Given|When|Then)\b")
TEST_ID_RE = re.compile(r"^T(\d+)\b")
CELL_SPLIT_RE = re.compile(r"(?<!\\)\|")
NUMBERED_RE = re.compile(r"^\s*(\d+)\.\s+\S")
DOD_LINE_RE = re.compile(r"^- ([A-Z]\d+) (.+)$")
DOD_TICK_RE = re.compile(r"^\s*- \[(.)\] ([A-Z]\d+)\b")
TESTS_FIRST_RE = re.compile(r"^(RUN-[A-Za-z0-9-]+)/(W\d\d)$")
ANSWER_RE = re.compile(r"^(\d+)=(.*)$", re.DOTALL)
PROJECT_ROOT_RE = re.compile(r'^(?:[A-Za-z]:)?/(?:[^"\'`$&|;<>\n\\]*[^"\'`$&|;<>\n\\/])?$')
K31_FORM = ("project_root {} is not in the accepted form: an absolute folder with forward slashes and no trailing "
            "slash, C:/code/widget-shop on Windows or /srv/code/widget-shop on Linux, without \" ' ` $ & "
            "| ; < > or a newline")
PROPOSED_RE = re.compile(r"Proposed answer:[*_ \t]*[^\s*_]")  # text after it on the same line, past bold marks
DOD_SECTIONS = {"build": "Build", "test-writer": "Test-writer"}
PAPER_FIELDS = ("paper_at", "paper_model", "paper_verdict", "paper_result", "paper_hash")
UNKNOWN_MODELS = {"", "unknown", "inherit"}
PAPER_BRIEF = ["Intent", "Surface", "Contract", "Examples", "Unhappy paths", "Sequences and state",
               "Screen states", "Tests", "Slices", "Risk", "Open questions"]
REVIEW_BRIEF = ["Contract", "Examples", "Unhappy paths", "Tests", "Slices"]
PAPER_CLOSING = ("If this card is built exactly as written, what fails? Answer with numbered findings; each names "
                 "the card section and line it concerns, what fails, and the example that would catch it. Say "
                 "\"none\" with what you checked when nothing fails. You are a different model from the one that "
                 "wrote the card (design_model: {model}).")
REVIEW_CLOSING = ("Review the diff against this list: for each example, say where the code does it or does not; "
                  "for each test, that it exists and proves its example; for each Definition of Done item, whether "
                  "the evidence in the result is true of the diff. Numbered findings; \"none\" with what you checked "
                  "when nothing is wrong.")


# ---------------------------------------------------------------- hashes and files


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _normalise(text: str) -> str:
    return text.replace("\r\n", "\n").rstrip()


def _flat(value) -> str:
    """A front-matter value as one header string: a missing value is the empty string."""
    if value is None:
        return ""
    if isinstance(value, list):
        return ",".join(str(item) for item in value)
    return str(value)


def _risks(fields: dict) -> list[str]:
    value = fields.get("risk_areas")
    if value is None:
        return []
    if isinstance(value, list):
        return [str(item) for item in value]
    return [str(value)] if str(value).strip() else []


def project_root(fields: dict) -> str | None:
    """The card's project_root stripped (C3), or None when it is absent, null or blank: the brain root."""
    text = _flat(fields.get("project_root")).strip()
    return None if text in ("", "null") else text


def spec_hash(fields: dict, body: str) -> str:
    """SHA-256 (16 hex digits) over the steering fields (project_root only when set, C5) and the body (X1)."""
    header = (f"check_level={_flat(fields.get('check_level'))}\n"
              f"examples_first={_flat(fields.get('examples_first'))}\n"
              f"risk_areas={','.join(sorted(_risks(fields)))}\n"
              f"design_model={_flat(fields.get('design_model'))}\n")
    value = project_root(fields)
    if value is not None:
        header += f"project_root={value}\n"
    return _digest(header + _normalise(body))


def file_hash(path: Path) -> str:
    """The same digest over the whole decoded file, front matter included."""
    return _digest(_normalise(Path(path).read_bytes().decode("utf-8", errors="replace")))


def split_front_matter(raw: str) -> tuple[dict, str]:
    match = FRONT_MATTER_RE.match(raw)
    if not match:
        return {}, raw
    fields, _ = parse_front_matter("---\n" + match.group(1) + "\n---\n")
    read_inline_risks(fields, match.group(1))
    return fields, raw[match.end():]


def _display(path: Path) -> str:
    """A repository-root path when a CONTRACT.md lies above the file, else the absolute path."""
    path = Path(path).resolve()
    for parent in path.parents:
        if (parent / "CONTRACT.md").exists():
            return root_path(path, parent)
    return path.as_posix()


def _atomic_write(path: Path, data: bytes) -> None:
    """Write a sibling <name>.tmp and replace the target with it; a failure leaves the target whole (X8)."""
    tmp = path.with_name(path.name + ".tmp")
    try:
        tmp.write_bytes(data)
        os.replace(tmp, path)
    except OSError as exc:
        try:
            if tmp.exists():
                tmp.unlink()
        except OSError:
            pass
        raise SystemExit(f"error: cannot write {_display(path)}: {exc}")


def rewrite_front_matter(path: Path, stamp: str, **changes) -> None:
    """Change front-matter fields; the body bytes (blank lines, trailing whitespace, CRLF) stay as they are."""
    raw = path.read_bytes().decode("utf-8")
    fields, body_raw = split_front_matter(raw)
    fields.update(changes)
    fields["updated"] = stamp
    _atomic_write(path, (render_front_matter(fields) + body_raw).encode("utf-8"))


def append_body(path: Path, text: str) -> None:
    data = path.read_bytes()
    if not data.endswith(b"\n"):
        data += b"\n"
    _atomic_write(path, data + text.encode("utf-8"))


def card_sections(body: str) -> dict[str, str]:
    """`sections` for a card: a '## ' line inside a ``` fence is content, not a heading.

    A card's Contract may quote a template or a Markdown file whole (this card's C5 and C7 do);
    `delegation.sections` would take the quoted headings for the card's own.
    """
    masked: list[str] = []
    fenced = False
    for line in body.splitlines():
        if line.lstrip().startswith("```"):
            fenced = not fenced
        masked.append("\0" + line if fenced and line.startswith("## ") else line)
    return {name: text.replace("\0", "") for name, text in sections("\n".join(masked)).items()}


def _read_text(path: Path) -> str:
    """The file decoded as UTF-8, or a worded refusal rather than a traceback."""
    try:
        return Path(path).read_bytes().decode("utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise SystemExit(f"error: cannot read {_display(path)}: {exc}")


def _load(path: Path) -> tuple[dict, str]:
    return parse_front_matter(_read_text(path).replace("\r\n", "\n"))


def _template_path(root: Path, name: str) -> Path:
    path = root / SKILL_PATH.lstrip("/") / "templates" / name
    if not path.is_file():
        raise SystemExit(f"error: templates/{name} is missing; the skill is incomplete")
    return path


def _card_template_body(root: Path) -> str:
    _template_path(root, "card.template.md")
    _, body = split_front_matter(template_body(root, "card.template.md"))
    return body


# ---------------------------------------------------------------- reading and checking cards


def load_card(root: Path, ref: str) -> tuple[dict, str, Path]:
    path = resolve(root, ref)
    if not path.exists():
        raise SystemExit(f"error: card {ref} does not exist")
    try:
        root_path(path, root)
    except ValueError:
        raise SystemExit(f"error: card {ref} lies outside the repository root; copy it under "
                         "/temp/delegation/cards/ first")
    try:
        raw = path.read_bytes().decode("utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise SystemExit(f"error: card {ref} cannot be read: {exc}")
    fields, body = split_front_matter(raw)
    if not fields:
        raise SystemExit(f"error: card {ref} has no front matter")
    if fields.get("type") != "development_card":
        raise SystemExit(f"error: card {ref} is not a development_card (type {fields.get('type') or 'none'})")
    return fields, body, path


def parse_examples(body: str) -> list[dict]:
    """Each '### E<n> (<happy|unhappy>, <kind>)' heading of ## Examples and which step lines follow it."""
    examples: list[dict] = []
    current = None
    for line in card_sections(body).get("Examples", "").splitlines():
        match = EXAMPLE_RE.match(line.strip())
        if match:
            current = {"id": int(match.group(1)), "path": match.group(2), "kind": match.group(3),
                       "given": False, "when": False, "then": False}
            examples.append(current)
            continue
        if line.startswith("#"):
            current = None
            continue
        step = STEP_RE.match(line.strip())
        if current is not None and step:
            current[step.group(1).lower()] = True
    return examples


def parse_tests(body: str) -> list[dict]:
    """Rows '| T<n> ... | E.. | <fails without> |' of ## Tests."""
    tests: list[dict] = []
    for line in card_sections(body).get("Tests", "").splitlines():
        line = line.strip()
        if not line.startswith("|"):
            continue
        cells = [cell.strip() for cell in CELL_SPLIT_RE.split(line)[1:]]
        if cells and cells[-1] == "":
            cells = cells[:-1]
        if not cells:
            continue
        match = TEST_ID_RE.match(cells[0])
        if not match:
            continue
        proves = [int(n) for n in re.findall(r"\bE(\d+)\b", cells[1])] if len(cells) > 1 else []
        tests.append({"id": int(match.group(1)), "name": cells[0], "proves": proves,
                      "fails_without": cells[2] if len(cells) > 2 else ""})
    return tests


def _numbered(text: str) -> list[tuple[int, str]]:
    """Numbered items 'N. ...' with every line up to the next numbered item."""
    items: list[tuple[int, list[str]]] = []
    for line in text.splitlines():
        if NUMBERED_RE.match(line):
            items.append((int(line.strip().split(".", 1)[0]), [line]))
        elif items:
            items[-1][1].append(line)
    return [(number, "\n".join(lines)) for number, lines in items]


def check(root: Path, card_path) -> list[str]:
    """Every check-card finding (K01-K32) for the card; an empty list means it passes."""
    fields, body, _ = load_card(root, str(card_path))
    defaults = card_sections(_card_template_body(root))
    found = card_sections(body)
    errors: list[str] = []
    for name in REQUIRED_CARD_SECTIONS:
        if name not in found:
            errors.append(f"missing section '## {name}'")
        elif not has_content(found[name], defaults.get(name, "")):
            errors.append(f"section '## {name}' is empty, holds only the template's text, or says none without "
                          "a reason")
    if fields.get("check_level") not in CARD_LEVELS:
        errors.append("check_level must be ordinary or whole-build (small and none need no card), not "
                      f"{_flat(fields.get('check_level')) or 'none'}")
    risks = _risks(fields)
    for risk in risks:
        if risk not in RISK_AREAS:
            errors.append(f"risk_areas holds {risk}, not one of {', '.join(sorted(RISK_AREAS))}")
    first = fields.get("examples_first")
    if risks and first != "true":
        errors.append("risk areas named but examples_first is not true")
    if first not in ("true", "false"):
        errors.append(f"examples_first must be true or false, not {_flat(first) or 'none'}")

    examples = parse_examples(body)
    if not examples:
        errors.append("no examples found: each is '### E<n> (<happy|unhappy>, <read|write|command|none>)' with "
                      "Given, When and Then lines")
    for example in examples:
        for step in ("Given", "When", "Then"):
            if not example[step.lower()]:
                errors.append(f"example E{example['id']} lacks a {step} line")
    if examples and [e["id"] for e in examples] != list(range(1, len(examples) + 1)):
        errors.append(f"example ids are not E1..E{len(examples)} in order")
    kinds: list[str] = []
    for example in examples:
        if example["kind"] not in kinds:
            kinds.append(example["kind"])
    for kind in kinds:
        if not any(e["kind"] == kind and e["path"] == "unhappy" for e in examples):
            errors.append(f"input kind {kind} has examples but no unhappy one")

    tests = parse_tests(body)
    if not tests:
        errors.append("Tests has no rows '| T<n> | E.. | ... |'")
    ids = {e["id"] for e in examples}
    proved: set[int] = set()
    for test in tests:
        for k in test["proves"]:
            proved.add(k)
            if k not in ids:
                errors.append(f"test T{test['id']} proves E{k}, which is not an example")
        if not has_content(test["fails_without"]):
            errors.append(f"test T{test['id']} has an empty 'Fails without'")
    for example in examples:
        if example["id"] not in proved:
            errors.append(f"example E{example['id']} is proved by no test")
    for number, block in _numbered(found.get("Open questions", "")):
        if "Recommended:" not in block:
            errors.append(f"open question {number} has no 'Recommended:'")
    import slices  # late, like waves: the slice checks K16-K30 (slices.py imports nothing from the skill)
    return errors + slices.check_slices(fields, body) + _root_findings(root, fields, body, slices)  # K31, K32 last


def _root_findings(root: Path, fields: dict, body: str, slices) -> list[str]:
    """C3: the first K31 form that applies, else K32 per missing `reads` path (`writes`, `tests` never checked)."""
    value = project_root(fields)
    if value is None:
        return []
    if PROJECT_ROOT_RE.fullmatch(value) is None or not Path(value).is_absolute():
        return [K31_FORM.format(value)]
    if not Path(value).is_dir():
        return [f"project_root {value} does not exist or is not a folder"]
    if within(Path(value).resolve(), Path(root).resolve()):
        return [f"project_root {value} lies inside the brain root; leave the field out for brain paths"]
    return [f"slice S{s['id']} reads {path}, which does not exist under project_root {value}"
            for s in slices.parse_slices(body) for path in s["reads"]
            if not Path(slices.under_root(value, path)).exists()]


# ---------------------------------------------------------------- new-packet hook (C4)


def _tests_first(root: Path, ref: str, card_id, card_path: str, checked: str) -> dict:
    match = TESTS_FIRST_RE.match(ref)
    runs = (root / RUNS_SUBDIR).resolve()
    if not match or not within((root / RUNS_SUBDIR / match.group(1)).resolve(), runs):
        raise SystemExit("error: --tests-first must be RUN/PACKET, for example RUN-20260915-080000/W01")
    other = run_dir(root, match.group(1))
    short = match.group(2)
    packet_path = other / f"{short}.md"
    head = f"error: --tests-first {ref} is not a test-writer packet for card {card_id} at hash {checked}"
    if not packet_path.is_file():
        raise SystemExit(f"{head} (no such packet)")
    packet, _ = _load(packet_path)
    if packet.get("card_role") != "test-writer":
        raise SystemExit(f"{head} (card_role {packet.get('card_role')})")
    if packet.get("card") != card_path:
        raise SystemExit(f"{head} (card {packet.get('card')})")
    if packet.get("card_hash") != checked:
        raise SystemExit(f"{head} (card_hash {packet.get('card_hash')})")
    import results  # late: results imports delegation, which imports this module late (C2)
    result_path = other / f"{short}.result.md"
    if result_path.is_file():
        _read_text(result_path)  # an unreadable result is refused in words before validate_one reads it
    errors = results.validate_one(root, other, short)
    if errors:
        raise SystemExit(f"error: --tests-first {ref}: its result does not pass validation ({errors[0]})")
    result, _ = _load(result_path)
    if result.get("status") != "completed":
        raise SystemExit(f"error: --tests-first {ref}: its result does not pass validation "
                         f"(status {result.get('status')})")
    outside = [changed for changed in result.get("changed_paths") or []
               if not within(resolve(root, changed).resolve(), other.resolve())]
    if not outside:
        raise SystemExit(f"error: --tests-first {ref}: no changed path outside the run folder")
    allowed = [resolve(root, scope).resolve() for scope in packet.get("write_paths") or []]
    for changed in outside:
        if not any(within(resolve(root, changed).resolve(), scope) for scope in allowed):
            raise SystemExit(f"error: --tests-first {ref}: changed path {changed} lies outside that packet's "
                             "write paths")
    return {"tests_first": root_path(result_path, root), "tests_first_hash": file_hash(result_path)}


def prepare(root: Path, run: Path, args, stamp: str) -> dict:
    """Check the card flags of new-packet and return the packet fields they add. Reads only."""
    card_ref = getattr(args, "card", None)
    role = getattr(args, "card_role", None)
    no_card = getattr(args, "no_card", None)
    tests_first = getattr(args, "tests_first", None)
    level = args.check_level
    if (tests_first is not None or role is not None) and not card_ref:
        raise SystemExit("error: --tests-first and --card-role need --card")
    if no_card is not None and not no_card.strip():
        raise SystemExit("error: --no-card needs a reason in words")
    role = role or "build"
    if role not in CARD_ROLES:
        raise SystemExit("error: --card-role must be build or test-writer")
    if level in CARD_LEVELS and not card_ref and no_card is None:
        raise SystemExit(f"error: check level {level} needs a card: --card PATH that passed check-card and "
                         "paper-check, or --no-card REASON (none and small need no card)")
    if no_card is not None and (card_ref or level not in CARD_LEVELS):
        raise SystemExit("error: --no-card is only for ordinary or whole-build without --card")
    if no_card is not None:
        return {"no_card_reason": no_card.strip()}
    if not card_ref:
        return {}
    if level not in CARD_LEVELS:
        raise SystemExit(f"error: a card is for check level ordinary or whole-build; {level} takes no --card")
    fields, body, path = load_card(root, card_ref)
    card_id = fields.get("id")
    card_path = root_path(path, root)
    checked = fields.get("checked_hash")
    if not checked:
        raise SystemExit(f"error: card {card_id} has not passed check-card")
    now = spec_hash(fields, body)
    if checked != now:
        raise SystemExit(f"error: card {card_id} changed since check-card (hash {checked} vs {now}): run "
                         "check-card and paper-check again")
    papered = fields.get("paper_verdict") == "pass" and fields.get("paper_hash") == checked
    unchecked = "" if fields.get("paper_hash") == checked else (getattr(args, "no_paper_check", None) or "").strip()
    if not papered and not unchecked:
        raise SystemExit(f"error: card {card_id} has not passed paper-check "
                         f"(verdict {fields.get('paper_verdict') or 'none'})")
    examples_first = fields.get("examples_first") == "true"
    if tests_first is not None and (role == "test-writer" or not examples_first):
        raise SystemExit("error: --tests-first is only for a build packet from an examples-first card")
    if role == "build" and examples_first and tests_first is None:
        raise SystemExit(f"error: card {card_id} is examples-first: a build packet needs --tests-first "
                         "RUN/PACKET naming its test-writer packet")
    extra = _tests_first(root, tests_first, card_id, card_path, checked) if tests_first is not None else {}
    return {"card": card_path, "card_hash": checked, "card_role": role, **extra,
            **({"no_paper_check_reason": unchecked} if unchecked else {})}


def refs_first(args) -> list[str]:
    refs = list(getattr(args, "context", None) or [])
    card = getattr(args, "card", None)
    if not card:
        return refs
    return [card] + [ref for ref in refs if ref != card]


def check_level_text(card_fields: dict) -> str:
    """Paragraphs appended to the packet's Check level section, after the test-command block."""
    if card_fields.get("card"):
        text = (f"\n\nCard: {card_fields['card']} (hash {card_fields.get('card_hash')}), role "
                f"{card_fields.get('card_role')}. The card's Contract, Examples and Unhappy paths are the "
                "specification. Answer every Definition of Done item in your result.")
        if card_fields.get("tests_first"):
            text += (f"\n\nTests first: the failing tests are in {card_fields['tests_first']} (hash "
                     f"{card_fields.get('tests_first_hash')}); your result shows them passing.")
        return text + no_paper_check(card_fields)
    if card_fields.get("no_card_reason"):
        return f"\n\nNo card: {card_fields['no_card_reason']} (conductor's decision)."
    return ""


# ---------------------------------------------------------------- Definition of Done and questions


def dod_items(root: Path, role: str) -> list[tuple[str, str]]:
    if role not in DOD_SECTIONS:
        raise SystemExit("error: --card-role must be build or test-writer")
    _template_path(root, "definition-of-done.md")
    text = sections(template_body(root, "definition-of-done.md")).get(DOD_SECTIONS[role], "")
    return [(m.group(1), m.group(2)) for m in (DOD_LINE_RE.match(line.strip()) for line in text.splitlines()) if m]


def dod_section(root: Path, role: str) -> str:
    items = "".join(f"- [ ] {ident} {text}\n  Evidence:\n" for ident, text in dod_items(root, role))
    return "\n## Definition of Done\n\n" + items


def validate_dod(root: Path, role: str, text: str, has_tests_first: bool) -> list[str]:
    """V04-V08 and V13 over the role's items; the caller applies it to completed results only."""
    found = sections(text)
    if "Definition of Done" not in found:
        return ["missing section '## Definition of Done'"]
    entries: dict[str, list] = {}
    current = None
    for line in found["Definition of Done"].splitlines():
        match = DOD_TICK_RE.match(line)
        if match:
            current = match.group(2)
            entries[current] = [match.group(1), None]
            continue
        stripped = line.strip()
        if current is not None and stripped.startswith("Evidence:") and entries[current][1] is None:
            entries[current][1] = stripped[len("Evidence:"):].strip()
    errors: list[str] = []
    for ident, _ in dod_items(root, role):
        if ident not in entries:
            errors.append(f"{ident} is missing from the Definition of Done")
            continue
        mark, evidence = entries[ident][0], entries[ident][1] or ""
        if mark == "-":
            if ident != "D2" or role != "build" or has_tests_first:
                errors.append(f"{ident} cannot be marked not applicable")
            elif not evidence.lower().startswith("not applicable"):
                errors.append(f"{ident} is marked [-] but its evidence does not start with 'not applicable'")
        elif mark.lower() != "x":
            errors.append(f"{ident} is not ticked ([x] or [-])")
        elif not evidence:
            errors.append(f"{ident} has no evidence")
    return errors


def validate_questions(text: str) -> list[str]:
    """V01-V03 over the Open questions section of a result with status question."""
    items = _numbered(text)
    if not items:
        return ["question result has no numbered question under Open questions"]
    errors: list[str] = []
    if [number for number, _ in items] != list(range(1, len(items) + 1)):
        errors.append(f"question numbers are not 1..{len(items)}")
    for number, block in items:
        # Anywhere in the question's own text: its own line or inside the paragraph, with text after it.
        if not PROPOSED_RE.search(block):
            errors.append(f"question {number} has no 'Proposed answer:' line")
    return errors


def frozen_errors(root: Path, packet: dict) -> list[str]:
    """V09-V12: the card and the tests-first result must be as they were when the packet was written."""
    errors: list[str] = []
    for key, recorded, missing, changed, digest in (
            ("card", "card_hash", "card {} is missing", "card changed after the packet was written",
             lambda path: spec_hash(*split_front_matter(path.read_bytes().decode("utf-8", errors="replace")))),
            ("tests_first", "tests_first_hash", "tests_first result {} is missing",
             "test-writer result changed after the packet was written", file_hash)):
        ref = packet.get(key)
        if not ref:
            continue
        path = resolve(root, ref)
        if not path.is_file():
            errors.append(missing.format(ref))
            continue
        try:
            now = digest(path)
        except OSError as exc:  # a file that exists but cannot be read is reported, never a traceback
            errors.append(f"{ref} cannot be read: {exc}")
            continue
        if now != packet.get(recorded):
            errors.append(f"{changed} (hash {packet.get(recorded)} vs {now})")
    return errors


# ---------------------------------------------------------------- commands


def cmd_new_card(args) -> int:
    root = discover_root(args.root)
    stamp = now_stamp(args.now)
    run = run_dir(root, args.run)
    template = _template_path(root, "card.template.md")
    parent = args.parent
    if parent is None:
        parent = _load(run / "RUN.md")[0].get("parent")
    card_id = "CARD-" + stamp[:19].replace("-", "").replace(":", "").replace("T", "-") + "-" + card_slug(args.title)
    path = root / CARDS_SUBDIR / f"{card_id}.md"
    try:
        display = root_path(path, root)
    except ValueError:
        raise SystemExit(f"error: card {path.as_posix()} lies outside the repository root; copy it under "
                         "/temp/delegation/cards/ first")
    if path.exists():
        raise SystemExit(f"error: card {display} already exists")
    # The card's front matter is filled as values and rendered by render_front_matter, so every
    # field is quoted the way unquote reads it back; only the body takes the raw title.
    _, skeleton = split_front_matter(_read_text(template).replace("\r\n", "\n"))
    fields, body = split_front_matter(skeleton.lstrip("\n"))
    values = {"{{ID}}": card_id, "{{TITLE}}": args.title, "{{RUN}}": args.run, "{{PARENT}}": parent,
              "{{NOW}}": stamp, "{{OWNER}}": "brain-owner"}
    for key, value in fields.items():
        if isinstance(value, str) and value in values:
            fields[key] = values[value]
        elif isinstance(value, str):
            for token, raw in values.items():
                value = value.replace(token, str(raw or ""))
            fields[key] = value
    text = render_front_matter(fields) + body.replace("{{TITLE}}", args.title)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        handle = path.open("xb")
    except FileExistsError:
        raise SystemExit(f"error: card {display} already exists")
    except OSError as exc:
        raise SystemExit(f"error: cannot write {display}: {exc}")
    try:
        with handle:
            handle.write(text.encode("utf-8"))
    except OSError as exc:  # remove the half-written card so the next new-card is not refused with R06
        try:
            path.unlink()
        except OSError:
            pass
        raise SystemExit(f"error: cannot write {display}: {exc}")
    print(display)
    return 0


def cmd_check_card(args) -> int:
    root = discover_root(args.root)
    stamp = now_stamp(args.now)
    fields, body, path = load_card(root, args.card)
    findings = check(root, args.card)
    if findings:
        for finding in findings:
            print(f"ERROR {finding}")
        print(f"FAIL: {len(findings)} error(s)")
        return 1
    digest = spec_hash(fields, body)
    changes: dict = {"checked_at": stamp, "checked_hash": digest}
    paper = fields.get("paper_hash")
    if paper and paper != digest:
        print(f"WARN paper check cleared: the card changed since {fields.get('paper_at')}")
        changes.update({name: None for name in PAPER_FIELDS})
        changes["status"] = "checked"
    elif not paper:
        changes["status"] = "checked"
    rewrite_front_matter(path, stamp, **changes)
    import slices  # late, as in check
    print(slices.waves_line(slices.parse_slices(body)))
    print(f"PASS: card {fields.get('id')} complete (hash {digest})")
    return 0


def cmd_paper_check(args) -> int:
    root = discover_root(args.root)
    stamp = now_stamp(args.now)
    fields, body, path = load_card(root, args.card)
    card_id = fields.get("id")
    checked = fields.get("checked_hash")
    if not checked:
        raise SystemExit(f"error: card {card_id} has not passed check-card")
    now = spec_hash(fields, body)
    if checked != now:
        raise SystemExit(f"error: card {card_id} changed since check-card (hash {checked} vs {now}): run "
                         "check-card and paper-check again")
    design = _flat(fields.get("design_model"))
    if args.model == design:
        raise SystemExit(f"error: the paper check needs a model other than the card's design_model {design} "
                         "(SMART-RULE-0016)")
    result = resolve(root, args.result)
    if not result.is_file():
        raise SystemExit(f"error: --result names no file: {args.result}")
    if design.strip() in UNKNOWN_MODELS:
        print("WARN design_model is unknown; the reviewer's independence is not checked")
    try:
        result_ref = root_path(result, root)
    except ValueError:
        result_ref = result.resolve().as_posix()
    rewrite_front_matter(path, stamp, paper_at=stamp, paper_model=args.model, paper_verdict=args.verdict,
                         paper_result=result_ref, paper_hash=checked,
                         status="paper-checked" if args.verdict == "pass" else "checked")
    if args.verdict == "pass":
        print(f"PASS: card {card_id} paper-checked by {args.model}")
    else:
        print(f"RECORDED: card {card_id} failed its paper check ({result_ref})")
    return 0


def cmd_card_brief(args) -> int:
    root = discover_root(args.root)
    fields, body, _ = load_card(root, args.card)
    found = card_sections(body)
    value = project_root(fields)  # C6: the root line, only when the card sets one
    lines = [f"# {fields.get('title')} ({fields.get('id')}, hash {spec_hash(fields, body)})",
             *([f"project_root: {value}"] if value is not None else []), ""]
    for name in PAPER_BRIEF if args.for_ == "paper" else REVIEW_BRIEF:
        lines += [f"## {name}", "", found.get(name, ""), ""]
    if args.for_ == "paper":
        lines.append(PAPER_CLOSING.format(model=_flat(fields.get("design_model")) or "unknown"))
    else:
        lines += ["## Definition of Done", "", *[f"- {i} {t}" for i, t in dod_items(root, "build")], ""]
        lines.append(REVIEW_CLOSING)
    print("\n".join(lines))
    return 0


def cmd_answer(args) -> int:
    root = discover_root(args.root)
    stamp = now_stamp(args.now)
    run = run_dir(root, args.run)
    short = args.packet
    packet_path, result_path = run / f"{short}.md", run / f"{short}.result.md"
    if not packet_path.is_file() or not result_path.is_file():
        raise SystemExit(f"error: {short} has no packet or result file in {args.run}")
    result, body = split_front_matter(_read_text(result_path))
    packet_raw = _read_text(packet_path)  # both files are read before anything is written
    if result.get("status") != "question":
        raise SystemExit(f"error: {short} asks nothing (status {result.get('status')})")
    text = sections(body).get("Open questions", "")
    faults = validate_questions(text)
    if faults:
        raise SystemExit(f"error: {faults[0]}")
    numbers = [number for number, _ in _numbered(text)]
    parsed: list[tuple[int, str]] = []
    for value in args.answer or []:
        match = ANSWER_RE.match(value.strip())
        if not match or not match.group(2).strip():
            raise SystemExit("error: --answer must be N=TEXT with N a question number and TEXT not blank: "
                             f"{value}")
        parsed.append((int(match.group(1)), match.group(2).strip()))
    answers: dict[int, str] = {}
    for number, answer in parsed:
        if number in answers:
            raise SystemExit(f"error: question {number} is answered twice")
        answers[number] = answer
    for number in answers:
        if number not in numbers:
            raise SystemExit(f"error: no question {number}")
    for number in numbers:
        if number not in answers:
            raise SystemExit(f"error: question {number} has no answer; answer every question or rewrite the packet")
    raw_rounds = result.get("rounds")
    if raw_rounds is None or raw_rounds == [] or str(raw_rounds).strip() == "":
        rounds = 0
    elif str(raw_rounds).strip().isdigit():
        rounds = int(str(raw_rounds).strip())
    else:
        raise SystemExit(f"error: {short} result has an invalid rounds value {raw_rounds}")
    override = (getattr(args, "owner_override", None) or "").strip()
    if rounds >= MAX_ROUNDS and not override:
        raise SystemExit(f"error: {short} has had {MAX_ROUNDS} rounds of questions; what is still open goes to "
                         "the owner, or the packet is rewritten (--owner-override REASON continues)")
    k = rounds + 1
    _, packet_body = split_front_matter(packet_raw)
    heading = "" if any(line.strip() == "## Answers" for line in packet_body.splitlines()) else "\n## Answers\n"
    append_body(packet_path, heading + f"\nRound {k}, {stamp}:\n\n"
                + "".join(f"{number}. {answers[number]}\n" for number in sorted(answers)))
    rewrite_front_matter(packet_path, stamp)
    changes: dict = {"status": "pending", "rounds": k}
    if override:
        changes["owner_override"] = override
    rewrite_front_matter(result_path, stamp, **changes)
    print(f"Your result at {root_path(result_path, root)} asked {len(numbers)} question(s); the answers are in "
          f"{root_path(packet_path, root)} under ## Answers. Continue the packet with them, decide nothing the "
          "answers settle differently, and overwrite the result file when done.")
    return 0


def add_parsers(sub) -> None:
    """Register new-card, check-card, paper-check, card-brief, answer and next-wave on delegation.py's subparsers."""
    p = sub.add_parser("new-card")
    p.add_argument("--title", required=True)
    p.add_argument("--run", required=True)
    p.add_argument("--parent", help="task or run id; RUN.md's parent when left out")
    p.set_defaults(func=cmd_new_card)

    p = sub.add_parser("check-card")
    p.add_argument("--card", required=True)
    p.set_defaults(func=cmd_check_card)

    p = sub.add_parser("paper-check")
    p.add_argument("--card", required=True)
    p.add_argument("--model", required=True, help="the reviewer's model; not the card's design_model")
    p.add_argument("--verdict", required=True, choices=["pass", "fail"])
    p.add_argument("--result", required=True, help="the reviewer's result file")
    p.set_defaults(func=cmd_paper_check)

    p = sub.add_parser("card-brief")
    p.add_argument("--card", required=True)
    p.add_argument("--for", dest="for_", required=True, choices=["paper", "review"])
    p.set_defaults(func=cmd_card_brief)

    p = sub.add_parser("answer")
    p.add_argument("--run", required=True)
    p.add_argument("--packet", required=True)
    p.add_argument("--answer", action="append", required=True, metavar="N=TEXT")
    p.add_argument("--owner-override", help="continue past two rounds of questions; recorded on the result")
    p.set_defaults(func=cmd_answer)
    import waves  # late: waves imports this module and delegation at its top, as this module imports delegation
    waves.add_parsers(sub)
