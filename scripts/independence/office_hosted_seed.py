"""Offline v1 hosted-mailbox evidence for sealed, unchanged-scope Office imports."""

from contextlib import ExitStack, contextmanager

from sqlalchemy import text

from ithute_office.cloud.recovery import SealedLibraryV1, frozen_library
from .office_seed import stage
from .source_contract import require_current_target
from .mailbox_authority import HostedOwnerV1 as HostedOwnerV1, verify_projection
from .mailbox_projection import checked_directory as _checked_directory


def _review(seal, approved):
    if type(seal) is not SealedLibraryV1 or type(approved) is not tuple:
        raise ValueError("Sealed history and separate mailbox approvals required")
    seal.validate()
    expected = {owner for owner, *_ in seal.library.heads}
    if len(approved) != len(expected):
        raise ValueError("Incomplete mailbox approvals")
    by_id, addresses, domains, names = {}, set(), {}, {}
    bindings = []
    for item in approved:
        if type(item) is not HostedOwnerV1:
            raise ValueError("Expected hosted mailbox evidence")
        scope = item.scope()
        name = item.address.split("@")[1]
        if (
            scope not in expected
            or item.mailbox in by_id
            or item.address in addresses
            or domains.setdefault(item.domain, (item.tenant, name))
            != (item.tenant, name)
            or names.setdefault(name, item.domain) != item.domain
        ):
            raise ValueError("Ambiguous Office mailbox ownership")
        expected.remove(scope)
        addresses.add(item.address)
        by_id[item.mailbox] = item
        bindings.append((scope, scope, item.address))
    return by_id, tuple(bindings)


@contextmanager
def _stable_evidence(
    db,
    source,
    seal,
    reviewed,
    before,
    after,
    *,
    authority=None,
    records=None,
    captured=None,
):
    """Check separate frozen inputs on entry and again before releasing the savepoint."""
    current = text("SELECT current_database()")

    @contextmanager
    def evidence():
        with ExitStack() as stack:
            names = [db.scalar(current)]
            if records is not None:
                proof = stack.enter_context(authority.begin())
                verify_projection(proof, records)
                names.append(proof.scalar(current))

            # frozen_library checks every retained byte against the independent
            # seal. Inspect chronology on the same snapshot when creators are known.
            with frozen_library(source, seal=seal) as (library_name, rows):
                names.append(library_name)
                if records is not None:
                    starts = {r.owner.scope(): r.mailbox_created for r in records}
                    previous = {}
                    for row in rows:
                        key = row.owner, row.document
                        if (
                            not previous.get(key, starts[row.owner])
                            <= row.created
                            <= captured
                        ):
                            raise ValueError("Office version outside approved lifetime")
                        previous[key] = row.created

            for engine in (before, after):
                names.append(stack.enter_context(_checked_directory(engine, reviewed)))
            if len(set(names)) != len(names):
                raise ValueError("Use distinct frozen databases")
            yield tuple(names)

    # Repeatable-read projections cannot observe a concurrent commit. Close
    # them before rechecking, even for previews and previously imported copies.
    with db.begin_nested():
        with evidence() as initial:
            yield
        with evidence() as final:
            if final != initial:
                raise ValueError("Office evidence sources changed")


def stage_hosted(db, source, seal, approved, before, after, decrypt, *, apply=False):
    """Require both frozen mailbox projections before even a preview or replay."""
    require_current_target(db)
    reviewed, bindings = _review(seal, approved)
    if (
        not db.in_transaction()
        or db.dialect.name != "postgresql"
        or not db.engine.hide_parameters
        or not source.hide_parameters
        or type(apply) is not bool
        or not callable(decrypt)
    ):
        raise ValueError("Caller-owned Office transaction required")
    with _stable_evidence(db, source, seal, reviewed, before, after):
        return stage(db, source, seal, bindings, decrypt, apply=apply)
