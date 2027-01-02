from typing import Literal
from uuid import UUID

from pydantic import model_validator

from ..contracts.trade import Amount
from ..ledger.models import Header


class Movement(Header):
    account_id: UUID
    counterpart_id: UUID
    kind: Literal["deposit", "withdrawal", "transfer", "fee", "interest"]
    amount_minor: Amount

    @model_validator(mode="after")
    def different_accounts(self):
        if self.account_id == self.counterpart_id:
            raise ValueError("Use two different accounts")
        return self
