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


from app.services.webmail_draft_identity import verify_replacement_target, retire_replaced_draft


class FakeSelectedDrafts:
    capabilities = ("IMAP4rev1", "UIDPLUS")

    def __init__(self):
        self.calls = []
        self.flags = b"\\Draft"
        self.generation = b"42"

    def response(self, name):
        return name, [self.generation]

    def uid(self, command, uid, *args):
        self.calls.append((command, uid, *args))
        if command == "fetch":
            return "OK", [b"1 (UID 17 FLAGS (" + self.flags + b"))"]
        return "OK", [None]


def test_retire_only_previous_uid():
    client = FakeSelectedDrafts()
    assert retire_replaced_draft(client, DraftVersion(42, 17), DraftVersion(42, 18))
    assert client.calls == [
        ("fetch", "17", "(UID FLAGS)"),
        ("store", "17", "+FLAGS.SILENT", r"(\Deleted)"),
        ("expunge", "17"),
    ]


@pytest.mark.parametrize("flags", [b"\\Seen", b"\\Draft \\Deleted", b"\\DraftOther"])
def test_non_draft_never_retired(flags):
    client = FakeSelectedDrafts()
    client.flags = flags
    with pytest.raises(ValueError):
        retire_replaced_draft(client, DraftVersion(42, 17), DraftVersion(42, 18))
    assert all(call[0] == "fetch" for call in client.calls)


def test_generation_mismatch_never_mutates():
    client = FakeSelectedDrafts()
    client.generation = b"43"
    with pytest.raises(ValueError):
        verify_replacement_target(client, DraftVersion(42, 17))
    assert not client.calls


def test_same_uid_never_retired():
    client = FakeSelectedDrafts()
    assert not retire_replaced_draft(client, DraftVersion(42, 17), DraftVersion(42, 17))
    assert not client.calls
