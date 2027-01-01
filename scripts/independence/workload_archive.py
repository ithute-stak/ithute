"""Complete and intentionally incomplete *disposable* workload archives.

Call only with newly created engines and the confined runner from rehearse.disposable.
The incomplete archive is never used to start a product service.
"""
from collections import Counter


def validate_partial_snapshot(expected, observed, omitted):
    """The partial archive must differ solely by the intended omitted data."""
    if expected.keys() != observed.keys() or omitted not in expected:
        raise AssertionError("Partial archive schema drift")
    if not expected[omitted] or observed[omitted]:
        raise AssertionError("Expected missing nonempty table data")
    for table in expected.keys() - {omitted}:
        if Counter(expected[table]) != Counter(observed[table]):
            raise AssertionError("Unexpected unrelated data drift in partial archive")
    if observed == expected:
        raise AssertionError("Incomplete archive unexpectedly matched complete source")


def rehearse_partial(fresh, pg, source, prefix, product, audit_table, baseline):
    from .rehearse import snapshot

    if (prefix, product, audit_table) not in {
        ("project_status", "hosting", "hosting_audit"),
        ("cert", "domains", "audit"),
        ("queue_recovery", "mail_operations", "audit"),
        ("customer_claim", "customer_operations", "audit"),
        ("developer_stage", "developer", "audit"),
        ("catalog", "billing", "catalog_proposal_decisions_v1"),
        ("hardware_registration", "hardware", "audit"),
        ("operations_archive", "operations", "audit"),
        ("documents_archive", "business_documents", "imail_activity"),
    }:
        raise ValueError("Expected an explicit disposable fixture mapping")
    # Engines and runner originate solely from the disposable PostgreSQL helper.
    partial_name = prefix + "_partial"
    partial = fresh(partial_name)
    source_name = prefix + "_source"
    try:
        assert source.url.database == source_name and partial.url.database == partial_name
        assert source.url.host == partial.url.host == "127.0.0.1"
        assert source.url.port == partial.url.port
        assert snapshot(source) == baseline
        pg("pg_dump", "-Fc", "--schema=" + product,
           "--exclude-table-data=" + product + "." + audit_table,
           "-f", "incomplete-workload.dump", source_name)
        pg("pg_restore", "-e", "-1", "-d", partial_name, "incomplete-workload.dump")
        validate_partial_snapshot(baseline, snapshot(partial), (product, audit_table))
        assert snapshot(source) == baseline
        with partial.begin() as db:
            # Quarantine the known incomplete fixture database before runtime.
            db.exec_driver_sql(f"REVOKE CONNECT ON DATABASE {partial_name} FROM PUBLIC")
    finally:
        partial.dispose()
    return partial_name
