from hashlib import sha256
from typing import Literal
from uuid import UUID

from pydantic import Field, SecretStr

from ..companies.model import Company, Contract


class Grant(Contract):
    company_id: UUID
    role: Literal["viewer", "clerk", "approver", "admin", "owner"]


class Member(Contract):
    subject: str = Field(pattern=r"^[A-Za-z0-9_.@-]{1,128}$")
    token_sha256: SecretStr = Field(repr=False)
    grants: tuple[Grant, ...]


class Scope(Contract):
    subject: str
    company: Company
    grant: Grant

    def model_post_init(self, context):
        if self.company.id != self.grant.company_id:
            raise ValueError("Grant belongs to another company")


class Directory:
    def __init__(self, companies: tuple[Company, ...], members: tuple[Member, ...]):
        self._members = {}
        by_id = {company.id: company for company in companies}
        self._by_subject = {}
        for member in members:
            key = member.token_sha256.get_secret_value()
            if len(key) != 64 or any(c not in "0123456789abcdef" for c in key):
                raise ValueError("Invalid credential fingerprint")
            if key in self._members or member.subject in self._by_subject:
                raise ValueError("Duplicate credential or subject")
            scopes = {}
            for grant in member.grants:
                cid = grant.company_id
                if cid not in by_id or cid in scopes:
                    raise ValueError("Unknown or duplicate company grant")
                scopes[cid] = Scope(
                    subject=member.subject, company=by_id[cid], grant=grant
                )
            self._members[key] = tuple(scopes.values())
            # Only the static configuration is indexed. Database grants continue
            # to be resolved by DatabaseDirectory at request time.
            self._by_subject[member.subject] = {
                str(cid): scope for cid, scope in scopes.items()
            }

    def for_subject(self, subject, tenant):
        if not isinstance(subject, str) or not isinstance(tenant, str):
            return ()
        grants = self._by_subject.get(subject)
        scope = grants.get(tenant) if grants else None
        return (scope,) if scope is not None else ()

    def resolve(self, token: str) -> tuple[Scope, ...] | None:
        if (
            not 32 <= len(token) <= 512
            or not token.isascii()
            or not token.isprintable()
            or " " in token
        ):
            return None
        return self._members.get(sha256(token.encode()).hexdigest())
