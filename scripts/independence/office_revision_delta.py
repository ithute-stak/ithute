"""Check exact retained ciphertext and precisely one new revision per edit."""


def verify_revision_delta(before, after, expected, *, keep):
    """Return new raw rows; reject a lost, extra or silently rewritten row.

    Rows have the Office version-store order (owner, document, revision,
    kind, created, title, payload). expected maps owner/document to kind.
    """
    def keyed(rows):
        result = {row[:3]: row for row in rows}
        if len(result) != len(rows):
            raise ValueError("Duplicate revision")
        return result

    old, new = keyed(before), keyed(after)
    removed = {(owner, doc, 1) for owner, doc in expected}
    added = {(owner, doc, keep + 1) for owner, doc in expected}
    if not removed <= old.keys() or added & old.keys():
        raise ValueError("Unexpected starting revisions")
    if new.keys() != (old.keys() - removed) | added:
        raise ValueError("Unexpected retained or inserted revisions")
    if any(old[k] != new[k] for k in old.keys() - removed):
        raise ValueError("Existing ciphertext changed")
    result = {key: new[key] for key in added}
    if any(row[3] != expected[key[:2]] or
           not all(isinstance(value, str) and value.startswith("gAAAA")
                   for value in row[-2:])
           for key, row in result.items()):
        raise ValueError("Incorrect new encrypted revision")
    return result
