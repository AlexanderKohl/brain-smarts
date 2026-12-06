"""The installed copy of the credential skill (design credential-admin-stage-4.md, Stage 4, Windows only).

Everything that holds or opens a key runs from an installed copy in a folder only the owner, SYSTEM and
Administrators can change (%USERPROFILE%\\.portable-ai-brain\\vault). The checkout is source only: no
code of this package runs git with the checkout as its repository or reads the checkout's .git.

  layout    where the root, config\\, data\\ (vault_data), the mirror and the clones are; the only code
            that knows; layout.json holds the pinned origin URL and the fetch refspec
  mirror    the bare mirror\\brain.git, made by git init --bare and fetched by explicit refspec with
            --no-tags --prune, GIT_NO_REPLACE_OBJECTS=1 and fetch-time fsck
  source    the offer at the mirror's refs/remotes/origin/main (version, commit, author, date, changed
            files) and the export of the skill at that commit (git archive, never a working tree)
  deps      requirements.lock (the fully resolved set with hashes) and the install of it into a
            version's site-packages by the private Python's bundled pip wheel
  pycopy    the private copy of CPython: python3XY._pth without import site, the standard library
            precompiled before its manifest is written
  manifest  MANIFEST.json: SHA-256 of every file of a folder; verify lists every difference
  switch    the one journaled step (switch.json) that makes a version current, and its rollback
  acl       the explicit, non-inherited access list of the root
  start     packet 4B: the stable entry point every process starts through
  first     packet 4B: the one-time migration from the checkout

INTERFACE is the published contract of section 7: every name and signature the other packets call.
Published by packet 4A before any other packet starts; tests/test_install_4a_unit.py fails when an
implemented signature differs from it. A packet that needs a signature changed stops and asks the
conductor; extra keyword-only parameters with defaults and extra functions are additions, not changes.
Importing this package imports nothing.
"""

INTERFACE: dict[str, str] = {
    # 4A, this package
    "acl.protect": "(path)",
    "deps.install": "(lock, dest, previous)",
    "deps.lock": "(python)",
    "layout.paths": "(root)",
    "layout.root": "(environ)",
    "manifest.verify": "(folder)",
    "manifest.write": "(folder)",
    "mirror.create": "(root, git_env)",
    "mirror.fetch": "(root, url, refspec, git_env)",
    "pycopy.copy": "(src, dest)",
    "source.export": "(offer, dest, git_env)",
    "source.offer": "(root, git_env)",
    "switch.apply": "(root, name)",
    "switch.recover": "(root)",
    "switch.rollback": "(root)",
    # 4A, scripts/admin_page/gitconfig.py
    "admin_page.gitconfig.check_clone": "(clone, git, env, bare=False)",
    "admin_page.gitconfig.write": "(runtime, tools=None, identity=None, source=None)",
    # 4B, this package (stubs only: 4B writes start.py and first.py)
    "first.main": "(argv)",
    "start.admit_tools": "(root)",
    "start.main": "(argv)",
    "start.verify": "(root)",
}

RETURNS: dict[str, str] = {
    "acl.protect": "None; AclError when the list cannot be set or does not read back as the proof requires",
    "deps.install": "Path of dest\\site-packages",
    "deps.lock": "Path of the skill's requirements.lock",
    "layout.paths": "Paths; NotInstalled before an install, LayoutError once installed and layout.json absent",
    "layout.root": "Path",
    "manifest.verify": "list[str], one line per problem; [] is the proof",
    "manifest.write": "Path of folder\\MANIFEST.json",
    "mirror.create": "Path of the bare mirror",
    "mirror.fetch": "str, the commit at refs/remotes/origin/main, or None when origin has no main",
    "pycopy.copy": "Path of dest",
    "source.export": "Path of dest\\skill",
    "source.offer": "Offer or None",
    "switch.apply": "None",
    "switch.recover": "'completed', 'reverted' or None when no switch.json was found",
    "switch.rollback": "str, the name now current",
    "admin_page.gitconfig.check_clone": "None; Refused naming the key",
    "admin_page.gitconfig.write": "dict, the git children's environment",
    "first.main": "int",
    "start.admit_tools": "dict",
    "start.main": "int",
    "start.verify": "list[str]",
}
