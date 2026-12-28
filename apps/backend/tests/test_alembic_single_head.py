from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory


LATEST_MIGRATION_HEAD = "0110_hosting_retire"


def test_alembic_has_one_consolidated_head():
    backend = Path(__file__).resolve().parents[1]
    config = Config(str(backend / "alembic.ini"))
    config.set_main_option("script_location", str(backend / "alembic"))
    heads = ScriptDirectory.from_config(config).get_heads()

    assert len(heads) == 1, f"Expected exactly one Alembic head, got: {heads}"
    assert heads == [LATEST_MIGRATION_HEAD], f"Expected current Alembic head {LATEST_MIGRATION_HEAD}, got: {heads}"


def test_office_and_accounting_histories_are_preserved():
    backend = Path(__file__).resolve().parents[1]
    config = Config(str(backend / "alembic.ini"))
    config.set_main_option("script_location", str(backend / "alembic"))
    scripts = ScriptDirectory.from_config(config)
    merge = scripts.get_revision("0109_office_ledger_merge")
    assert set(merge.down_revision) == {"0107_office_cloud", "0108_finance_posting"}
    assert scripts.get_revision("0108_finance_posting").down_revision == "0107_general_ledger"
    for branch in ("0107_general_ledger", "0107_office_cloud"):
        assert scripts.get_revision(branch).down_revision == "0106_imail_accounting"
