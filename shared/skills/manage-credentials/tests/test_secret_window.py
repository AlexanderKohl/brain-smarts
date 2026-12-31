"""secret_window.py checks, and vault_credentials.py init/put-entry --window routing with the windows
and the Vault Agent mocked. Every vault here is a fictional one in a temporary folder, never the
owner's vault; no window is ever shown."""
import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import contextlib
import io
import os
import secrets
import shutil
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))
import secret_window  # noqa: E402
import vault_broker_client  # noqa: E402
import vault_credentials  # noqa: E402
from portable_vault import CredentialError, PortableVault  # noqa: E402

ENTRY = "fictional-service"


class CheckFunctionsTest(unittest.TestCase):
    def test_new_passphrase_needs_twenty_characters_and_a_match(self):
        good = "f" * secret_window.MIN_PASSPHRASE_LENGTH
        self.assertIsNone(secret_window.check_new_passphrase(good, good))
        self.assertIn("at least 20", secret_window.check_new_passphrase(good[:-1], good[:-1]))
        self.assertIn("do not match", secret_window.check_new_passphrase(good, good + "x"))
        self.assertIn("at least 20", secret_window.check_new_passphrase("", ""))

    def test_every_secret_field_needs_a_value(self):
        fields = ["client_id", "client_secret"]
        self.assertIsNone(secret_window.check_secret_values({"client_id": "a", "client_secret": "b"}, fields))
        self.assertIn("client_secret", secret_window.check_secret_values({"client_id": "a", "client_secret": ""}, fields))
        self.assertIn("client_id", secret_window.check_secret_values({}, fields))
        self.assertIsNone(secret_window.check_secret_values({}, []))

    def test_passphrase_given_and_pasted_line_break_removed(self):
        self.assertIsNotNone(secret_window.check_passphrase_given(""))
        self.assertIsNotNone(secret_window.check_passphrase_given(None))
        self.assertIsNone(secret_window.check_passphrase_given("fictional"))
        self.assertEqual(secret_window.clean_secret("fictional-value\r\n"), "fictional-value")

    def test_no_tkinter_gives_a_plain_message(self):
        with mock.patch.dict(sys.modules, {"tkinter": None}):
            with self.assertRaises(CredentialError) as caught:
                secret_window.ask_new_passphrase()
        self.assertIn("python-tk", str(caught.exception))
        self.assertIn("without --window", str(caught.exception))

    def test_no_display_gives_a_plain_message(self):
        fake = types.ModuleType("tkinter")
        fake.TclError = type("TclError", (Exception,), {})

        def no_display():
            raise fake.TclError("no display name and no $DISPLAY environment variable")

        fake.Tk = no_display
        with mock.patch.dict(sys.modules, {"tkinter": fake}):
            with self.assertRaises(CredentialError) as caught:
                secret_window.ask_secrets("t", ["client_id"], need_passphrase=False)
        self.assertIn("without --window", str(caught.exception))


