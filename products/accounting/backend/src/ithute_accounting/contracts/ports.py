"""Future adapters must enforce scope and authorization on every operation."""

from typing import Protocol
from uuid import UUID

from ..access.membership import Scope
from .events import SourceEvent


class PostingRepository(Protocol):
    def post_once(self, scope: Scope, event: SourceEvent) -> UUID:
        """Atomically persist a balanced journal, source key and audit entry.

        An identical retry returns the original journal ID. Reject changed
        content under an existing key, unauthorized actors and closed periods.
        """
        ...


class DocumentDelivery(Protocol):
    def request(self, scope: Scope, document_id: UUID, request_id: UUID) -> None:
        """Queue a company-owned document for delivery once, without posting."""
        ...
