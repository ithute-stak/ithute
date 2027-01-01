"""Pinned native Office revision-store schema and explicit V2 access paths.

This manifest has no database or shared-runtime dependency. The existing
Office app and its host embedding never import or apply it.
"""
from hashlib import sha256
from pathlib import Path

# V1 is the existing separately initialized Office store; its table name,
# columns, ownership and encrypted bytes must survive the upgrade.
V1_SOURCES = (
    ("database.py", "bc3cc79ab978e9b8d2413513aae8be901721671560ec1d373f90d13ff8409dea"),
    ("store.py", "2e86a3f815d33891674af79c11e56b7aaef63bafe70e7c91b816c9f61d273484"),
)
SCHEMA = "public"
HISTORY_SCHEMA = "office_version_history"
V2_INDEXES = (
    ("ix_office_v2_library_head", "imail_office_versions", ("owner", "kind", "document", "revision")),
    ("ix_office_v2_library_updated", "imail_office_versions", ("owner", "kind", "created")),
)


def checked_baseline():
    """Require the reviewed V1 source before preparing an independent reference."""
    digest = sha256()
    root = Path(__file__).parent
    for name, expected in V1_SOURCES:
        actual = sha256((root / name).read_bytes()).hexdigest()
        if actual != expected:
            raise ValueError("Pinned Office V1 source has changed")
        digest.update(f"{name}:{expected}\n".encode("ascii"))
    return digest.hexdigest()
