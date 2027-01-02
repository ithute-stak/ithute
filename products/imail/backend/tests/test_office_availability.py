"""Connection-free state-machine tests for the optional Office boundary."""

import unittest
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from unittest.mock import Mock

from fastapi import HTTPException
from ithute_imail.identity.office_availability import OfficeAvailability


class OfficeAvailabilityTests(unittest.TestCase):
    def denied(self, availability):
        with self.assertRaises(HTTPException) as error:
            availability.require()
        self.assertEqual(error.exception.status_code, 503)
        self.assertEqual(error.exception.detail, "Office service unavailable")
        self.assertEqual(error.exception.headers, {"Cache-Control": "private, no-store"})

    def test_transient_outage_recovery_without_operation_replay(self):
        office = Mock()
        office.ready.side_effect = [OSError("private fixture"), OSError(), None]
        availability = OfficeAvailability(office)
        availability.startup()
        self.denied(availability)
        availability.require()
        availability.require()
        self.assertEqual(office.ready.call_count, 3)
        self.assertEqual(office.method_calls, [unittest.mock.call.ready()] * 3)

    def test_wrong_schema_is_not_a_startup_availability_error(self):
        office = Mock()
        office.ready.side_effect = ValueError("wrong store")
        availability = OfficeAvailability(office)
        with self.assertRaisesRegex(ValueError, "wrong store"):
            availability.startup()

    def test_wrong_schema_after_outage_is_latched_until_restart(self):
        office = Mock()
        office.ready.side_effect = [OSError(), ValueError("wrong store"), None]
        availability = OfficeAvailability(office)
        availability.startup()
        self.denied(availability)
        self.denied(availability)
        self.assertEqual(office.ready.call_count, 2)
        availability.startup()
        availability.require()
        self.assertEqual(office.ready.call_count, 3)

    def test_configured_schema_error_after_outage_requires_restart(self):
        class MissingTable(Exception):
            pass

        office = Mock()
        office.ready.side_effect = (OSError(), MissingTable(), None)
        availability = OfficeAvailability(office, invalid=(MissingTable,))
        availability.startup()
        self.denied(availability)
        self.denied(availability)
        self.assertEqual(office.ready.call_count, 2)
        availability.startup()
        availability.require()
        self.assertEqual(office.ready.call_count, 3)

    def test_concurrent_requests_share_one_inflight_recovery_probe(self):
        office = Mock()
        availability = OfficeAvailability(office)
        office.ready.side_effect = OSError()
        availability.startup()
        probing, release = Event(), Event()

        def recover():
            probing.set()
            if not release.wait(3):
                raise AssertionError("fixture did not release the probe")

        office.ready.side_effect = recover
        with ThreadPoolExecutor(max_workers=2) as pool:
            work = pool.submit(availability.require)
            try:
                self.assertTrue(probing.wait(3))
                self.denied(availability)
                self.assertEqual(office.ready.call_count, 2)
            finally:
                release.set()
            work.result(timeout=3)
        availability.require()
        self.assertEqual(office.ready.call_count, 2)


if __name__ == "__main__":
    unittest.main()
