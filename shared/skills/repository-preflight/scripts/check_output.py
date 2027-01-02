"""What a failed check says, with the reason first.

    errors_first(output)   the lines to pass on: what stands before the findings, every ERROR in full,
                           and how many warnings there were
    shown_at_a_pass(output)   the warnings a commit that passes still shows

The preflight prints one `ERROR:` or `WARNING:` line per finding. A reader of a refused commit or a failed
finish needs the errors; a page of warnings below them, cut to its end, names the wrong cause. The
pre-commit hook (hooks.py) and the finish (session.py) both pass a failure on through this function.
"""

from __future__ import annotations


def errors_first(output: str) -> list[str]:
    """The lines worth passing on. A finding's further lines stay with it. Output that holds no finding
    (a crash, a refusal by another check) is returned whole."""
    before: list[str] = []
    errors: list[str] = []
    dropped: list[str] = []
    warnings, part = 0, before
    for line in output.splitlines():
        if line.startswith("ERROR:"):
            part = errors
        elif line.startswith("WARNING:"):
            part = dropped
            warnings += 1
        if line.strip():
            part.append(line)
    if warnings:
        errors.append(f"({warnings} warning{'' if warnings == 1 else 's'} not shown; preflight.py prints them)")
    return before + errors


# A commit that passes prints nothing, so a warning is read only by whoever runs preflight.py. These kinds
# are about the commit being made and are shown with it (CONTRACT 5.2); the words are checks_b.NEW_UNVERIFIED's.
SHOWN_AT_A_PASS = ("new knowledge is marked unverified",)


def shown_at_a_pass(output: str) -> list[str]:
    """The WARNING lines of a check that passed which the pre-commit hook prints all the same."""
    return [line for line in output.splitlines()
            if line.startswith("WARNING:") and any(kind in line for kind in SHOWN_AT_A_PASS)]
