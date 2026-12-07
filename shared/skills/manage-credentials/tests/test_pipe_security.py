"""The Vault Agent's pipe (Stage 4, decision 7a; vault review M1): a name with the user's SID and a random
part, published in the state file; an explicit descriptor (the user and SYSTEM only) on that name and on
the fixed name of 1.0.0, kept for this release; remote clients refused; the challenge run in the worker
under a time limit, so a silent client holds up nobody. Runs on its own pipe names and runtime folder,
never the owner's running agent."""
import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import os
import secrets
import shutil
import sys
import tempfile
import threading
import time
import unittest
from multiprocessing import AuthenticationError
from multiprocessing.connection import Client
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import vault_agent  # noqa: E402
import vault_agent_pipe  # noqa: E402
import vault_agent_runtime  # noqa: E402
import vault_broker_client  # noqa: E402

WINDOWS = sys.platform == "win32"
SYSTEM_SID = "S-1-5-18"
ALLOW_ENTRY = 0


@unittest.skipUnless(WINDOWS, "named pipes are Windows only (decision 6: Windows only in Stage 4)")
class PipeTestCase(unittest.TestCase):
    """A runtime folder and a fixed pipe name of the test's own, under the run's test name."""

    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.folder, ignore_errors=True)
        name = f"{vault_agent_runtime.AGENT_NAME}-pipetest-{secrets.token_hex(6)}"
        for patch in (mock.patch.object(vault_agent_runtime, "runtime_dir", lambda: self.folder),
                      mock.patch.object(vault_agent_runtime, "AGENT_NAME", name)):
            patch.start()
            self.addCleanup(patch.stop)
        self.legacy = rf"\\.\pipe\{name}"
        self.sid = vault_agent_runtime.current_user_sid()

    def start_agent(self):
        agent = vault_agent.VaultAgent(self.folder / "fictional.vault")
        thread = threading.Thread(target=agent.serve_forever, daemon=True)
        thread.start()
        deadline = time.time() + 10
        while time.time() < deadline and vault_agent_runtime.read_state() is None:
            time.sleep(0.05)
        self.assertIsNotNone(vault_agent_runtime.read_state(), "the agent did not start")
        self.addCleanup(agent.shutdown)
        return agent, thread

    def request(self, address, state):
        connection = Client(address, authkey=bytes.fromhex(state["authkey"]))
        try:
            connection.send({"v": 1, "id": "1", "token": state["token"], "op": "status"})
            return connection.recv()
        finally:
            connection.close()

    def assert_private(self, address):
        """The descriptor read back through a client handle opened on the name itself."""
        client = Client(address)  # no key: only to hold a handle on the pipe
        try:
            owner, control, entries = vault_agent_pipe.pipe_descriptor_entries(client.fileno(), address)
        finally:
            client.close()
        self.assertEqual(owner, self.sid, address)
        self.assertTrue(control & 0x0004, "no access list")  # SE_DACL_PRESENT
        self.assertTrue(control & 0x1000, "the access list is not protected")  # SE_DACL_PROTECTED
        self.assertEqual(sorted(trustee for _kind, _flags, _mask, trustee in entries), sorted([self.sid, SYSTEM_SID]))
        for kind, flags, mask, trustee in entries:
            self.assertEqual(kind, ALLOW_ENTRY, trustee)
            self.assertEqual(flags, 0, trustee)
            self.assertEqual(mask & 0x1F01FF, 0x1F01FF, trustee)


