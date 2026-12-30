"""V1 offline Maildir rehearsal. No network, live destination or key persistence."""

from contextlib import contextmanager
from dataclasses import dataclass
from hashlib import sha256
import os
from pathlib import Path
import re
import stat
from tempfile import TemporaryDirectory
from threading import Lock
from uuid import UUID

from .runtime import MailboxArchive


@dataclass(frozen=True, repr=False)
class OwnerV1:
    tenant: UUID
    domain: UUID
    creator: UUID
    mailbox: UUID

    def identity(self):
        ids = self.tenant, self.domain, self.creator, self.mailbox
        if any(type(key) is not UUID or not key.int for key in ids):
            raise ValueError("Reviewed hosted mailbox IDs required")
        return "/".join(key.hex for key in ids)


@dataclass(frozen=True, repr=False)
class FileV1:
    name: str
    size: int
    modified_ns: int
    digest: bytes


def _component(value):
    return (
        type(value) is str
        and 0 < len(value.encode()) <= 255
        and value.isprintable()
        and value not in (".", "..")
        and "/" not in value
        and "\\" not in value
    )


@dataclass(frozen=True, repr=False)
class MaildirV1:
    """Independently retained inventory. Folder '' is INBOX. Other folders use Maildir++ names."""

    owner: OwnerV1
    capture: UUID
    folders: tuple[str, ...]
    files: tuple[FileV1, ...]

    def identity(self, entry):
        # Context binds the key's use to one owner, recovery point, path and internal date.
        return f"imail/maildir/v1/{self.owner.identity()}/{self.capture.hex}/{entry.modified_ns}/{entry.name}"

    def inventory(self):
        if (
            type(self.owner) is not OwnerV1
            or type(self.capture) is not UUID
            or not self.capture.int
            or type(self.folders) is not tuple
            or "" not in self.folders
            or type(self.files) is not tuple
            or not self.files
        ):
            raise ValueError("Missing independent Maildir approval")
        self.owner.identity()
        directories = set()
        for folder in self.folders:
            if folder != "" and (
                not _component(folder)
                or not folder.startswith(".")
                or folder.startswith("..")
            ):
                raise ValueError("Invalid Maildir folder")
            if folder:
                directories.add(folder)
            directories.update(
                str(Path(folder) / leaf) for leaf in ("cur", "new", "tmp")
            )
        if len(directories) != 4 * len(self.folders) - 1:
            raise ValueError("Duplicate folder")
        names, unique = {}, set()
        for item in self.files:
            if (
                type(item) is not FileV1
                or type(item.name) is not str
                or type(item.size) is not int
                or item.size < 0
                or type(item.modified_ns) is not int
                or item.modified_ns <= 0
                or type(item.digest) is not bytes
                or len(item.digest) != 32
                or item.name in names
                or item.name in directories
            ):
                raise ValueError("Invalid Maildir inventory")
            parts = item.name.split("/")
            if not all(_component(part) for part in parts):
                raise ValueError("Unsafe Maildir entry")
            folder = parts.pop(0) if len(parts) > 1 and parts[0] in self.folders else ""
            if len(parts) == 2 and parts[0] in ("new", "cur"):
                # A flag change or unread-to-read move cannot create a second copy.
                key = parts[1].split(":", 1)[0].split(",", 1)[0]
                if not key or (folder, key) in unique or not item.size:
                    raise ValueError("Ambiguous Maildir message")
                unique.add((folder, key))
            elif len(parts) != 1 or not re.fullmatch(
                r"(?:dovecot-uidlist|dovecot-uidvalidity(?:\.[0-9a-fA-F]+)?|dovecot-keywords|"
                r"dovecot(?:\.list)?\.index(?:\.(?:cache|log|log\.2|backup))?|"
                r"maildirfolder|maildirsize|subscriptions)",
                parts[0],
            ):
                raise ValueError("Unreviewed metadata or temporary file")
            names[item.name] = item
        if not unique:
            raise ValueError("Expected message evidence")
        for folder, _ in unique:
            uidlist = names.get(str(Path(folder) / "dovecot-uidlist"))
            if uidlist is None or not uidlist.size:
                raise ValueError("Message folder needs its original UID metadata")
        return directories, names, len(unique)


