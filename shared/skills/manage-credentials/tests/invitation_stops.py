"""The kept invitation, stopped: the administrator's computer goes off at one of its moments (every save of the record, both
writes, before and after each) and the run is started again. It must end with everything given, once, whatever the moment. The
moments are shared out over test_invitation_stops_a.py to _f.py, which run side by side."""
import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
from unittest import mock

from test_invitation import CRM, GOOGLE, InvitationCase, Stop, invitation
from test_secret_store_store import setUpModule, tearDownModule  # noqa: F401


class Stops(InvitationCase):
    def stop_at(self, n):
        """True when the run was stopped at its nth moment (and then finished); False when it has fewer moments."""
        real_save, real_write, count, person = invitation.save, type(self.admin)._write, [0], f"p{n}"
        record = self.new(person, templates=["t-ops"], relay=[CRM], accounts={GOOGLE: f"p{n}@example.com"})
        step = self.joiner(person, "mac", record["id"])

        def moment():
            count[0] += 1
            if count[0] == n:
                raise Stop

        def save(store, held, **changes):
            moment()
            real_save(store, held, **changes)
            moment()
            return held

        def write(store, *args, **kwargs):
            if store.config["person"] != "alice":
                return real_write(store, *args, **kwargs)
            moment()
            real_write(store, *args, **kwargs)
            moment()
        self.relay.before = self.relay.after = moment
        stopped = False
        with mock.patch.object(invitation, "save", save), mock.patch.object(type(self.admin), "_write", write):
            try:
                self.run_it(record, step)
            except Stop:
                stopped = True
        self.relay.before = self.relay.after = None
        if stopped:
            enrolled = (person, "mac") in self.member("ta", "alice", "laptop").open().policy.computers
            again = step if enrolled else self.joiner(person, "mac", record["id"])
            self.assertEqual(self.run_it(record, again, later=60)["state"], invitation.FINISHED, f"moment {n}")
        self.assertEqual(self.has(person, "mac"), (["t-ops"], False, True, f"p{n}@example.com", True), f"moment {n}")
        return stopped