class WindowRoutingTest(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.folder, ignore_errors=True)
        self.vault_path = self.folder / "fictional.vault"
        self.passphrase = "fictional-" + secrets.token_hex(16)
        self.secret = "fictional-secret-" + secrets.token_hex(8)

    def run_tool(self, *arguments, unlocked=False, broker=None):
        """(exit code, standard output, standard error) of vault_credentials.py with the agent mocked."""
        out, err = io.StringIO(), io.StringIO()
        environment = {k: v for k, v in os.environ.items() if k not in ("PORTABLE_VAULT_PATH", "PORTABLE_VAULT_PASSPHRASE")}
        argv = ["vault_credentials.py", "--vault", str(self.vault_path), *arguments]
        broker = broker or mock.Mock(return_value={"saved": True})
        with mock.patch.dict(os.environ, environment, clear=True), mock.patch.object(sys, "argv", argv), \
                mock.patch.object(vault_broker_client, "broker_unlocked", return_value=unlocked), \
                mock.patch.object(vault_broker_client, "broker_request", broker), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = vault_credentials.main()
        self.assertNotIn(self.secret, out.getvalue() + err.getvalue())
        self.assertNotIn(self.passphrase, out.getvalue() + err.getvalue())
        self.assertNotIn(self.secret, os.environ.values())
        return code, out.getvalue(), err.getvalue()

    def make_vault(self):
        vault = PortableVault(self.vault_path)
        vault.initialize(self.passphrase)
        return vault

    def test_init_window_creates_the_vault(self):
        with mock.patch.object(secret_window, "ask_new_passphrase", return_value=self.passphrase):
            code, out, _err = self.run_tool("init", "--window")
        self.assertEqual(code, 0)
        self.assertIn("Initialised", out)
        self.assertEqual(PortableVault(self.vault_path).entry_names(self.passphrase), [])

    def test_init_window_cancel_creates_nothing(self):
        with mock.patch.object(secret_window, "ask_new_passphrase", return_value=None):
            code, out, err = self.run_tool("init", "--window")
        self.assertEqual(code, 1)
        self.assertIn("Cancelled; nothing stored.", err)
        self.assertFalse(self.vault_path.exists())

    def test_put_entry_window_locked_agent_asks_passphrase_and_writes_whole_entry(self):
        vault = self.make_vault()
        answer = ({"client_secret": self.secret}, self.passphrase)
        broker = mock.Mock()
        with mock.patch.object(secret_window, "ask_secrets", return_value=answer) as ask:
            code, out, _err = self.run_tool("put-entry", "--window", "--entry", ENTRY, "--secret", "client_secret",
                                            "--empty-json", "oauth_token_json", unlocked=False, broker=broker)
        self.assertEqual(code, 0)
        self.assertTrue(ask.call_args.kwargs["need_passphrase"])
        broker.assert_not_called()
        self.assertEqual(vault.get(ENTRY, "client_secret", self.passphrase), self.secret)
        self.assertEqual(vault.get(ENTRY, "oauth_token_json", self.passphrase), {})
        self.assertIn(f"{ENTRY} (client_secret, oauth_token_json)", out)

    def test_put_entry_window_unlocked_agent_stores_through_the_agent_without_passphrase(self):
        broker = mock.Mock(return_value={"saved": True})
        with mock.patch.object(secret_window, "ask_secrets", return_value=({"client_secret": self.secret}, None)) as ask:
            code, out, _err = self.run_tool("put-entry", "--window", "--entry", ENTRY, "--secret", "client_secret",
                                            "--empty-json", "oauth_token_json", unlocked=True, broker=broker)
        self.assertEqual(code, 0)
        self.assertFalse(ask.call_args.kwargs["need_passphrase"])
        broker.assert_has_calls([
            mock.call("set_text", entry=ENTRY, field="client_secret", value=self.secret),
            mock.call("set_json", entry=ENTRY, field="oauth_token_json", value={}),
        ])
        self.assertFalse(self.vault_path.exists(), "no direct vault write")

    def test_put_entry_window_unlocked_with_only_json_asks_nothing(self):
        broker = mock.Mock(return_value={"saved": True})
        with mock.patch.object(secret_window, "ask_secrets") as ask:
            code, _out, _err = self.run_tool("put-entry", "--window", "--entry", ENTRY, "--empty-json",
                                             "oauth_token_json", unlocked=True, broker=broker)
        self.assertEqual(code, 0)
        ask.assert_not_called()
        broker.assert_called_once_with("set_json", entry=ENTRY, field="oauth_token_json", value={})

    def test_put_entry_window_cancel_stores_nothing(self):
        vault = self.make_vault()
        broker = mock.Mock()
        for unlocked in (False, True):
            with mock.patch.object(secret_window, "ask_secrets", return_value=None):
                code, _out, err = self.run_tool("put-entry", "--window", "--entry", ENTRY, "--secret", "client_secret",
                                                unlocked=unlocked, broker=broker)
            self.assertEqual(code, 1)
            self.assertIn("Cancelled; nothing stored.", err)
        broker.assert_not_called()
        self.assertEqual(vault.entry_names(self.passphrase), [])

    def test_put_entry_window_empty_value_stores_nothing(self):
        vault = self.make_vault()
        broker = mock.Mock()
        for unlocked, passphrase in ((False, self.passphrase), (True, None), (False, "")):
            values = {"client_secret": ""} if passphrase != "" else {"client_secret": self.secret}
            with mock.patch.object(secret_window, "ask_secrets", return_value=(values, passphrase)):
                code, _out, err = self.run_tool("put-entry", "--window", "--entry", ENTRY, "--secret", "client_secret",
                                                unlocked=unlocked, broker=broker)
            self.assertEqual(code, 2)
            self.assertIn("Nothing stored.", err)
        broker.assert_not_called()
        self.assertEqual(vault.entry_names(self.passphrase), [])

    def test_without_window_put_entry_still_uses_the_terminal_path(self):
        with mock.patch.object(secret_window, "ask_secrets") as ask, \
                mock.patch.object(vault_credentials, "_keyboard", return_value=False):
            code, _out, err = self.run_tool("put-entry", "--entry", ENTRY, "--secret", "client_secret")
        self.assertEqual(code, 2)
        ask.assert_not_called()
        self.assertIn("no terminal", err)