class AddressTest(PipeTestCase):
    def test_a_new_address_holds_the_users_sid_and_a_random_part(self):
        first, second = vault_agent_runtime.new_ipc_address(), vault_agent_runtime.new_ipc_address()
        self.assertTrue(first.startswith(f"{self.legacy}-{self.sid}-"), first)
        self.assertEqual(len(first.rsplit("-", 1)[1]), 32)
        self.assertNotEqual(first, second)
        self.assertTrue(vault_agent_runtime.is_published_address(first))

    def test_the_client_reads_the_published_address(self):
        published = vault_agent_runtime.new_ipc_address()
        vault_agent_runtime.write_state({"pid": os.getpid(), "address": published})
        self.assertEqual(vault_agent_runtime.ipc_address(), published)

    def test_the_client_falls_back_to_the_fixed_name(self):
        self.assertEqual(vault_agent_runtime.ipc_address(), self.legacy)  # no state file
        other_sid = f"{self.legacy}-S-1-5-21-1-2-3-1001-{'a' * 32}"
        for address in (self.legacy, other_sid, f"{self.legacy}-{self.sid}-short", r"\\.\pipe\elsewhere",
                        rf"\\server\pipe\x-{self.sid}-{'a' * 32}", None, 7):
            with self.subTest(address=address):
                vault_agent_runtime.write_state({"pid": os.getpid(), "address": address})
                self.assertEqual(vault_agent_runtime.ipc_address(), self.legacy)

    def test_the_descriptor_names_only_the_user_and_system(self):
        self.assertEqual(vault_agent_pipe.pipe_descriptor_text(self.sid),
                         f"O:{self.sid}D:P(A;;FA;;;{self.sid})(A;;FA;;;SY)")

    def test_the_fixed_name_is_marked_for_removal(self):
        self.assertEqual(vault_agent_runtime.LEGACY_PIPE_LAST_RELEASE, "1.3.2")


class ListenerTest(PipeTestCase):
    def test_every_instance_has_the_descriptor_and_refuses_remote_clients(self):
        import _winapi

        calls = []
        real = _winapi.CreateNamedPipe

        def spy(*args):
            calls.append(args)
            return real(*args)

        published = vault_agent_runtime.new_ipc_address()
        with mock.patch.object(_winapi, "CreateNamedPipe", spy):
            listener = vault_agent_pipe.PipeListener([published, self.legacy])
            try:
                waiter = threading.Thread(target=lambda: listener.accept().close(), daemon=True)
                waiter.start()
                Client(published).close()
                waiter.join(5)
            finally:
                listener.close()
        self.assertGreaterEqual(len(calls), 3)  # two first instances and the one that replaces the accepted
        for address, open_mode, pipe_mode, *_sizes, attributes in calls:
            self.assertIn(address, (published, self.legacy))
            self.assertTrue(pipe_mode & 0x8, "PIPE_REJECT_REMOTE_CLIENTS is missing")
            self.assertNotEqual(attributes, 0, "no explicit security attributes")
        firsts = [address for address, open_mode, *_rest in calls if open_mode & _winapi.FILE_FLAG_FIRST_PIPE_INSTANCE]
        self.assertEqual(sorted(firsts), sorted([published, self.legacy]))

    def test_a_close_during_an_accept_releases_the_names_when_the_wake_up_arrives(self):
        address = vault_agent_runtime.new_ipc_address()
        listener = vault_agent_pipe.PipeListener([address])
        accepted = []
        waiter = threading.Thread(target=lambda: accepted.append(listener.accept()), daemon=True)
        waiter.start()
        time.sleep(0.2)
        listener.close()
        self.assertTrue(waiter.is_alive())  # as with multiprocessing's listener: the agent wakes it
        Client(address).close()
        waiter.join(5)
        self.assertFalse(waiter.is_alive(), "the wake-up did not end the accept")
        accepted[0].close()
        with self.assertRaises(OSError):
            Client(address)  # no instance of the name is left
        with self.assertRaises(OSError):
            listener.accept()

    def test_a_name_another_process_holds_is_never_shared(self):
        import _winapi

        squatter = _winapi.CreateNamedPipe(self.legacy, _winapi.PIPE_ACCESS_DUPLEX | _winapi.FILE_FLAG_OVERLAPPED,
                                           _winapi.PIPE_TYPE_MESSAGE, 255, 8192, 8192, 0, 0)
        self.addCleanup(_winapi.CloseHandle, squatter)
        with self.assertRaises(OSError):
            vault_agent_pipe.PipeListener([self.legacy])
        published = vault_agent_runtime.new_ipc_address()
        listener = vault_agent_pipe.PipeListener([published, self.legacy], optional={self.legacy})
        self.addCleanup(listener.close)
        self.assertEqual(listener.addresses, [published])
        self.assertIn(self.legacy, listener.skipped)


