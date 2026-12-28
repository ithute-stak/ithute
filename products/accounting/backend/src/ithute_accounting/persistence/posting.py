from uuid import UUID

from ..access.membership import Scope
from ..contracts.events import SourceEvent
from .repository import transaction


class PostgresPostingRepository:
    """Implementation of contracts.ports.PostingRepository for trusted source adapters."""

    def __init__(self, url):
        self._url = url

    def post_once(self, scope: Scope, event: SourceEvent) -> UUID:
        with transaction(self._url, scope) as books:
            return books.ledger.post_event(event)
