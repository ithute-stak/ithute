import re

from fastapi import HTTPException

_DIGEST_REF_RE = re.compile(r"^.+@sha256:([0-9a-f]{64})$")
_COMMIT_RE = re.compile(r"^[0-9a-fA-F]{7,64}$")
_APPROVED_IMAGE_PREFIX = "ghcr.io/ithute-stak/hosted-"


def _validate_image_ref(value: str) -> tuple[str, str]:
    image_ref = value.strip()
    match = _DIGEST_REF_RE.fullmatch(image_ref)
    if not match:
        raise HTTPException(
            status_code=422,
            detail="Deployments require an immutable image reference ending in @sha256:<64 hex characters>",
        )
    if not image_ref.lower().startswith(_APPROVED_IMAGE_PREFIX):
        raise HTTPException(
            status_code=422,
            detail="Deployments require an image from the approved Ithute hosting namespace",
        )
    return image_ref, f"sha256:{match.group(1)}"


def _validate_source_commit(value: str | None) -> str | None:
    if value is None or not value.strip():
        return None
    commit = value.strip()
    if not _COMMIT_RE.fullmatch(commit):
        raise HTTPException(
            status_code=422, detail="source_commit must be a hexadecimal Git commit id"
        )
    return commit.lower()
