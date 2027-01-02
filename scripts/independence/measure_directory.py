"""Measure static Accounting scopes with synthetic memberships and no database."""

import json
from secrets import token_hex
from statistics import median
from time import perf_counter_ns
from uuid import uuid4

from ithute_accounting.access.membership import Directory, Grant, Member
from ithute_accounting.companies.model import Company


def measure(size):
    if not __debug__:
        raise RuntimeError("Assertions required")
    companies = tuple(
        Company(
            id=uuid4(),
            slug=f"fixture-{index}",
            name=f"Fixture {index}",
            currency="LSL",
            timezone="Africa/Maseru",
        )
        for index in range(3)
    )
    members = tuple(
        Member(
            subject=f"fixture-{index}",
            token_sha256=token_hex(32),
            grants=(
                Grant(company_id=companies[0].id, role="viewer"),
                Grant(company_id=companies[1].id, role="clerk"),
            ),
        )
        for index in range(size)
    )
    directory = Directory(companies, members)
    # Include the last member and exercise positive and negative lookups equally
    # across sizes. Directory construction and credentials are outside the timer.
    cases = [
        (members[-1 - index % size].subject, str(company.id), role)
        for index in range(100)
        for company, role in zip(companies, ("viewer", "clerk", None), strict=True)
    ]
    timings = []
    for _ in range(6):
        start = perf_counter_ns()
        for subject, tenant, role in cases:
            scopes = directory.for_subject(subject, tenant)
            if role is None:
                assert scopes == ()
            else:
                (scope,) = scopes
                assert scope.grant.role == role
                assert scope.subject == subject and str(scope.company.id) == tenant
        timings.append((perf_counter_ns() - start) / len(cases) / 1000)
    return {
        "members": size,
        "lookups": len(cases) * len(timings),
        "median_batch_us_per_lookup": round(median(timings), 2),
    }


if __name__ == "__main__":
    for size in (1, 128, 2048):
        print(json.dumps(measure(size)))
