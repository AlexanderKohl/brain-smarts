"""Text that delegation.py new-packet writes into a packet body: the Check level paragraph and the
worker instructions. Moved out of delegation.py to keep that file under 800 lines; the functions
read only their arguments. Standard library only.
"""

from __future__ import annotations

CHECK_LEVEL_TEXT = {
    "none": "`none`: this packet changes no code.",
    "small": "`small`: run only the project's affected-tests command (`SMART-RULE-0049`).",
    "ordinary": "`ordinary`: run only the project's affected-tests command (`SMART-RULE-0049`); "
                "the conductor arranges the review.",
    "whole-build": "`whole-build`: run only the project's affected-tests command (`SMART-RULE-0049`); "
                   "the conductor arranges the review and runs the full suite.",
}


def project_root_sentence(fields: dict) -> str:
    """The fixed sentence of card C4, with a trailing space, when the packet holds project_root; else ""."""
    value = fields.get("project_root")
    if not value:
        return ""
    return (f"Paths that begin with `{value}` are absolute and are used as written; only the other paths "
            "that begin with `/` are relative to the brain root. ")


def worker_instructions(fields: dict, result_ref: str) -> str:
    if fields["writes"] == "none":
        bootstrap = ("This packet allows no durable writes, so the scoped bootstrap tier applies: "
                     "read only the context files listed above.")
        write_rule = "Do not modify any file in this repository outside the run folder (writes: none)."
    elif fields["writes"] == "paths":
        bootstrap = "This packet allows writes, so complete the full bootstrap before changing anything."
        write_rule = ("Modify only these paths: " + ", ".join(f"`{p}`" for p in fields["write_paths"])
                      + ". Nothing else outside the run folder.")
    else:
        bootstrap = "This packet allows writes, so complete the full bootstrap before changing anything."
        write_rule = ("Work only in an isolated worktree or branch. Do not touch the shared worktree "
                      "outside the run folder.")
    external = {
        "none": "do not use any credential, vault entry, external API, email or browser session.",
        "read": ("read-only access only, no side effects; record source system, retrieval time and "
                 "scope for every retrieved fact (CONTRACT section 10.4)."),
        "write": (f"side effects only against the owner-confirmed target `{fields['external_target']}`; "
                  "nothing else."),
    }[fields["external"]]
    lines = [
        f"1. Bootstrap: read `/CONTRACT.md` section 1. {bootstrap}",
        f"2. {write_rule}" + (" " + project_root_sentence(fields).rstrip() if fields.get("project_root") else ""),
        ("3. Do not commit, stage or push, in your worktree or anywhere else; leave your changes "
         "uncommitted there and give the commit message in your result. Never touch the shared "
         "worktree. The conductor commits and merges (`SMART-RULE-0024`, `SMART-RULE-0014`)."
         if fields["writes"] == "worktree" else
         "3. Do not commit, stage or push. The conductor owns Git (`SMART-RULE-0014`)."),
        f"4. External systems and credentials: {external}",
        "5. Do not delegate further. Depth is one.",
        f"6. Stay within about {fields['max_tool_calls']} tool calls and {fields['max_output_words']} "
        "words of result body.",
        f"7. Write your report into `{result_ref}` (the skeleton already exists): fill every section, "
        "set `status` to `completed`, `failed` or `blocked`, set `host` and `model` to what actually "
        "ran (write `unknown` rather than guessing), and list every changed path and artifact.",
        "8. If the packet or its card leaves something undecided, write your result with status question "
        "(numbered questions, each with Proposed answer:) and wait to be resumed; a decision only the owner "
        "can take (a target, a tenant, a permission) is status blocked with the question. Never guess.",
        "9. Separate what you verified from what you assumed. Record what you ruled out and the "
        "evidence. Never include secrets, tokens or credentials.",
    ]
    level = fields.get("check_level") or "none"
    if level != "none":
        lines.append(
            f"10. Check level: `{level}` (`SMART-RULE-0024`). Test with the project's affected-tests "
            "command only (`SMART-RULE-0049`), never the full suite; the full suite is the conductor's. "
            + (f"Run exactly `{fields['test_command']}` (the Check level section); where it reports that the "
               "full suite is needed, report that and do not run it. " if fields.get("test_command") else "")
            + "Keep `check_level` in your result as it is. If your change turns out bigger than this "
            "level – more lines than it allows, or a new path for a secret, a permission or an outside "
            "write – finish it, check it at this level, and write the reason in `level_raise`; the "
            "conductor decides.")
    if fields.get("card"):
        lines.append(f"11. The card is frozen: build what it says at hash {fields.get('card_hash')}; when it "
                     "leaves something undecided, use status question (item 8), never a silent choice.")
    return "\n".join(lines)
