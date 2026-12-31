"""GitHub access to a team secrets repository, through gh: the administrator's invitation and the
new member's acceptance. A private repository on a person's account or an organisation's works the
same way: access is a collaborator invitation with write permission, which the enrolment needs to
commit its request. Nothing here reads or sends a secret; gh holds its own sign-in."""
from __future__ import annotations

import re
from typing import Any, Callable

import child_process

_URL = re.compile(r"^https://github\.com/([A-Za-z0-9-]+)/([A-Za-z0-9._-]+?)(?:\.git)?/?$")


class GitHubError(RuntimeError):
    """gh could not do what was asked; the message names the step, never a token."""


def _gh(*args: str) -> Any:
    return child_process.run(["gh", *args], capture_output=True)


def _out(result: Any) -> str:
    return result.stdout.decode("utf-8", "replace").strip() if isinstance(result.stdout, bytes) else str(result.stdout).strip()


def repository_of(url: str) -> str:
    """owner/name of an https://github.com/owner/name(.git) URL."""
    found = _URL.match(url.strip())
    if not found:
        raise GitHubError(f"{url} is not a GitHub repository address (https://github.com/owner/name)")
    return f"{found.group(1)}/{found.group(2)}"


def login(gh: Callable[..., Any] = _gh) -> str:
    result = gh("api", "user", "--jq", ".login")
    name = _out(result) if result.returncode == 0 else ""
    if not name:
        raise GitHubError("GitHub sign-in through gh is needed first: run gh auth login")
    return name


def state(repository: str, gh: Callable[..., Any] = _gh) -> str:
    """"missing", "empty" (no commit yet) or "used"."""
    result = gh("repo", "view", repository, "--json", "isEmpty", "--jq", ".isEmpty")
    if result.returncode != 0:
        return "missing"
    return "empty" if _out(result) == "true" else "used"


def _error(result: Any) -> str:
    raw = result.stderr if getattr(result, "stderr", None) else b""
    text = raw.decode("utf-8", "replace") if isinstance(raw, bytes) else str(raw)
    return " ".join(text.split())[:300]


def invite(repository: str, member: str, gh: Callable[..., Any] = _gh, permission: str = "push") -> None:
    """Invite member (write permission, or "pull" for read only, as brain-team-relay's members are);
    nothing changes when they are a collaborator already. A repository on a person's account cannot
    give read only (GitHub answers 422), so there "pull" becomes write: the relay still takes only
    relay.json commits an administrator signed."""
    if permission not in ("push", "pull"):
        raise GitHubError("a team repository is shared for writing (push) or reading (pull) only")
    if permission == "pull":
        owner = gh("api", f"repos/{repository}", "--jq", ".owner.type")
        if owner.returncode == 0 and _out(owner) == "User":
            permission = "push"
    result = gh("api", "-X", "PUT", f"repos/{repository}/collaborators/{member}", "-f", f"permission={permission}")
    if result.returncode != 0:
        detail = _error(result)
        raise GitHubError(f"gh could not invite {member} to {repository}"
                          + (f": GitHub said: {detail}" if detail else
                             ": check the GitHub username, and that this account administers the repository"))


def can_write(repository: str, gh: Callable[..., Any] = _gh) -> bool:
    result = gh("api", f"repos/{repository}", "--jq", ".permissions.push")
    return result.returncode == 0 and _out(result) == "true"


def pending(repository: str, gh: Callable[..., Any] = _gh) -> list[str]:
    """Logins with an invitation to repository that they have not accepted yet, sorted."""
    result = gh("api", f"repos/{repository}/invitations", "--jq", ".[].invitee.login")
    if result.returncode != 0:
        raise GitHubError(f"gh could not list the invitations to {repository}")
    return sorted({line.strip() for line in _out(result).splitlines() if line.strip()}, key=str.lower)


def has_access(repository: str, member: str, gh: Callable[..., Any] = _gh) -> bool:
    """Whether member is a collaborator of repository already, or has an open invitation to it."""
    if gh("api", f"repos/{repository}/collaborators/{member}").returncode == 0:  # 204; 404 when they are none
        return True
    return member.casefold() in {name.casefold() for name in pending(repository, gh)}


def withdraw(repository: str, member: str, gh: Callable[..., Any] = _gh) -> None:
    """Take member's access to repository back: their open invitations, then the collaboration. Nothing when there is none."""
    listed = gh("api", f"repos/{repository}/invitations", "--jq", ".[] | [.id, .invitee.login] | @tsv")
    if listed.returncode != 0:
        raise GitHubError(f"gh could not list the invitations to {repository}")
    for line in _out(listed).splitlines():
        number, _tab, name = line.partition("\t")
        if name.strip().casefold() == member.casefold() and number.isdigit() \
                and gh("api", "-X", "DELETE", f"repos/{repository}/invitations/{number}").returncode != 0:
            raise GitHubError(f"gh could not withdraw the invitation to {repository}")
    if gh("api", f"repos/{repository}/collaborators/{member}").returncode == 0 \
            and gh("api", "-X", "DELETE", f"repos/{repository}/collaborators/{member}").returncode != 0:
        raise GitHubError(f"gh could not remove {member} from {repository}")


def can_read(repository: str, gh: Callable[..., Any] = _gh) -> bool:
    result = gh("api", f"repos/{repository}", "--jq", ".permissions.pull")
    return result.returncode == 0 and _out(result) == "true"


def accept(repository: str, gh: Callable[..., Any] = _gh) -> bool:
    """Accept a pending invitation to repository; False when none is pending."""
    listed = gh("api", "user/repository_invitations", "--jq", ".[] | [.id, .repository.full_name] | @tsv")
    if listed.returncode != 0:
        raise GitHubError("gh could not list this account's repository invitations")
    for line in _out(listed).splitlines():
        number, _tab, name = line.partition("\t")
        if name.lower() == repository.lower() and number.isdigit():
            if gh("api", "-X", "PATCH", f"user/repository_invitations/{number}").returncode != 0:
                raise GitHubError(f"gh could not accept the invitation to {repository}")
            return True
    return False