class AgentPipeTest(PipeTestCase):
    def test_the_agent_publishes_its_new_address_and_listens_on_both_names(self):
        agent, _thread = self.start_agent()
        state = vault_agent_runtime.read_state()
        self.assertTrue(vault_agent_runtime.is_published_address(state["address"]), state["address"])
        self.assertEqual(agent._addresses, [state["address"], self.legacy])
        self.assertEqual(vault_broker_client.ipc_address(), state["address"])
        self.assertIs(vault_broker_client.broker_request("status")["unlocked"], False)

    def test_the_descriptor_read_back_on_both_names_holds_only_the_user_and_system(self):
        self.start_agent()
        published = vault_agent_runtime.read_state()["address"]
        for address in (published, self.legacy):
            with self.subTest(address=address):
                self.assert_private(address)

    def test_a_remote_client_is_refused_on_both_names(self):
        import _winapi

        self.start_agent()
        published = vault_agent_runtime.read_state()["address"]
        for address in (published, self.legacy):
            remote = address.replace(r"\\.\pipe" + "\\", r"\\localhost\pipe" + "\\", 1)
            with self.subTest(address=address):
                with self.assertRaises(OSError) as caught:
                    handle = _winapi.CreateFile(remote, _winapi.GENERIC_READ | _winapi.GENERIC_WRITE, 0, 0,
                                                _winapi.OPEN_EXISTING, 0, 0)
                    _winapi.CloseHandle(handle)
                self.assertEqual(caught.exception.winerror, _winapi.ERROR_ACCESS_DENIED)

    def test_a_silent_client_does_not_block_a_second_one(self):
        with mock.patch.object(vault_agent.VaultAgent, "CHALLENGE_SECONDS", 1.0):
            self.start_agent()
            state = vault_agent_runtime.read_state()
            silent = Client(state["address"])  # connects, never answers the challenge
            self.addCleanup(silent.close)
            started = time.monotonic()
            self.assertIs(self.request(state["address"], state)["result"]["unlocked"], False)
            self.assertLess(time.monotonic() - started, 1.0, "the second client waited for the silent one")
            # The silent client is refused at the time limit: after the challenge the agent closes its end.
            self.assertTrue(silent.poll(5))
            self.assertTrue(silent.recv_bytes().startswith(b"#CHALLENGE#"))
            with self.assertRaises((EOFError, OSError)):
                deadline = time.monotonic() + 5
                while time.monotonic() < deadline:
                    if silent.poll(0.2):
                        silent.recv_bytes()

    def test_a_client_with_the_wrong_key_is_refused_in_its_worker(self):
        _agent, thread = self.start_agent()
        state = vault_agent_runtime.read_state()
        with self.assertRaises(AuthenticationError):
            Client(state["address"], authkey=secrets.token_bytes(32))
        self.assertTrue(thread.is_alive())
        self.assertIs(self.request(state["address"], state)["result"]["unlocked"], False)

    def test_a_client_of_1_0_0_connects_on_the_fixed_name(self):
        self.start_agent()
        state = vault_agent_runtime.read_state()
        # 1.0.0's client: the fixed name, the key and token from the state file, its own request.
        self.assertIs(self.request(self.legacy, state)["result"]["unlocked"], False)

    def test_the_agent_starts_without_the_fixed_name_when_another_process_holds_it(self):
        import _winapi

        squatter = _winapi.CreateNamedPipe(self.legacy, _winapi.PIPE_ACCESS_DUPLEX | _winapi.FILE_FLAG_OVERLAPPED,
                                           _winapi.PIPE_TYPE_MESSAGE, 255, 8192, 8192, 0, 0)
        self.addCleanup(_winapi.CloseHandle, squatter)
        with mock.patch.object(vault_agent, "log_tray") as logged:
            agent, _thread = self.start_agent()
        state = vault_agent_runtime.read_state()
        self.assertEqual(agent._addresses, [state["address"]])
        self.assertIn("fixed pipe", logged.call_args.args[0])
        self.assertIs(vault_broker_client.broker_request("status")["unlocked"], False)

    def test_shutdown_and_a_wake_up_on_the_fixed_name_end_the_accept_loop(self):
        agent, thread = self.start_agent()
        self.assertTrue(agent.shutdown())
        self.assertTrue(agent._wake_accept(self.legacy))  # the tray names the fixed address once the state is gone
        thread.join(5)
        self.assertFalse(thread.is_alive(), "the accept loop did not end")
        self.assertIsNone(vault_agent_runtime.read_state())


if __name__ == "__main__":
    unittest.main()
