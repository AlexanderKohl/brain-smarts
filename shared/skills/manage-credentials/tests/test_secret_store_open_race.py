"""An open that waits on another instance's write (the stale-checkpoint reset): two SecretStore
instances on one clone and one checkpoint folder. The open that waited for the repository lock
uses the checkpoint the writer saved, so it never resets the clone backwards; a reset is still
the recovery for a writer that stopped between its push and its checkpoint; and the tree check
refuses, without resetting, when the checkpoint on disk is not the one it holds. A bare local
repository is the remote and a fake keyring the keychain. Every value is fictional."""
import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import contextlib
import subprocess
import threading
import unittest
from unittest import mock

from test_secret_store_store import (OTHER, VALUE, StoreCase, setUpModule,  # noqa: F401
                                     tearDownModule)  # noqa: F401
from secret_store import SecretStoreError, store as store_mod  # noqa: E402
from secret_store import repo as repo_mod  # noqa: E402

AHEAD = "this computer's checkpoint is ahead of its local copy"


class OpenRaceTests(StoreCase):
    def opened(self):
        first, _pinned = self.init()
        writer = first.open()
        writer.put_entry("Example API", {"api_key": VALUE})
        return writer

    def reflog(self, store):
        """(commit, subject) of each reflog entry of the clone's HEAD, newest first."""
        out = subprocess.run(["git", "reflog", "--format=%H %gs"], cwd=str(store.clone), check=True,
                             capture_output=True, text=True).stdout
        return [tuple(line.split(" ", 1)) for line in out.splitlines() if line]

    def remote_head(self):
        return subprocess.run(["git", "--git-dir", str(self.bare), "rev-parse", "main"], check=True,
                              capture_output=True, text=True).stdout.strip()

    def test_an_open_waiting_on_a_write_uses_the_writers_checkpoint(self):
        writer = self.opened()
        reader = self.store("a")  # the same clone and checkpoint folder
        waiting, outcome, real_lock = threading.Event(), {}, repo_mod.repo_lock

        @contextlib.contextmanager
        def watched(path, *args, **kwargs):
            if threading.current_thread().name == "reader":
                waiting.set()  # the reader's open has reached the repository lock
            with real_lock(path, *args, **kwargs):
                yield

        def open_reader():
            try:
                outcome["store"] = reader.open()
            except Exception as error:  # noqa: BLE001 - reported by the assertion below
                outcome["error"] = error
        thread = threading.Thread(target=open_reader, name="reader")
        with mock.patch.object(repo_mod, "repo_lock", watched):
            with writer.repo.lock():  # held through a write that commits, pushes and saves a checkpoint
                thread.start()
                self.assertTrue(waiting.wait(30), "the reader's open never reached the lock")
                writer.put_entry("Example API", {"api_key": OTHER})
                written = writer.repo.head()
            thread.join(120)
        self.assertFalse(thread.is_alive())
        self.assertNotIn("error", outcome, str(outcome.get("error")))
        self.assertEqual(written, self.remote_head())
        self.assertEqual(reader.repo.head(), written)
        self.assertEqual(reader.get_fields("Example API", ["api_key"]), {"api_key": OTHER})
        self.assertEqual(writer.get_fields("Example API", ["api_key"]), {"api_key": OTHER})
        self.assertEqual(self.store("a").open().get_fields("Example API", ["api_key"]), {"api_key": OTHER})
        entries = self.reflog(reader)
        since = next(i for i, (commit, _subject) in enumerate(entries) if commit == written)
        self.assertEqual([s for _c, s in entries[:since] if s.startswith("reset: moving")], [])

    def test_a_crash_between_push_and_checkpoint_still_resets_and_opens(self):
        writer = self.opened()
        before = writer.repo.head()
        with mock.patch.object(store_mod.SecretStore, "_save_checkpoint", side_effect=OSError("crash")):
            with self.assertRaises(OSError):
                writer.put_entry("Example API", {"api_key": OTHER})
        pushed = self.remote_head()
        self.assertNotEqual(pushed, before)  # the checkpoint on disk is behind the clone
        again = self.store("a").open()
        self.assertEqual(again.get_fields("Example API", ["api_key"]), {"api_key": OTHER})
        self.assertEqual(again.repo.head(), pushed)
        subjects = [s for _c, s in self.reflog(again)]
        self.assertTrue(any(s.startswith(f"reset: moving to {before}") for s in subjects), subjects)

    def test_the_tree_check_refuses_without_resetting_when_the_disk_checkpoint_moved(self):
        writer = self.opened()
        held = writer.checkpoint  # the state of the first write
        writer.put_entry("Example API", {"api_key": OTHER})  # disk checkpoint now the second write
        head, reflog = writer.repo.head(), self.reflog(writer)
        with writer.repo.lock(), self.assertRaises(SecretStoreError) as ctx:
            writer._from_tree(held)
        self.assertIn(AHEAD, str(ctx.exception))
        self.assertEqual(writer.repo.head(), head)
        self.assertEqual(self.reflog(writer), reflog)  # nothing moved: no reset was made


if __name__ == "__main__":
    unittest.main()