class TimerRoot:
    """A fake Tk root that records after ids, after_cancel calls and destroy; mainloop runs the test's script."""
    script = None

    def __init__(self):
        self.events, self.pending, self.count = [], {}, 0

    def after(self, _ms, callback):
        self.count += 1
        timer = f"after#{self.count}"
        self.pending[timer] = callback
        self.events.append(("after", timer))
        return timer

    def after_cancel(self, timer):
        self.events.append(("after_cancel", timer))
        self.pending.pop(timer, None)

    def destroy(self):
        self.events.append(("destroy",))

    def mainloop(self):
        TimerRoot.script(self)

    def __getattr__(self, name):
        return lambda *a, **k: None


class TimerWidget:
    buttons = {}

    def __init__(self, *args, **kwargs):
        if "command" in kwargs:
            TimerWidget.buttons[kwargs.get("text")] = kwargs["command"]

    def pack(self, *args, **kwargs):
        return None


class ShowWordsTimerTest(unittest.TestCase):
    """Card CARD-20261211-054345 C6 (T9, E12, E13): show_words cancels every timer it armed before the window is
    destroyed, so no Tk after callback is left behind. A fake tkinter; no window is shown; fictional words."""
    def setUp(self):
        TimerWidget.buttons = {}
        self.roots = []
        module = types.ModuleType("tkinter")
        module.TclError = type("TclError", (Exception,), {})
        module.Frame = module.Label = module.Button = TimerWidget

        def tk():
            root = TimerRoot()
            self.roots.append(root)
            return root
        module.Tk = tk
        for patcher in (mock.patch.dict(sys.modules, {"tkinter": module}), mock.patch.object(secret_window, "MAC", False)):
            patcher.start()
            self.addCleanup(patcher.stop)

    def show(self, script, still_open=None):
        TimerRoot.script = staticmethod(script)
        result = secret_window.show_words("Enrolment words: fictional/desk", ["alpha", "bravo", "cedar", "delta"],
                                          still_open=still_open)
        return result, self.roots[-1]

    def test_show_words_cancels_the_first_timer_on_an_early_press(self):  # E12
        result, root = self.show(lambda _root: TimerWidget.buttons["They match"](), still_open=lambda: True)
        self.assertTrue(result)
        self.assertEqual(root.events[0], ("after", "after#1"))  # the first arming
        self.assertIn(("after_cancel", "after#1"), root.events)
        self.assertLess(root.events.index(("after_cancel", "after#1")), root.events.index(("destroy",)))
        self.assertEqual(root.pending, {})

    def test_show_words_cancels_the_rearmed_timer_and_arms_none_without_still_open(self):  # E13
        def rearm_then_differ(root):
            timer, callback = next(iter(root.pending.items()))
            del root.pending[timer]
            callback()  # still open: re-arms
            TimerWidget.buttons["They differ"]()
        result, root = self.show(rearm_then_differ, still_open=lambda: True)
        self.assertFalse(result)
        self.assertIn(("after", "after#2"), root.events)
        self.assertIn(("after_cancel", "after#2"), root.events)
        self.assertLess(root.events.index(("after_cancel", "after#2")), root.events.index(("destroy",)))
        self.assertEqual(root.pending, {})  # no id left pending
        result, root = self.show(lambda _root: TimerWidget.buttons["They differ"]())
        self.assertFalse(result)
        self.assertFalse(any(event[0] == "after_cancel" for event in root.events))
        self.assertIn(("destroy",), root.events)