def _verify(root, directories, files):
    # Only the private offline tree is supported. No other process may mutate it.
    remaining = set(directories)
    pending = dict(files)
    if not stat.S_ISDIR(root.lstat().st_mode):
        raise ValueError("Invalid rehearsal root")

    def visit(folder):
        for path in folder.iterdir():
            name = path.relative_to(root).as_posix()
            info = path.lstat()
            if stat.S_ISDIR(info.st_mode) and name in remaining:
                remaining.remove(name)
                visit(path)
                continue
            item = pending.pop(name, None)
            if (
                item is None
                or not stat.S_ISREG(info.st_mode)
                or info.st_nlink != 1
                or info.st_size != item.size
                or info.st_mtime_ns != item.modified_ns
                or sha256(path.read_bytes()).digest() != item.digest
            ):
                raise ValueError("Conflicting Maildir content")

    visit(root)
    if remaining or pending:
        raise ValueError("Incomplete Maildir target")


class _Trial:
    def __init__(self, home, approved):
        self._root = Path(home)
        self._review = approved
        self._lock = Lock()
        self._published = False
        self._closed = False

    @property
    def home(self):
        return str(self._root)

    def verify(self):
        """Recheck the complete private copy before handing it to a batch reviewer."""
        with self._lock:
            if self._closed or not self._published:
                raise ValueError("No staged Maildir to verify")
            directories, files, _ = self._review.inventory()
            _verify(self._root / "Maildir", directories, files)

    def stage(self, owner, archive, entries, *, apply=False):
        """Check the complete encrypted input even on replay. Never patch an existing tree."""
        if (
            type(owner) is not OwnerV1
            or owner != self._review.owner
            or type(archive) is not MailboxArchive
            or type(apply) is not bool
        ):
            raise ValueError("Unapproved Maildir target")
        with self._lock:
            if self._closed or not stat.S_ISDIR(self._root.lstat().st_mode):
                raise ValueError("Expired Maildir rehearsal")
            directories, files, messages = self._review.inventory()
            target = self._root / "Maildir"
            matched = self._published
            if matched:
                _verify(target, directories, files)
            elif os.path.lexists(target):
                raise ValueError("Target already occupied")
            writing = apply and not matched
            with TemporaryDirectory(dir=self._root) as scratch:
                temp = Path(scratch) / "Maildir"
                if writing:
                    temp.mkdir(mode=0o700)
                    for name in sorted(directories):
                        (temp / name).mkdir(mode=0o700)
                pending = dict(files)
                for name, sealed in entries:
                    if (
                        type(name) is not str
                        or name not in pending
                        or type(sealed) is not bytes
                    ):
                        raise ValueError("Duplicate or unexpected encrypted entry")
                    item = pending.pop(name)
                    data = archive.open(self._review.identity(item), sealed)
                    if len(data) != item.size or sha256(data).digest() != item.digest:
                        raise ValueError("Source disagrees with independent inventory")
                    if writing:
                        path = temp / name
                        with path.open("xb") as output:
                            output.write(data)
                        path.chmod(0o600)
                        os.utime(path, ns=(item.modified_ns, item.modified_ns))
                if pending:
                    raise ValueError("Missing encrypted entry")
                if writing:
                    _verify(temp, directories, files)
                    if os.path.lexists(target):
                        raise ValueError("Target changed during rehearsal")
                    temp.rename(target)
                    self._published = True
                elif matched:
                    _verify(target, directories, files)
            return dict(
                messages=messages,
                files=len(files),
                inserted=len(files) if writing else 0,
                matched=len(files) if matched else 0,
            )


@contextmanager
def rehearse(approved):
    """Provide an empty private home only for this rehearsal, then discard the tree."""
    if type(approved) is not MaildirV1:
        raise ValueError("Expected a v1 Maildir inventory")
    approved.inventory()
    with TemporaryDirectory(prefix="imail-drill-") as home:
        trial = _Trial(home, approved)
        try:
            yield trial
        finally:
            with trial._lock:
                trial._closed = True
