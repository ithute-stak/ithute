"""Contain failures of an explicitly configured optional Office adapter."""

import logging
from threading import Lock

from fastapi import HTTPException


class OfficeAvailability:
    """Probe readiness, never retry a document operation or bypass ownership."""

    def __init__(self, office, *, transient=(), invalid=()):
        self._office = office
        self._transient = (OSError, *transient)
        self._configuration_errors = (ValueError, *invalid)
        self._lock = Lock()
        self._ready = False
        self._invalid = False

    def startup(self):
        # The core mail store and session store are checked independently.
        # Only connectivity failures are tolerated here. Wrong schemas and
        # other configuration failures still prevent startup as before.
        with self._lock:
            self._ready = self._invalid = False
            try:
                self._office.ready()
            except self._transient:
                logging.getLogger("imail.office").warning(
                    "Optional Office unavailable; mail remains independent"
                )
            else:
                self._ready = True

    @staticmethod
    def unavailable():
        return HTTPException(
            503, "Office service unavailable",
            headers={"Cache-Control": "private, no-store"},
        )

    def require(self):
        # Call only after authenticating and resolving the actual mailbox.
        if self._ready:
            return
        if self._invalid or not self._lock.acquire(blocking=False):
            raise self.unavailable()
        try:
            if self._ready:
                return
            if self._invalid:
                raise self.unavailable()
            try:
                self._office.ready()
            except self._transient:
                raise self.unavailable() from None
            except self._configuration_errors:
                # A store that later proves incompatible must not receive
                # requests. Require an explicit corrected app restart.
                self._invalid = True
                logging.getLogger("imail.office").error(
                    "Optional Office failed configuration validation"
                )
                raise self.unavailable() from None
            self._ready = True
        finally:
            self._lock.release()