class MacRoot(TimerRoot):
    """TimerRoot, recording what takes a window off a Mac's screen; queued is a press update() still delivers."""
    queued = None

    def withdraw(self):
        self.events.append(("withdraw",))

    def update(self):
        self.events.append(("update",))
        queued, MacRoot.queued = MacRoot.queued, None
        if queued is not None:
            queued()

    def event_generate(self, name):
        self.events.append(("event", name))

    def winfo_children(self):
        return []


class MacWindowTest(ShowWordsTimerTest):
    """2.4.4: on a Mac a closed window stood there frozen until the program ended, and the second window of a program
    came up empty (reproduced on macOS 15 with the pinned Python). Every test of the class above runs too."""
    def setUp(self):
        super().setUp()
        MacRoot.queued = None
        for patcher in (mock.patch.object(secret_window, "MAC", True),
                        mock.patch.object(sys.modules[__name__], "TimerRoot", MacRoot)):
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_show_words_cancels_the_first_timer_on_an_early_press(self):
        _result, root = self.show(lambda _root: TimerWidget.buttons["They match"](), still_open=lambda: True)
        self.assertLess(root.events.index(("after_cancel", "after#1")), root.events.index(("withdraw",)))

    def test_show_words_cancels_the_rearmed_timer_and_arms_none_without_still_open(self):
        _result, root = self.show(lambda _root: TimerWidget.buttons["They differ"]())
        self.assertFalse(any(event[0] == "after_cancel" for event in root.events))

    def test_the_window_leaves_the_screen_before_it_is_destroyed(self):
        _result, root = self.show(lambda _root: TimerWidget.buttons["They match"]())
        self.assertEqual(root.events[-3:], [("withdraw",), ("update",), ("destroy",)])

    def test_the_window_is_drawn_again_after_it_opens(self):
        def script(root):
            for callback in list(root.pending.values()):
                callback()
            TimerWidget.buttons["They match"]()
        _result, root = self.show(script)
        self.assertEqual(root.events.count(("event", "<Expose>")), len(secret_window.REDRAW_MS))

    def test_a_press_still_queued_never_changes_the_answer(self):
        for first, second, expected in (("They differ", "They match", False), ("They match", "They differ", True)):
            with self.subTest(first=first):
                MacRoot.queued = lambda name=second: TimerWidget.buttons[name]()
                result, root = self.show(lambda _root, name=first: TimerWidget.buttons[name]())
                self.assertEqual(result, expected)
                self.assertEqual(root.events.count(("destroy",)), 1)

    def test_elsewhere_a_window_is_only_destroyed(self):
        with mock.patch.object(secret_window, "MAC", False):
            _result, root = self.show(lambda _root: TimerWidget.buttons["They match"]())
        self.assertEqual(root.events, [("destroy",)])


class FakeClock:
    """A monotonic clock the test moves by hand."""
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


class AllowGateTest(unittest.TestCase):
    """Card CARD-20261212-090217 C2 (T1, E1): AllowGate arms only with focus, a pointer movement since focus came,
    and ALLOW_ARM_S since focus came; focus lost or reset disarms. Plain state, no Tk."""
    def gate(self):
        clock = FakeClock()
        return secret_window.AllowGate(clock=clock), clock

    def test_allow_gate_arms_only_with_focus_motion_and_pause_and_disarms_when_focus_goes(self):  # T1, E1
        self.assertEqual(secret_window.ALLOW_ARM_S, 1.5)
        self.assertEqual(secret_window.ALLOW_POLL_MS, 200)
        gate, clock = self.gate()
        gate.focus(True)
        clock.now = 0.5
        gate.moved()
        clock.now = 1.4
        self.assertFalse(gate.armed)
        clock.now = 1.5
        self.assertTrue(gate.armed)
        clock.now = 2.0
        gate.focus(False)
        self.assertFalse(gate.armed)
        gate.focus(True)
        clock.now = 2.1
        gate.moved()
        clock.now = 3.4
        self.assertFalse(gate.armed)
        clock.now = 3.5
        self.assertTrue(gate.armed)
        gate.reset()
        self.assertFalse(gate.armed)

        unmoved, clock = self.gate()  # focus but no movement
        unmoved.focus(True)
        clock.now = 10
        self.assertFalse(unmoved.armed)

        early, clock = self.gate()  # a movement before focus does not count
        early.moved()
        early.focus(True)
        clock.now = 10
        self.assertFalse(early.armed)

        again, clock = self.gate()  # focus(True) while focused changes nothing
        again.focus(True)
        clock.now = 0.5
        again.moved()
        clock.now = 1.0
        again.focus(True)
        clock.now = 1.5
        self.assertTrue(again.armed)

        never, clock = self.gate()  # mapped, never focused: never armed
        never.moved()
        clock.now = 100
        never.moved()
        self.assertFalse(never.armed)


