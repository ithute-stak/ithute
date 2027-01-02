"""Ithute bindings and compatibility exports for iMail."""

from fastapi import HTTPException as HTTPException

from app.api.v1.external_webmail import EXTERNAL_COOKIE
from app.services.external_webmail import (
    ExternalWebmailError,
    _redis,
    _session_key,
    session_config,
)
from app.services.external_webmail_setup import _profile_key
from app.services.mail_appearance import SidebarChange as SidebarChange
from app.services.mail_appearance import ThemeChange as ThemeChange
from app.services.mail_appearance import (
    appearance,
    sidebar,
)
from app.services.mail_contacts import ExternalContact as ExternalContact
from app.services.mail_workflows import bind_external_preferences as _bind_preferences
from app.services.webmail import WebmailError, save_display_name
from app.services.webmail_polish import contact_store, save_signature, signature

_bound = _bind_preferences(
    EXTERNAL_COOKIE=EXTERNAL_COOKIE,
    ExternalWebmailError=ExternalWebmailError,
    WebmailError=WebmailError,
    _profile_key=_profile_key,
    _redis=lambda *args, **kwargs: _redis(*args, **kwargs),
    _session_key=_session_key,
    appearance=appearance,
    contact_store=contact_store,
    save_display_name=save_display_name,
    save_signature=save_signature,
    session_config=lambda *args, **kwargs: session_config(*args, **kwargs),
    sidebar=sidebar,
    signature=lambda *args, **kwargs: signature(*args, **kwargs),
    call_address=lambda *args, **kwargs: _address(*args, **kwargs),
)
router = _bound.router
ExternalSignature = _bound.ExternalSignature
ExternalIdentity = _bound.ExternalIdentity
_address = _bound._address
_failure = _bound._failure
_update_external_display_name = _bound._update_external_display_name
put_identity = _bound.put_identity
get_appearance = _bound.get_appearance
put_appearance = _bound.put_appearance
get_sidebar = _bound.get_sidebar
put_sidebar = _bound.put_sidebar
get_signature = _bound.get_signature
put_signature = _bound.put_signature
get_contacts = _bound.get_contacts
put_contact = _bound.put_contact
