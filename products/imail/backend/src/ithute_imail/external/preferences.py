"""External preferences. Bind a fresh instance to the supplied infrastructure."""

from types import SimpleNamespace

from fastapi import APIRouter, HTTPException

from ..contacts import register_external_contacts
from ..settings import routes, storage


def bind(
    *,
    EXTERNAL_COOKIE,
    ExternalWebmailError,
    WebmailError,
    _profile_key,
    _redis,
    _session_key,
    appearance,
    contact_store,
    save_display_name,
    save_signature,
    session_config,
    sidebar,
    signature,
    call_address=None,
):
    router = APIRouter(
        prefix="/webmail/external", tags=["external-webmail-preferences"]
    )

    ExternalSignature = routes.ExternalSignature
    ExternalIdentity = routes.ExternalIdentity

    def _address(token: str | None) -> str:
        try:
            return session_config(token or "").address
        except ExternalWebmailError as exc:
            raise HTTPException(status_code=401, detail=str(exc)) from exc

    def _failure(exc: WebmailError) -> HTTPException:
        return HTTPException(status_code=503, detail=str(exc))

    def _update_external_display_name(token: str, address: str, value: str) -> None:
        storage.update_external_display_name(
            token,
            address,
            value,
            redis_client=_redis,
            session_key_for=_session_key,
            profile_key_for=_profile_key,
        )

    (
        put_identity,
        get_appearance,
        put_appearance,
        get_sidebar,
        put_sidebar,
        get_signature,
        put_signature,
    ) = routes.register_external(
        router,
        cookie=EXTERNAL_COOKIE,
        _address=lambda token: call_address(token),
        _update_external_display_name=_update_external_display_name,
        appearance=appearance,
        sidebar=sidebar,
        _failure=_failure,
        signature=signature,
        save_signature=save_signature,
        save_display_name=save_display_name,
    )

    get_contacts, put_contact = register_external_contacts(
        router,
        store=contact_store,
        cookie=EXTERNAL_COOKIE,
        address_for=lambda token: call_address(token),
        failure=_failure,
    )

    if call_address is None:
        call_address = _address
    return SimpleNamespace(
        router=router,
        ExternalSignature=ExternalSignature,
        ExternalIdentity=ExternalIdentity,
        _address=_address,
        _failure=_failure,
        _update_external_display_name=_update_external_display_name,
        put_identity=put_identity,
        get_appearance=get_appearance,
        put_appearance=put_appearance,
        get_sidebar=get_sidebar,
        put_sidebar=put_sidebar,
        get_signature=get_signature,
        put_signature=put_signature,
        get_contacts=get_contacts,
        put_contact=put_contact,
    )
