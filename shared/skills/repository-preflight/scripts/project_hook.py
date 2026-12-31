"""The blocks a project repository gets in its Git hooks (P25): `hooks.py project-hook <checkout> [--times-only]`.

Before a commit the brain writes the times in the repository's `brain/` folder (stamp.py, CONTRACT
§8.2) and checks that folder and its task store (`preflight.py --project`); after it, Git's index is
settled. With `--times-only` it writes the times and checks nothing, so it never refuses a commit: for
a repository whose own rules decide its checks. Each block finds the brain when it can and otherwise steps aside, so a collaborator without
a brain commits as before. Sh, because Git runs hooks with sh everywhere.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

PROJECT_MARK = "brain-project-preflight"
SETTLE_MARK = "brain-project-settle"
TIMES_MARK = "brain-project-times"
FIND = """brain="${BRAIN_ROOT:-}"
top="$(git rev-parse --show-toplevel)"
if [ -z "$brain" ]; then brain="$(dirname "$top")/brain"; fi
scripts="$brain/shared/skills/repository-preflight/scripts"
py=""
for candidate in python python3; do
  if command -v "$candidate" >/dev/null 2>&1 && "$candidate" -c "import sys; sys.exit(sys.version_info < (3, 9))" >/dev/null 2>&1; then
    py="$candidate"; break
  fi
done
"""
PROJECT_BLOCK = f"""# {PROJECT_MARK}: installed by the brain's hooks.py project-hook
{FIND}if [ -f "$brain/CONTRACT.md" ] && [ -f "$scripts/preflight.py" ] && [ -n "$py" ]; then
  if [ -f "$scripts/stamp.py" ]; then
    "$py" "$scripts/stamp.py" staged --root "$brain" --repo "$top" --folder brain ||
      echo "pre-commit: the brain could not write the times in brain/" >&2
  fi
  "$py" "$scripts/preflight.py" --root "$brain" --project "$top" || {{
    echo "pre-commit: the brain's preflight fails for this repository's brain/; fix it before committing" >&2
    exit 1
  }}
else
  echo "pre-commit: no brain found (BRAIN_ROOT, else a sibling brain/ folder) or no Python; brain checks skipped" >&2
fi
# end {PROJECT_MARK}
"""
TIMES_BLOCK = f"""# {TIMES_MARK}: installed by the brain's hooks.py project-hook --times-only
# Sets the time in the Markdown files of brain/ that this commit changes. Without the brain on this
# computer it does nothing, and it never refuses a commit.
{FIND}if [ -f "$brain/CONTRACT.md" ] && [ -f "$scripts/stamp.py" ] && [ -n "$py" ]; then
  "$py" "$scripts/stamp.py" staged --root "$brain" --repo "$top" --folder brain ||
    echo "pre-commit: the brain could not write the times in brain/" >&2
fi
# end {TIMES_MARK}
"""
SETTLE_BLOCK = f"""# {SETTLE_MARK}: installed by the brain's hooks.py project-hook
{FIND}if [ -f "$scripts/stamp.py" ] && [ -n "$py" ]; then
  "$py" "$scripts/stamp.py" settle --repo "$top" || echo "post-commit: the brain could not settle the index" >&2
fi
# end {SETTLE_MARK}
"""


def git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True, encoding="utf-8",
                          errors="replace").stdout


def has_block(target: Path, mark: str) -> bool:
    return target.is_file() and f"# {mark}: " in target.read_text(encoding="utf-8")


def put_block(target: Path, mark: str, block: str) -> bool:
    """The block in the hook file once, first after the shebang so an `exit` later in the file cannot
    skip it; an older version of it is replaced where it stands. True when the file changed."""
    text = target.read_text(encoding="utf-8") if target.is_file() else ""
    present = re.compile(rf"^# {mark}: .*?^# end {mark}\n", re.M | re.S)
    if present.search(text):
        updated = present.sub(lambda _: block, text, count=1)
    elif text.startswith("#!"):
        shebang, _sep, rest = text.partition("\n")
        updated = f"{shebang}\n{block}{rest}"
    else:
        updated = "#!/bin/sh\n" + block + text
    if updated == text:
        return False
    target.write_text(updated, encoding="utf-8", newline="\n")
    target.chmod(target.stat().st_mode | 0o111)
    return True


def project_hook(checkout: Path, times_only: bool = False) -> str:
    """Install or renew the blocks in a project repository, in the hooks folder Git uses there
    (`core.hooksPath` when set, else the repository's own). Existing hooks keep their lines. The full
    block writes the times too, so the two never stand together: the full one replaces the other."""
    if not (checkout / "brain").is_dir():
        raise SystemExit(f"project-hook: {checkout} has no brain/ folder")
    folder = git(checkout, "rev-parse", "--git-path", "hooks").strip()
    if not folder:
        raise SystemExit(f"project-hook: {checkout} is not a Git repository")
    hooks_dir = Path(folder) if Path(folder).is_absolute() else checkout / folder
    hooks_dir.mkdir(parents=True, exist_ok=True)
    before = hooks_dir / "pre-commit"
    full = has_block(before, PROJECT_MARK)
    if times_only and full:
        raise SystemExit(f"project-hook: {checkout} has the full block, which writes the times already")
    if not times_only and has_block(before, TIMES_MARK):
        put_block(before, TIMES_MARK, "")
    changed = [put_block(before, *((TIMES_MARK, TIMES_BLOCK) if times_only else (PROJECT_MARK, PROJECT_BLOCK))),
               put_block(hooks_dir / "post-commit", SETTLE_MARK, SETTLE_BLOCK)]
    return f"{'installed' if any(changed) else 'already installed'}: {hooks_dir / 'pre-commit'} and post-commit"
