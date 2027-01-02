"""Verify local unpublished candidate selection and rollback, not deployment.

This controller lives only in a disposable acceptance directory. It starts
no service itself, touches no product database and cannot address a remote
target. Callers retain the authoritative manifests and archive hashes from
the independent builds; neither is trusted from the selected path.
"""
from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
import re
from threading import Lock

from verify_release_candidate import digest_file, safe_name


@dataclass(frozen=True)
class Slot:
    product: str
    revision: str
    manifest: dict
    archive: Path
    digest: str
    extracted: Path

    def identity(self):
        if not re.fullmatch(r"[a-z][a-z_]*", self.product) or not re.fullmatch(
            r"[0-9a-f]{40}", self.revision
        ):
            raise ValueError("Invalid exact candidate identity")
        if self.manifest.get("product") != self.product or self.manifest.get(
            "revision"
        ) != self.revision:
            raise ValueError("Candidate slot identity mismatch")
        return {
            "product": self.product,
            "revision": self.revision,
            "archive_sha256": self.digest,
            "manifest_sha256": sha256(json.dumps(
                self.manifest, sort_keys=True, separators=(",", ":")
            ).encode()).hexdigest(),
        }


    def validate(self):
        identity = self.identity()
        if (self.archive.is_symlink() or not self.archive.is_file()
                or digest_file(self.archive) != self.digest):
            raise ValueError("Candidate archive changed")
        if self.extracted.is_symlink() or not self.extracted.is_dir():
            raise ValueError("Expected private extracted candidate")
        want = self.manifest["files"]
        actual = {}
        for file in self.extracted.rglob("*"):
            relative = file.relative_to(self.extracted).as_posix()
            if relative not in {"web", "wheels"} or not file.is_dir():
                safe_name(relative)
            if file.is_symlink():
                raise ValueError("Linked candidate entry")
            if file.is_dir():
                continue
            if not file.is_file():
                raise ValueError("Unexpected candidate entry")
            actual[relative] = {
                "size": file.stat().st_size,
                "sha256": digest_file(file),
            }
        if actual != want:
            raise ValueError("Extracted candidate changed")
        return identity


class Selection:
    """Single-process CAS rehearsal of selection, with a private local receipt.

    No cross-process or production deployment contract is implied. Every
    switch revalidates the retained kit; a failure leaves the prior receipt
    and both installed artifact trees intact.
    """

    def __init__(self, control: Path, slots):
        if control.exists() or control.is_symlink():
            raise ValueError("Selection control must be new")
        slots = tuple(slots)
        if len(slots) != 2 or len({slot.product for slot in slots}) != 1 or len(
            {slot.revision for slot in slots}
        ) != 2:
            raise ValueError("Two distinct same-product revisions required")
        self._slots = {s.revision: s for s in slots}
        self._identities = {s.revision: s.validate() for s in slots}
        control.mkdir(mode=0o700)
        self._receipt = control / "selected.json"
        self._lock = Lock()

    def _recorded(self):
        if self._receipt.is_symlink():
            raise ValueError("Linked selection receipt")
        if not self._receipt.exists():
            return None
        row = json.loads(self._receipt.read_text())
        if not isinstance(row, dict) or not isinstance(row.get("revision"), str):
            raise ValueError("Selected candidate receipt changed")
        slot = self._slots.get(row["revision"])
        if slot is None or row != self._identities[slot.revision]:
            raise ValueError("Selected candidate receipt changed")
        return slot

    def _validate(self, slot):
        receipt = slot.validate()
        if receipt != self._identities[slot.revision]:
            raise ValueError("Reviewed candidate identity changed")
        return receipt

    def current(self):
        with self._lock:
            slot = self._recorded()
            if slot is not None:
                self._validate(slot)
            return slot

    def activate(self, revision, *, expected):
        with self._lock:
            # The retained receipt must be authentic even if the selected
            # runtime failed. Validate the target, not the broken candidate.
            prior = self._recorded()
            if (prior.revision if prior else None) != expected:
                raise ValueError("Stale candidate selection")
            slot = self._slots.get(revision)
            if slot is None:
                raise ValueError("Unreviewed candidate revision")
            receipt = self._validate(slot)
            staged = self._receipt.with_name("selection.next")
            created = False
            try:
                with staged.open("x") as stream:
                    created = True
                    stream.write(json.dumps(receipt, sort_keys=True) + "\n")
                    stream.flush()
                staged.replace(self._receipt)
            finally:
                if created:
                    staged.unlink(missing_ok=True)
            return receipt.copy()