class AllowWidget:
    """A fake tkinter widget: keeps its options, bindings and focus; a path under its parent's."""
    made = []

    def __init__(self, parent=None, **kwargs):
        self.kwargs, self.binds, self.focused, self.clicks = dict(kwargs), {}, False, []
        AllowWidget.made.append(self)
        base = getattr(parent, "_w", AllowRoot.path)
        self._w = f"{'' if base == '.' else base}.!w{len(AllowWidget.made)}"  # a child of "." is ".!w1"

    def pack(self, *args, **kwargs):
        return None

    grid = place = pack

    def config(self, **kwargs):
        self.kwargs.update(kwargs)

    configure = config

    def __setitem__(self, key, value):
        self.kwargs[key] = value

    def __getitem__(self, key):
        return self.kwargs.get(key)

    def cget(self, key):
        return self.kwargs.get(key)

    def bind(self, sequence, callback=None, add=None):
        self.binds[sequence] = callback

    def focus_set(self):
        self.focused = True

    focus = focus_set

    def __getattr__(self, name):
        return lambda *a, **k: None


class AllowTk:
    """The root's tk: the focus query answers the scripted path, or raises the scripted error."""
    def __init__(self, root):
        self.root, self.focus_calls = root, 0

    def call(self, *args):
        if args[:2] == ("focus", "-displayof"):
            self.focus_calls += 1
            if self.root.focus_error is not None:
                raise self.root.focus_error
            return self.root.focus_path
        if args[:2] == ("winfo", "toplevel"):  # the root's own children answer the root; anything else, another one
            path = str(args[2])
            mine = path == self.root._w or any(w._w == path for w in AllowWidget.made)
            return self.root._w if mine else ".!toplevel2"
        return ""


class AllowRoot:
    """A fake Tk root whose path is AllowRoot.path: ".allow" (as a Toplevel's) or "." (a real Tk root's, card
    7242de675ce6066d); records timers, bindings and forbidden calls."""
    script = None
    path = ".allow"

    def __init__(self):
        self._w = AllowRoot.path
        self.events, self.pending, self.count, self.binds, self.protocols, self.forbidden = [], {}, 0, {}, {}, []
        self.focus_path, self.focus_error, self.tk = "", None, AllowTk(self)

    def after(self, ms, callback, *args):
        self.count += 1
        timer = f"after#{self.count}"
        self.pending[timer] = (ms, callback)
        self.events.append(("after", timer))
        return timer

    def after_idle(self, callback, *args):
        return self.after(0, callback)

    def after_cancel(self, timer):
        self.events.append(("after_cancel", timer))
        self.pending.pop(timer, None)

    def bind(self, sequence, callback=None, add=None):
        self.binds[sequence] = callback

    bind_all = bind

    def protocol(self, name, callback=None):
        self.protocols[name] = callback

    def destroy(self):
        self.events.append(("destroy", dict(self.pending)))

    def attributes(self, *args):
        if args and args[0] == "-topmost":
            self.forbidden.append("topmost")

    def lift(self, *args):
        self.forbidden.append("lift")

    def focus_force(self):
        self.forbidden.append("focus_force")

    def focus_displayof(self):
        self.forbidden.append("focus_displayof")

    def mainloop(self):
        AllowRoot.script(self)

    def __getattr__(self, name):
        return lambda *a, **k: None


