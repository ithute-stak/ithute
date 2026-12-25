from unittest.mock import Mock

import pytest
from fastapi import HTTPException, Response

from app.api.v1 import external_webmail_smart as api
from app.services import external_webmail as mail
from app.services import external_webmail_setup as setup

CREDS = dict(address="person@example.com", username="", password="test-only", display_name="")


@pytest.fixture
def fake(monkeypatch):
    monkeypatch.setattr(setup, "_known_config", lambda *_: None)
    monkeypatch.setattr(setup, "provider_candidates", lambda _: ([], []))
    monkeypatch.setattr(setup, "mail_exchange_hosts", lambda _: ("mx.unrelated.test",))
    monkeypatch.setattr(mail, "_assert_public_host", lambda *_: None)
    monkeypatch.setattr(setup, "_assert_public_host", lambda *_: None)
    saved = Mock(return_value="session")
    monkeypatch.setattr(setup, "_persist_verified_session", saved)
    incoming, outgoing = Mock(return_value="ok"), Mock(return_value="ok")
    monkeypatch.setattr(setup, "_probe_imap", incoming)
    monkeypatch.setattr(setup, "_probe_smtp", outgoing)
    return incoming, outgoing, saved


def test_automatic_secure_fallback(fake):
    incoming, outgoing, saved = fake
    incoming.side_effect = ["network", "network", "timeout", "ok"]
    outgoing.side_effect = ["network", "network", "network", "ok"]
    result = setup.connect_external_account(**CREDS)
    assert result.config.imap_port == 143 and result.config.imap_security == "starttls"
    assert result.config.smtp_port == 465 and result.config.smtp_security == "ssl"
    saved.assert_called_once_with(result.config)


@pytest.mark.parametrize("result", ["auth", "uncertain"])
@pytest.mark.parametrize("protocol", ["IMAP", "SMTP"])
def test_never_replay_after_login(fake, result, protocol):
    incoming, outgoing, saved = fake
    (incoming if protocol == "IMAP" else outgoing).return_value = result
    with pytest.raises(setup.ExternalSetupError, match=protocol) as error:
        setup.connect_external_account(**CREDS)
    assert error.value.authentication_failed == (result == "auth")
    assert incoming.call_count == 1
    assert outgoing.call_count == int(protocol == "SMTP")
    saved.assert_not_called()


def test_no_mx_credentials_or_partial_session(fake):
    incoming, outgoing, saved = fake
    outgoing.return_value = "network"
    with pytest.raises(setup.ExternalSetupError, match="SMTP"):
        setup.connect_external_account(**CREDS)
    assert all(c.args[0].endswith("example.com") for c in outgoing.call_args_list)
    saved.assert_not_called()


def test_manual_never_substitutes_or_uses_profile(fake, monkeypatch):
    incoming, outgoing, saved = fake
    monkeypatch.setattr(setup, "_known_config", Mock(side_effect=AssertionError))
    outgoing.return_value = "network"
    with pytest.raises(setup.ExternalSetupError, match="SMTP"):
        setup.connect_external_account(**CREDS, manual=True, imap_host="read.provider.test",
                                       smtp_host="send.provider.test", smtp_port=465, smtp_security="ssl")
    assert incoming.call_args.args[0] == "read.provider.test"
    assert outgoing.call_args.args[:3] == ("send.provider.test", 465, "ssl")
    assert outgoing.call_count == 1
    saved.assert_not_called()


def test_hosted_never_discovers(monkeypatch):
    db = Mock()
    monkeypatch.setattr(api.legacy_external, "login", Mock(side_effect=AssertionError))
    assert api.automatic_login(api.legacy_external.ExternalLogin(**CREDS), Mock(), Response(), db).status_code == 204


@pytest.mark.parametrize("status", [401, 422, 429, 503])
def test_setup_only_on_mailbox_failures(monkeypatch, status):
    db = Mock()
    db.scalar.return_value = None
    login = Mock(side_effect=HTTPException(status))
    monkeypatch.setattr(api.legacy_external, "login", login)
    with pytest.raises(HTTPException) as err:
        api.automatic_login(api.legacy_external.ExternalLogin(**CREDS, manual=True, imap_host="ignored.test"),
                            Mock(), Response(), db)
    assert not login.call_args.args[0].imap_host
    assert bool((err.value.headers or {}).get("X-iMail-Setup")) == (status in {401, 422})


def test_smtp_one_auth_method(monkeypatch):
    client = Mock(esmtp_features={"auth": "PLAIN LOGIN"})
    client.auth.side_effect = setup.smtplib.SMTPAuthenticationError(535, b"Rejected")
    monkeypatch.setattr(setup, "_assert_public_host", lambda *_: None)
    monkeypatch.setattr(setup.smtplib, "SMTP_SSL", Mock(return_value=client))
    assert setup._probe_smtp("mail.example.com", 465, "ssl", "user", "test") == "auth"
    client.auth.assert_called_once_with("PLAIN", client.auth_plain)
