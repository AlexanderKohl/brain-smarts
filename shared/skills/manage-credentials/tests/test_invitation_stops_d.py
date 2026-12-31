"""Moments 4, 10, 16, 22, 28 of the stopped invitation: see invitation_stops.py."""
import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import unittest

from invitation_stops import Stops, setUpModule, tearDownModule  # noqa: F401


class StopTest(Stops):
    def test_every_moment_of_this_share_ends_with_everything_once(self):
        for n in (4, 10, 16, 22, 28):
            if not self.stop_at(n):
                self.assertGreater(n, 10, "an invitation has more moments than this: the stops were not reached")
                break
        else:
            self.fail("the invitation has more moments than the shares cover: add to them")


if __name__ == "__main__":
    unittest.main()
