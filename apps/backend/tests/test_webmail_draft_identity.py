import pytest

from app.services.webmail_draft_identity import DraftVersion


def test_single_appenduid():
    version = DraftVersion.from_appenduid(b"APPENDUID 42 17")
    assert version == DraftVersion(42, 17)
    version.require_uidvalidity(42)
    with pytest.raises(ValueError, match="mailbox version changed"):
        version.require_uidvalidity(43)


@pytest.mark.parametrize("response", [
    b"42 1:3", b"42 1,2", b"0 1", b"42 0", b"42 4294967296",
    b"42 1 extra", b"", b"42 -1",
])
def test_invalid_appenduid(response):
    with pytest.raises(ValueError):
        DraftVersion.from_appenduid(response)
