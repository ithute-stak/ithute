"""Wire external sessions, provider discovery and connected accounts per app."""

import json
import ssl
from contextvars import ContextVar
from types import SimpleNamespace

from fastapi import HTTPException
from sqlalchemy import func, literal

from ..accounts import routes as accounts
from ..auth import discovery, external
from ..auth.limits import SecurityControlUnavailable
from ..auth.oauth import ConnectedCredentials
from ..auth.state import MailOAuthError, OAuthState
from ..external import aliases, automatic, compose, known, registration, routes
from ..inbox import providers as inbox
from ..inbox.threads import annotate_thread
from ..persistence.models import (
    ConnectedMailAccount,
    Mailbox,
    MailboxStatus,
    MailSnooze,
)
from ..persistence.repositories import MailboxRepository
from ..standalone.runtime import digest
from . import detection, oauth
from .sessions import COOKIE, current_request
from .transports import Provider, sender


def install(
    api,
    *,
    settings,
    database,
    sessions,
    hosted,
    store,
    security,
    encrypt,
    decrypt,
    session_encrypt,
    session_decrypt,
):
    def redis():
        return store

    def public(host, port):
        return ext._assert_public_host(host, port)

    remote = Provider(settings, public)
    ext = external.ExternalSessions(
        public,
        remote.imap,
        redis,
        remote.smtp,
        session_decrypt,
        session_encrypt,
        digest,
        settings,
        lambda config: ext.test_account(config),
    )
    setup = discovery.ExternalSetup(
        assert_public_host=public,
        call_known_config=lambda *a, **kw: setup._known_config(*a, **kw),
        call_persist_verified_session=lambda config: setup._persist_verified_session(
            config
        ),
        call_probe_imap=lambda *a, **kw: setup._probe_imap(*a, **kw),
        call_probe_smtp=lambda *a, **kw: setup._probe_smtp(*a, **kw),
        redis=redis,
        session_key=ext._session_key,
        tls_context=ssl.create_default_context,
        call_connect_known_external_account=lambda *a, **kw: (
            setup.connect_known_external_account(*a, **kw)
        ),
        encrypt_secret=session_encrypt,
        hash_token=digest,
        mail_exchange_hosts=detection.mail_exchange_hosts,
        normalized_config=ext.normalized_config,
        provider_candidates=detection.provider_candidates,
        settings=settings,
    )
    cookie = COOKIE + "_external"
    mailbox = remote.mailbox

    def send(
        config, to, cc, bcc, subject, body_text, attachments, in_reply_to, references
    ):
        return remote.outgoing.send(
            config,
            to=to,
            cc=cc,
            bcc=bcc,
            subject=subject,
            body_text=body_text,
            attachments=attachments,
            in_reply_to=in_reply_to,
            references=references,
        )

    legacy = routes.bind(
        **security,
        ExternalSetupError=discovery.ExternalSetupError,
        ExternalWebmailError=inbox.ExternalWebmailError,
        attachment=mailbox.attachment,
        connect_external_account=setup.connect_external_account,
        delete_message=mailbox.delete_message,
        delete_session=ext.delete_session,
        folder_counts=mailbox.folder_counts,
        folders=mailbox.folders,
        messages=mailbox.messages,
        move_message=mailbox.move_message,
        read_message=remote.read,
        save_draft=remote.draft,
        send_message=send,
        session_config=ext.session_config,
        set_flags=mailbox.set_flags,
    )
    # Derive hosted domains locally, including suspended addresses. Do not
    # probe external services with credentials for a hosted domain.
    domains = SimpleNamespace(
        id=Mailbox.id,
        ascii_name=func.split_part(Mailbox.address, "@", 2),
        mail_enabled=literal(True),
    )
    smart = automatic.bind(
        Domain=domains,
        Mailbox=Mailbox,
        get_db=database.get_db,
        legacy_external=legacy,
        provider_detection_payload=detection.provider_detection_payload,
        settings=settings,
    )
    shared = {
        "SecurityControlUnavailable": SecurityControlUnavailable,
        "_client_ip": legacy._client_ip,
        "_record_auth_failure": legacy._record_auth_failure,
        "_security_event": legacy._security_event,
        "clear_webmail_login_failures": security["clear_webmail_login_failures"],
        "delete_session": ext.delete_session,
        "get_db": database.get_db,
        "webmail_login_allowed": security["webmail_login_allowed"],
    }
    saved = known.bind(
        **shared,
        EXTERNAL_COOKIE=cookie,
        _failure=legacy._failure,
        connect_known_external_account=setup.connect_known_external_account,
        settings=settings,
    )
    verified = registration.bind(
        **shared,
        _persist_verified_session=setup._persist_verified_session,
        _probe_imap=setup._probe_imap,
        _probe_smtp=setup._probe_smtp,
        normalized_config=ext.normalized_config,
    )
    rich = compose.bind(
        EXTERNAL_COOKIE=cookie,
        ExternalWebmailError=inbox.ExternalWebmailError,
        _attachment_rows=remote.attachments,
        _ensure_folder=inbox._ensure_folder,
        _folder_for=inbox._folder_for,
        _imap=remote.imap,
        _list_folder_names=inbox._list_folder_names,
        _sender_header=sender,
        _smtp=remote.smtp,
        session_config=ext.session_config,
    )
    alias = aliases.bind(
        EXTERNAL_COOKIE=cookie,
        RichDraft=rich.RichDraft,
        RichSend=rich.RichSend,
        save_rich_draft=rich.save_rich_draft,
        send_rich=rich.send_rich,
    )
    for group in (alias, smart, legacy, rich, saved, verified):
        api.include_router(group.router)

    connected = Provider(settings, public, connected=True)

    def binding(config, owner):
        return [
            str(owner),
            config.address.lower(),
            config.imap_host,
            config.imap_port,
            config.imap_security,
            config.smtp_host,
            config.smtp_port,
            config.smtp_security,
        ]

    def encode(config, owner):
        return "imail1:" + encrypt(
            json.dumps([binding(config, owner), config.username, config.password])
        )

    def decode(account):
        try:
            scope, username, password = json.loads(
                decrypt(account.credential_encrypted.removeprefix("imail1:"))
            )
            if scope != binding(account, account.mailbox_id):
                raise ValueError
            return username, password
        except (ValueError, TypeError) as exc:
            raise inbox.ConnectedMailError(
                "Invalid connected mailbox credential"
            ) from exc

    credentials = ConnectedCredentials(
        MailOAuthError,
        connected.imap,
        connected.smtp,
        decrypt,
        encrypt,
        oauth.refresh_access_token,
        decode,
    )
    nonce = ContextVar("oauth_nonce")

    def state_key(value):
        # Bind one-use state to the initiating browser session as well as the mailbox.
        token = current_request.get().cookies.get(COOKIE, "")
        return digest(digest(token) + ":" + value)

    state = OAuthState(redis, state_key, oauth.provider_config)

    def consume(value):
        data = state.consume_state(value)
        request = current_request.get()
        with database.sessions() as db:
            mailbox, _ = bound._hosted_identity(request.cookies.get(COOKIE), db)
        if str(mailbox.id) != data["mailbox_id"]:
            raise MailOAuthError("Authorization belongs to another mailbox")
        nonce.set(data["nonce"])
        return data

    def exchange(provider, code):
        return oauth.exchange_code(provider, code, nonce.get())

    def scoped(token):
        return sessions.selected(token)

    def account(db, mailbox, account_id):
        try:
            owner = MailboxRepository(db, mailbox.tenant_id, mailbox.id)
            item = owner.connected_account(account_id)
        except PermissionError:
            item = None
        if item is None:
            raise HTTPException(404, "Connected account not found")
        return item

    box = connected.mailbox
    bound = accounts.bind(
        ConnectedMailAccount=ConnectedMailAccount,
        ConnectedMailError=inbox.ConnectedMailError,
        EXTERNAL_COOKIE=cookie,
        MailOAuthError=MailOAuthError,
        MailSnooze=MailSnooze,
        Mailbox=Mailbox,
        MailboxStatus=MailboxStatus,
        annotate_thread=annotate_thread,
        begin_oauth=state.begin_oauth,
        call_account=account,
        config_for_account=credentials.config_for_account,
        connected_attachment=box.attachment,
        connected_counts=box.folder_counts,
        connected_delete=box.delete_message,
        connected_folders=box.folders,
        connected_message=box.message,
        connected_messages=box.messages,
        connected_move=box.move_message,
        connected_save_draft=connected.draft,
        connected_send=connected.outgoing.send,
        connected_set_flags=box.set_flags,
        connected_test=credentials.test_account,
        encode_credential=encode,
        consume_state=consume,
        encrypt_secret=encrypt,
        exchange_code=exchange,
        external_session_config=ext.session_config,
        get_db=database.get_db,
        hosted_messages=hosted.messages,
        migration_provider_key=detection.migration_provider_key,
        provider_capabilities=oauth.provider_capabilities,
        provider_detection_payload=detection.provider_detection_payload,
        session_credentials=scoped,
        settings=settings,
    )
    api.include_router(bound.router)
    return ext, remote, connected, credentials
