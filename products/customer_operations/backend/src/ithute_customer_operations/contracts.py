"""Compatibility API for the application composition root."""

from .profiles import ProfileUpdate
from .desk import _ticket_number, _incident_out, _ticket_out, _profile_out, CustomerDesk
from .applications import _slug, Applications
from .context import save_context

__all__ = [
    "Applications",
    "CustomerDesk",
    "ProfileUpdate",
    "_incident_out",
    "_profile_out",
    "_slug",
    "_ticket_number",
    "_ticket_out",
    "save_context",
]
