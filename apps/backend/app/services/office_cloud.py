"""Register Office storage on the host metadata and preserve service imports."""

from app.core.security import decrypt_secret, encrypt_secret
from app.db.session import Base
from app.services import mail_office

Cell = mail_office.Cell
Document = mail_office.Document
Library = mail_office.Library
Model = mail_office.Model
Page = mail_office.Page
Revision = mail_office.Revision
Snapshot = mail_office.Snapshot
Style = mail_office.Style
KEEP = mail_office.KEEP
MAX_DOCUMENTS = mail_office.MAX_DOCUMENTS

versions = mail_office.register_versions(Base.metadata)
c = versions.c
repository = mail_office.VersionStore(versions, encrypt_secret, decrypt_secret)


def where(owner, request):
    return repository.where(owner, request)


def summary(row):
    return repository.summary(row)


def listing(db, owner, request):
    return repository.listing(db, owner, request)


def history(db, owner, request):
    return repository.history(db, owner, request)


def read(db, owner, request):
    return repository.read(db, owner, request)


def write(db, owner, request):
    return repository.write(db, owner, request)


def remove(db, owner, request):
    return repository.remove(db, owner, request)