class ShowAllowTest(unittest.TestCase):
    """Card CARD-20261212-090217 C2 (T2-T4, E2-E4): show_allow with a fake tkinter whose focus query is scripted.
    No window is shown; every name and word is fictional."""
    BODY = ["Person: fictional-bob (not an administrator)", "Their computers in the team store now: desk",
            "New computer: lap", "Team store: example-org/brain-team-secrets",
            "It will read everything fictional-bob can read: ops; 1 credential(s) shared with them directly",
            "Request 0123456789abcdef, valid for 9 more minute(s)"]
    WORDS = ["alpha", "bravo", "cedar", "delta"]

    def setUp(self):
        AllowWidget.made = []
        self.roots, self.clock = [], FakeClock()
        module = types.ModuleType("tkinter")
        module.TclError = type("TclError", (Exception,), {})
        module.Frame = module.Label = module.Button = module.Toplevel = AllowWidget
        self.tkinter = module

        def tk():
            root = AllowRoot()
            self.roots.append(root)
            return root
        module.Tk = tk
        real_gate = secret_window.AllowGate  # absent before the build: the test fails here
        gate = mock.patch.object(secret_window, "AllowGate", lambda clock=None: real_gate(clock=self.clock))
        tkinter = mock.patch.dict(sys.modules, {"tkinter": module})
        for patcher in (gate, tkinter, mock.patch.object(secret_window, "MAC", False)):
            patcher.start()
            self.addCleanup(patcher.stop)

    @staticmethod
    @contextlib.contextmanager
    def root_path(path):
        old, AllowRoot.path = AllowRoot.path, path
        try:
            yield
        finally:
            AllowRoot.path = old

    # the script's verbs
    def button(self, text):
        return next(w for w in AllowWidget.made if w.kwargs.get("text") == text and "command" in w.kwargs)

    def click(self, text):
        """A pointer click: Tk runs the command only on a button that is not disabled."""
        widget = self.button(text)
        widget.clicks.append(widget.kwargs.get("state", "normal"))
        if widget.kwargs.get("state", "normal") != "disabled":
            widget.kwargs["command"]()

    def poll(self, root):
        """Runs the pending focus polls (every timer that is not the still_open check)."""
        for timer, (ms, callback) in list(root.pending.items()):
            if ms != secret_window.STILL_OPEN_POLL_MS and timer in root.pending:
                del root.pending[timer]
                callback()

    def fire(self, root, sequence, **event):
        callback = root.binds.get(sequence)
        self.assertIsNotNone(callback, sequence)
        callback(types.SimpleNamespace(widget=root, **event))

    def refuse_path(self):
        return self.button(secret_window.REFUSE)._w

    def arm(self, root):
        root.focus_path = self.refuse_path()  # Tk gives the focus to the default button: a child of the window
        self.poll(root)
        self.fire(root, "<Motion>")
        self.clock.now += secret_window.ALLOW_ARM_S + 0.1
        self.poll(root)

    def test_the_notice_is_on_top_takes_no_focus_and_grants_nothing(self):
        for script in (lambda root: self.click(secret_window.OPEN), lambda root: root.protocols["WM_DELETE_WINDOW"]()):
            AllowRoot.script = staticmethod(script)
            self.assertIsNone(secret_window.show_notice("ann-example's computer is ready"))
            self.assertEqual(self.roots[-1].forbidden, ["topmost"])  # no lift, no focus_force
            self.assertEqual([w.kwargs["text"] for w in AllowWidget.made if "command" in w.kwargs], [secret_window.OPEN])
            AllowWidget.made.clear()

    def show(self, script, words=WORDS, note=None, still_open=None):
        AllowRoot.script = staticmethod(script)
        result = secret_window.show_allow(list(self.BODY), words, note, still_open)
        return result, self.roots[-1]

    def texts(self):
        return [w.kwargs["text"] for w in AllowWidget.made if "text" in w.kwargs and "command" not in w.kwargs]

    def common(self, root, pressed_while_normal=False):
        refuse, allow = self.button(secret_window.REFUSE), self.button(secret_window.ALLOW)
        self.assertEqual(refuse.kwargs.get("default"), "active")
        self.assertTrue(refuse.focused)
        self.assertEqual(allow.kwargs.get("takefocus"), 0)
        if not pressed_while_normal:  # review L1 presses a "normal" Allow whose focus has gone
            self.assertTrue(all(state == "disabled" for state in allow.clicks), allow.clicks)
        self.assertEqual(root.forbidden, [])  # no -topmost, lift, focus_force or focus_displayof
        bound = set(root.binds) | {s for w in AllowWidget.made for s in w.binds}
        self.assertNotIn("<FocusIn>", bound)  # a focus event never arms; only the poll's reading does
        self.assertEqual({s for w in AllowWidget.made for s in w.binds} & {"<FocusOut>"}, set())
        self.assertIn("<FocusOut>", root.binds)  # review L1: on the window itself, and it only disarms
        for key in ("<Return>", "<KP_Enter>", "<Escape>"):
            self.assertIn(key, root.binds)
        self.assertIn("WM_DELETE_WINDOW", root.protocols)

    def test_show_allow_refuses_on_keys_without_focus_after_focus_loss_after_unmap_and_after_a_focus_error_and_binds_no_focus_events(self):  # T2, E2
        for action in ("<Return>", "<Escape>", "close"):  # (a)
            with self.subTest(action=action):
                AllowWidget.made = []

                def keys(root, action=action):
                    self.click(secret_window.ALLOW)
                    if action == "close":
                        root.protocols["WM_DELETE_WINDOW"]()
                    else:
                        self.fire(root, action)
                result, root = self.show(keys)
                self.assertIs(result, False)
                self.common(root)

        def no_focus(root):  # (b)
            root.focus_path = ""
            self.poll(root)
            self.fire(root, "<Motion>")
            self.clock.now += secret_window.ALLOW_ARM_S + 1
            self.poll(root)
            self.click(secret_window.ALLOW)
            root.protocols["WM_DELETE_WINDOW"]()

        def focus_elsewhere(root):  # (c)
            self.arm(root)
            self.assertEqual(self.button(secret_window.ALLOW).kwargs.get("state"), "normal")  # the child counts
            root.focus_path = ".!toplevel2"
            self.poll(root)
            root.focus_path = self.refuse_path()
            self.clock.now += 0.1
            self.poll(root)
            self.fire(root, "<Motion>")
            self.clock.now += 0.5
            self.poll(root)
            self.click(secret_window.ALLOW)
            root.protocols["WM_DELETE_WINDOW"]()

        def unmapped(root):  # (d)
            self.arm(root)
            self.fire(root, "<Unmap>")
            self.poll(root)
            self.click(secret_window.ALLOW)
            root.protocols["WM_DELETE_WINDOW"]()

        def focus_error(root):  # (e)
            self.arm(root)
            root.focus_error = self.tkinter.TclError("bad window path name")
            self.poll(root)
            self.assertEqual(self.button(secret_window.ALLOW).kwargs.get("state"), "disabled")
            self.click(secret_window.ALLOW)
            root.focus_error = None
            root.focus_path = self.refuse_path()
            before = root.tk.focus_calls
            self.poll(root)
            self.clock.now += secret_window.ALLOW_ARM_S + 1
            self.poll(root)
            self.assertEqual(root.tk.focus_calls, before + 2)  # the loop went on after the raise
            self.click(secret_window.ALLOW)  # no fresh movement: the gate has to arm afresh
            root.protocols["WM_DELETE_WINDOW"]()

        for name, script in (("b", no_focus), ("c", focus_elsewhere), ("d", unmapped), ("e", focus_error)):
            with self.subTest(case=name):
                AllowWidget.made = []
                result, root = self.show(script)
                self.assertIs(result, False)
                self.common(root)
        with self.root_path("."):  # (c) again on a real Tk root: the Refuse button is ".!w<n>", another toplevel not
            AllowWidget.made = []
            result, root = self.show(focus_elsewhere)
            self.assertEqual(root._w, ".")
            self.assertTrue(self.refuse_path().startswith(".!"))
            self.assertIs(result, False)
            self.common(root)

    def test_show_allow_allows_with_focus_on_a_child_after_motion_and_pause_and_cancels_timers(self):  # T3, E3
        def allow(root):
            self.arm(root)
            self.click(secret_window.ALLOW)
        with self.root_path("."):  # a real Tk root: focus on ".!w<n>" (the Refuse button) is the window's focus
            result, root = self.show(allow, still_open=lambda: True)
            self.assertEqual(root._w, ".")
            self.assertIs(result, True)
        AllowWidget.made = []
        result, root = self.show(allow, still_open=lambda: True)  # a Toplevel-like path, ".allow"
        self.assertIs(result, True)
        self.assertEqual(secret_window.ALLOW_TITLE, "Allow a computer into the team store?")
        shown = "\n".join(self.texts())
        order = [secret_window.ALLOW_TITLE, *self.BODY, secret_window.ALLOW_WORDS, "  ".join(self.WORDS),
                 secret_window.ALLOW_HINT]
        places = [shown.find(text) for text in order]
        self.assertNotIn(-1, places, order)
        self.assertEqual(places, sorted(places))
        self.assertTrue(any(w.kwargs.get("text") == "  ".join(self.WORDS) and "Courier" in str(w.kwargs.get("font"))
                            for w in AllowWidget.made))
        destroyed = [event for event in root.events if event[0] == "destroy"]
        self.assertEqual(destroyed[0][1], {})  # every after id was cancelled before destroy
        self.assertIn("after_cancel", [event[0] for event in root.events])

    def test_show_allow_reads_the_focus_again_when_allow_is_pressed_and_focus_out_disarms(self):  # review L1
        def focus_gone_since_the_poll(root):  # armed at the last poll; the focus left before the click
            self.arm(root)
            self.assertEqual(self.button(secret_window.ALLOW).kwargs.get("state"), "normal")
            root.focus_path = ".!toplevel2"  # no poll in between: the click must read it itself
            self.click(secret_window.ALLOW)
            self.assertEqual(self.button(secret_window.ALLOW).kwargs.get("state"), "disabled")
            root.focus_path = self.refuse_path()
            self.click(secret_window.ALLOW)  # disabled now, and the gate has to arm afresh
            root.protocols["WM_DELETE_WINDOW"]()

        def focus_error_on_press(root):
            self.arm(root)
            root.focus_error = self.tkinter.TclError("bad window path name")
            self.click(secret_window.ALLOW)
            root.protocols["WM_DELETE_WINDOW"]()

        def focus_out(root):
            self.arm(root)
            self.fire(root, "<FocusOut>")
            self.assertEqual(self.button(secret_window.ALLOW).kwargs.get("state"), "disabled")
            self.click(secret_window.ALLOW)
            self.poll(root)  # the focus is back on the window, but the pause and the movement start again
            self.click(secret_window.ALLOW)
            root.protocols["WM_DELETE_WINDOW"]()

        for name, script in (("gone", focus_gone_since_the_poll), ("error", focus_error_on_press),
                             ("focus-out", focus_out)):
            with self.subTest(case=name):
                AllowWidget.made = []
                result, root = self.show(script)
                self.assertIs(result, False)
                self.common(root, pressed_while_normal=name != "focus-out")

    def test_show_allow_closes_when_still_open_says_no_and_places_the_note(self):  # T4, E4
        def closed(root):
            for timer, (ms, callback) in list(root.pending.items()):
                if ms == secret_window.STILL_OPEN_POLL_MS:
                    del root.pending[timer]
                    callback()
            self.button(secret_window.ALLOW).kwargs["command"]()  # whatever is pressed afterwards
        result, root = self.show(closed, words=None, note=secret_window.ALLOW_OWN, still_open=lambda: False)
        self.assertIs(result, False)
        self.assertTrue(any(event[0] == "destroy" for event in root.events))
        self.assertFalse(any("Courier" in str(w.kwargs.get("font")) for w in AllowWidget.made))  # no words widget
        shown = "\n".join(self.texts())
        self.assertNotIn(secret_window.ALLOW_WORDS, shown)
        self.assertLess(shown.find(self.BODY[-1]), shown.find(secret_window.ALLOW_OWN))
        self.assertLess(shown.find(secret_window.ALLOW_OWN), shown.find(secret_window.ALLOW_HINT))
        self.assertEqual(secret_window.ALLOW_OWN,
                         "No words this time: this request carries the keys your personal store just enrolled.")


if __name__ == "__main__":
    unittest.main()
