"""Public assembly boundary for the provider-backed edition of iMail."""

from .backend import MailBackend, MailRouters
from .schema import preserve_business_schema

__all__ = ["MailBackend", "MailRouters", "preserve_business_schema"]
