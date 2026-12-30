"""Stage 3, the Mac installed copy (card CARD-20261215-110006, 2.4.0): the rows the Mac build adds to the tables of
credential_inventory.py, split out of it (800-line limit). Imported once, at the end of credential_inventory.py,
after its tables are complete; it changes them in place and gives back the widened EXTERNAL_MODULES."""

from __future__ import annotations

import credential_inventory as _inv

EXTERNAL_MODULES = _inv.EXTERNAL_MODULES
EXTERNAL_SYMBOLS = _inv.EXTERNAL_SYMBOLS
NO_CREDENTIAL_EXTERNAL = _inv.NO_CREDENTIAL_EXTERNAL
FORMS = _inv.FORMS
DIRECT_CALLERS = _inv.DIRECT_CALLERS
NO_CREDENTIAL = _inv.NO_CREDENTIAL
EXEMPT_IMPORTS = _inv.EXEMPT_IMPORTS

# Stage 3, the Mac installed copy (card CARD-20261215-110006, 2.4.0). Reviewed by the conductor: no value passes
# through any row below; the one new passphrase path is vaultctl unlock --window, which sends it to the agent as the
# terminal unlock does.
EXTERNAL_MODULES = EXTERNAL_MODULES | {
    "PyObjCTools",  # vault_tray_mac.py: AppHelper.callAfter, a tray update handed to the main thread
    "grp",  # admin_page/proof.py: the admin group's id, for the admin-group rule
    "logging",  # install/layout.py: spawn's debug line, argv and exit code only
    "platform",  # install/first.py, install/rollback.py: the machine name that picks the Python pin and the lock
    "plistlib",  # install/autostart_mac.py: the login item's plist, paths only
    "posixpath",  # install/pyfetch.py: archive member names checked before extraction
}
EXTERNAL_SYMBOLS.update({
    ("shutil", "install/deps.py"): ("copyfile", "copytree", "ignore_patterns", "rmtree"),
    ("shutil", "install/pyfetch.py"): ("copyfile", "copyfileobj", "rmtree"),
    ("shutil", "install/packages.py"): ("rmtree",),
    ("shutil", "install/tray_steps.py"): ("rmtree",),
    ("subprocess", "install/packages.py"): ("DEVNULL", "SubprocessError", "run"),
    ("tempfile", "install/packages.py"): ("mkdtemp",),
    ("subprocess", "install/layout.py"): ("PIPE", "Popen", "run"),
    ("subprocess", "vault_tray_mac.py"): ("DEVNULL", "PIPE", "TimeoutExpired"),
    ("urllib.request", "install/pyfetch.py"): ("urlopen",),
})
NO_CREDENTIAL_EXTERNAL.update({
    ("shutil", "install/deps.py"): "copies the previous version's site-packages when the lock is unchanged, and on a "
                                   "Mac the previous lock (copyfile)",
    ("shutil", "install/packages.py"): "removes the folder of the installer's own packages when it ends",
    ("shutil", "install/tray_steps.py"): "removes the partial folder of a version the person did not accept",
    ("subprocess", "install/packages.py"): "this Python's pip, once, for the pinned packages the installer itself needs",
    ("tempfile", "install/packages.py"): "the folder those packages go into, open to this person only",
    ("shutil", "install/pyfetch.py"): "a given archive copied in, the download written, a failed partial folder removed",
    ("subprocess", "install/layout.py"): "spawn: every child of the installed copy on a Mac, the person's own command "
                                         "included, with the environment the caller gives and the signals reset; it "
                                         "adds no value of its own",
    ("urllib.request", "install/pyfetch.py"): "the pinned Python archive from python-build-standalone, checked by "
                                              "SHA-256 before use; no credential in the request",
})
FORMS["terminal"] = FORMS["terminal"] | {
    ("install/deps.py", "_install_mac"),  # which lock was resolved on this Mac: file names only
    ("install/pyfetch.py", "fetch"),  # the Python version, tag, machine and SHA-256 of the archive
    ("install_confirm.py", "_mac_now"),  # the native dialog was not shown, and why
    ("install_confirm.py", "main"),  # usage and "no Tk window" lines
}
FORMS["stdin-read"] = FORMS.get("stdin-read", frozenset()) | {
    ("install_confirm.py", "main"),  # the offer's text from the tray, shown in the window; never a secret
}
FORMS["input"] = FORMS["input"] | {
    ("install/layout.py", "spawn"),  # spawn's input= keyword, passed to the child's stdin; not a terminal read
}
FORMS["file-write"] = FORMS["file-write"] | {
    ("install/autostart_mac.py", "write"),  # the login item's plist: paths only
    ("install/deps.py", "_install_mac"),  # the site-packages of the version folder
    ("install/deps.py", "_install_mac.copy_previous"),  # the previous version's lock copied over
    ("install/deps.py", "resolve_on_mac"),  # the lock resolved on this Mac: names, versions and hashes
    ("install/pyfetch.py", "_download"),  # the Python archive
    ("install/pyfetch.py", "_extract"),  # the private Python's files, every member checked, links dropped
    ("install/pyfetch.py", "fetch"),  # the given archive copied in
    ("install/tools.py", "record_tool_path"),  # runtime/tool-path: the folders of git, gh and ssh
}
FORMS["reflection"] = FORMS["reflection"] | {
    ("install/layout.py", "_reset_signals"),  # getattr(signal, name) over literal signal names
    ("vault_tray_mac.py", "offloaded.wrap.menu_callback"),  # getattr(self, work): the tray's own method by its name
}
DIRECT_CALLERS["window"][("vaultctl.py", "_window_passphrase")] = (
    "unlock --window, the Mac tray's unlock child: the passphrase from the hidden-entry window goes to the agent's "
    "unlock in main, as the terminal unlock's does; never printed, logged or stored")
NO_CREDENTIAL.update({
    "vault_tray_mac.py": "the tray on a Mac: osascript dialogs and the unlock child (vaultctl unlock --window), "
                         "which sends the passphrase to the agent itself; the tray never sees a value",
    "install/autostart_mac.py": "the login item: the plist's paths and PATH, launchctl bootstrap and bootout",
    "install/packages.py": "the packages the installer itself needs on a Python that has none, for one run",
    "install/pyfetch.py": "the pinned private Python: download, size and SHA-256 check, safe extraction, a probe",
})
NO_CREDENTIAL_EXTERNAL[("subprocess", "vault_tray_mac.py")] = (
    "the unlock child's output pipes and its time limit; stdout is discarded and only stderr's last line, an error "
    "sentence, is shown")
EXEMPT_IMPORTS[("vault_tray_mac.py", "vault_agent_runtime.py")] = (
    ("log_tray",), "a line to the tray log: state and errors, never a value")
