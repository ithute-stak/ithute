import imaplib
import json
import secrets
import smtplib
import socket
import ssl
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from time import monotonic
from typing import Any

import redis

from ..inbox.providers import ExternalWebmailError
from .external import ExternalMailboxConfig


@dataclass(frozen=True)
class ExternalConnectionResult:
    token: str
    config: ExternalMailboxConfig
    auto_configured: bool


class ExternalSetupError(ExternalWebmailError):
    def __init__(self, message: str, *, authentication_failed: bool = False):
        super().__init__(message)
        self.authentication_failed = authentication_failed


class _SavedServerUnavailable(ExternalSetupError):
    """Only a failed connection before login permits rediscovery."""


@dataclass(frozen=True)
class ExternalSetup:
    assert_public_host: Callable
    call_known_config: Callable
    call_persist_verified_session: Callable
    call_probe_imap: Callable
    call_probe_smtp: Callable
    redis: Callable
    session_key: Callable
    tls_context: Callable
    call_connect_known_external_account: Callable
    encrypt_secret: Callable
    hash_token: Callable
    mail_exchange_hosts: Callable
    normalized_config: Callable
    provider_candidates: Callable
    settings: Any

    def _probe_timeout(
        self,
    ) -> float:
        configured = float(
            getattr(self.settings, "webmail_transport_timeout_seconds", 10) or 10
        )
        return max(3.0, min(configured, 7.0))

    def _profile_key(self, address: str) -> str:
        normalized = (address or "").strip().lower()
        return f"webmail:external-known:{self.hash_token(normalized)}"

    def _persist_verified_session(self, config: ExternalMailboxConfig) -> str:
        """Create a session and remember only the verified connection profile.

        The password is encrypted in the short-lived session exactly as before, but
        it is never stored in the long-lived known-account profile.
        """
        token = secrets.token_urlsafe(48)
        now = datetime.now(timezone.utc).isoformat()

        session_payload = asdict(config)
        session_payload["password"] = self.encrypt_secret(config.password)
        session_payload["created_at"] = now

        profile_payload = config.public_dict()
        profile_payload["verified_at"] = now

        try:
            client = self.redis()
            pipeline = client.pipeline()
            pipeline.setex(
                self.session_key(token),
                self.settings.webmail_session_ttl_seconds,
                json.dumps(session_payload, separators=(",", ":")),
            )
            pipeline.set(
                self._profile_key(config.address),
                json.dumps(profile_payload, separators=(",", ":")),
            )
            pipeline.execute()
        except redis.RedisError as exc:
            raise ExternalSetupError(
                "External webmail session store is unavailable"
            ) from exc
        return token

    def _known_config(
        self, address: str, password: str, display_name: str
    ) -> ExternalMailboxConfig | None:
        """Load a previously verified external account without storing its password."""
        try:
            raw = self.redis().get(self._profile_key(address))
        except redis.RedisError as exc:
            raise ExternalSetupError(
                "External webmail account registry is unavailable"
            ) from exc

        if not raw:
            return None

        try:
            payload = json.loads(raw)
            return self.normalized_config(
                address=address,
                username=str(payload["username"]),
                password=password,
                display_name=(display_name or str(payload.get("display_name") or "")),
                imap_host=str(payload["imap_host"]),
                imap_port=int(payload["imap_port"]),
                imap_security=str(payload["imap_security"]),
                smtp_host=str(payload["smtp_host"]),
                smtp_port=int(payload["smtp_port"]),
                smtp_security=str(payload["smtp_security"]),
            )
        except (
            KeyError,
            TypeError,
            ValueError,
            json.JSONDecodeError,
            ExternalWebmailError,
        ):
            # A stale or malformed remembered profile must never block recovery.
            # The normal secure discovery path below can verify fresh settings.
            return None

    def connect_known_external_account(
        self,
        *,
        address: str,
        password: str,
        display_name: str = "",
    ) -> ExternalConnectionResult | None:
        """Fast sign-in for an external mailbox that has already been verified."""
        mailbox = (address or "").strip().lower()
        if "@" not in mailbox or mailbox.startswith("@") or mailbox.endswith("@"):
            raise ExternalSetupError("Enter a valid mailbox address")
        if not password:
            raise ExternalSetupError(
                "Mailbox password is required", authentication_failed=True
            )

        known = self.call_known_config(mailbox, password, display_name)
        if known is None:
            return None

        # The registry is shared across devices. A manually entered third-party
        # host is not proof of authorisation to receive another user's password.
        domain = mailbox.rsplit("@", 1)[1]
        if known.imap_host not in {
            domain,
            f"mail.{domain}",
            f"imap.{domain}",
        } or known.smtp_host not in {domain, f"mail.{domain}", f"smtp.{domain}"}:
            trusted_in, trusted_out = self.provider_candidates(mailbox)
            if (
                known.imap_host,
                known.imap_port,
                known.imap_security,
            ) not in trusted_in or (
                known.smtp_host,
                known.smtp_port,
                known.smtp_security,
            ) not in trusted_out:
                raise ExternalSetupError(
                    "Confirm your provider’s servers in manual setup."
                )

        outcome = self.call_probe_imap(
            known.imap_host,
            known.imap_port,
            known.imap_security,
            known.username,
            password,
        )
        if outcome == "ok":
            token = self.call_persist_verified_session(known)
            return ExternalConnectionResult(
                token=token, config=known, auto_configured=True
            )
        if outcome == "uncertain":
            raise ExternalSetupError("Sign-in interrupted. Please try again.")
        if outcome == "auth":
            raise ExternalSetupError(
                "The mailbox password was not accepted. Check the email address and password and try again.",
                authentication_failed=True,
            )
        raise _SavedServerUnavailable(
            "This known mailbox could not reach its saved mail server securely. "
            "Use external mailbox setup once to refresh its server settings."
        )

    def _unique(self, rows):
        result = []
        seen = set()
        for row in rows:
            key = tuple(row)
            if key in seen:
                continue
            seen.add(key)
            result.append(row)
        return result

    def _incoming_candidates(self, address: str, host: str, port: int, security: str):
        domain = address.rsplit("@", 1)[1]
        supplied = []
        if host:
            supplied.append(
                (
                    host.strip().lower(),
                    int(port or 993),
                    (security or "ssl").strip().lower(),
                )
            )

        provider_incoming, _ = self.provider_candidates(address)
        try:
            mx_hosts = self.mail_exchange_hosts(address)[:2]
        except ValueError:
            mx_hosts = ()

        standard = [
            (f"mail.{domain}", 993, "ssl"),
            (f"imap.{domain}", 993, "ssl"),
            (domain, 993, "ssl"),
            (f"mail.{domain}", 143, "starttls"),
            (f"imap.{domain}", 143, "starttls"),
            (domain, 143, "starttls"),
        ]
        mx_candidates = [(mx_host, 993, "ssl") for mx_host in mx_hosts]

        # Keep an explicitly supplied host first, then try provider-aware and
        # standards-compatible fallbacks. Every candidate still passes through the
        # same public-host, TLS-certificate and authentication checks before use.
        return self._unique(supplied + provider_incoming + standard + mx_candidates)

    def _outgoing_candidates(self, address: str, host: str, port: int, security: str):
        domain = address.rsplit("@", 1)[1]
        host_value = (host or "").strip().lower()
        port_value = int(port or 587)
        security_value = (security or "starttls").strip().lower()

        _, provider_outgoing = self.provider_candidates(address)
        try:
            mx_hosts = self.mail_exchange_hosts(address)[:2]
        except ValueError:
            mx_hosts = ()

        standard = [
            *provider_outgoing,
            (f"mail.{domain}", 587, "starttls"),
            (f"smtp.{domain}", 587, "starttls"),
            (domain, 587, "starttls"),
            (f"mail.{domain}", 465, "ssl"),
            (f"smtp.{domain}", 465, "ssl"),
            (domain, 465, "ssl"),
            (f"mail.{domain}", 2525, "starttls"),
            (f"smtp.{domain}", 2525, "starttls"),
        ]
        mx_candidates = [
            candidate
            for mx_host in mx_hosts
            for candidate in ((mx_host, 587, "starttls"), (mx_host, 465, "ssl"))
        ]

        # The old web UI generated mail.<domain>:465/SSL as its default. Prefer
        # the modern/provider-aware submission ports first for that generated
        # value, while still keeping explicitly-entered settings first otherwise.
        looks_like_old_default = (
            host_value == f"mail.{domain}"
            and port_value == 465
            and security_value == "ssl"
        )
        supplied = [(host_value, port_value, security_value)] if host_value else []
        return self._unique(
            (standard + supplied + mx_candidates)
            if looks_like_old_default
            else (supplied + standard + mx_candidates)
        )

    def _probe_imap(
        self, host: str, port: int, security: str, username: str, password: str
    ) -> str:
        self.assert_public_host(host, port)
        authenticating = False
        client = None
        try:
            if security == "ssl":
                client = imaplib.IMAP4_SSL(
                    host,
                    port,
                    ssl_context=self.tls_context(),
                    timeout=self._probe_timeout(),
                )
            elif security == "starttls":
                client = imaplib.IMAP4(host, port, timeout=self._probe_timeout())
                client.starttls(ssl_context=self.tls_context())
            else:
                return "settings"
            authenticating = True
            client.login(username, password)
            return "ok"
        except imaplib.IMAP4.abort:
            return "uncertain" if authenticating else "network"
        except imaplib.IMAP4.error:
            return "auth" if authenticating else "network"
        except (socket.timeout, TimeoutError):
            return "uncertain" if authenticating else "timeout"
        except (OSError, ssl.SSLError, UnicodeError):
            return "uncertain" if authenticating else "network"
        finally:
            if client is not None:
                try:
                    client.logout()
                except Exception:
                    pass

    def _probe_smtp(
        self, host: str, port: int, security: str, username: str, password: str
    ) -> str:
        self.assert_public_host(host, port)
        authenticating = False
        client = None
        try:
            if security == "ssl":
                client = smtplib.SMTP_SSL(
                    host,
                    port,
                    timeout=self._probe_timeout(),
                    context=self.tls_context(),
                )
                client.ehlo()
            elif security == "starttls":
                client = smtplib.SMTP(host, port, timeout=self._probe_timeout())
                client.ehlo()
                client.starttls(context=self.tls_context())
                client.ehlo()
            else:
                return "settings"
            # smtplib.login may replay a rejected password with another method.
            offered = client.esmtp_features.get("auth", "").upper().split()
            for method in ("CRAM-MD5", "PLAIN", "LOGIN"):
                if method in offered:
                    client.user, client.password = username, password
                    authenticating = True
                    client.auth(
                        method,
                        getattr(client, "auth_" + method.lower().replace("-", "_")),
                    )
                    break
            else:
                return "settings"
            return "ok"
        except smtplib.SMTPAuthenticationError:
            return "auth"
        except (socket.timeout, TimeoutError):
            return "uncertain" if authenticating else "timeout"
        except (smtplib.SMTPException, OSError, ssl.SSLError, UnicodeError):
            return "uncertain" if authenticating else "network"
        finally:
            if client is not None:
                try:
                    client.quit()
                except Exception:
                    try:
                        client.close()
                    except Exception:
                        pass

    def connect_external_account(
        self,
        *,
        address: str,
        username: str,
        password: str,
        display_name: str,
        imap_host: str = "",
        imap_port: int = 993,
        imap_security: str = "ssl",
        smtp_host: str = "",
        smtp_port: int = 587,
        smtp_security: str = "starttls",
        manual: bool = False,
    ) -> ExternalConnectionResult:
        mailbox = (address or "").strip().lower()
        if "@" not in mailbox or mailbox.startswith("@") or mailbox.endswith("@"):
            raise ExternalSetupError("Enter a valid external mailbox address")
        login = (username or mailbox).strip()
        if not login:
            login = mailbox
        if not password:
            raise ExternalSetupError(
                "Mailbox password is required", authentication_failed=True
            )

        if manual:
            # Validate both entries before making any connection. Never silently
            # substitute a provider preset or a previously saved server.
            exact = self.normalized_config(
                address=mailbox,
                username=login,
                password=password,
                display_name=display_name,
                imap_host=imap_host,
                imap_port=imap_port,
                imap_security=imap_security,
                smtp_host=smtp_host,
                smtp_port=smtp_port,
                smtp_security=smtp_security,
            )
            incoming = [(exact.imap_host, exact.imap_port, exact.imap_security)]
            outgoing = [(exact.smtp_host, exact.smtp_port, exact.smtp_security)]
        else:
            try:
                known = self.call_connect_known_external_account(
                    address=mailbox,
                    password=password,
                    display_name=display_name,
                )
            except _SavedServerUnavailable:
                known = None
            if known is not None:
                return known

            # MX hosts may only receive mail. Never send credentials to an
            # arbitrary MX target or to a host supplied in an automatic request.
            domain = mailbox.rsplit("@", 1)[1]
            provider_in, provider_out = self.provider_candidates(mailbox)
            incoming = provider_in or [
                row
                for row in self._incoming_candidates(mailbox, "", 993, "ssl")
                if row[0] in {domain, f"mail.{domain}", f"imap.{domain}"}
            ]
            outgoing = provider_out or [
                row
                for row in self._outgoing_candidates(mailbox, "", 587, "starttls")
                if row[0] in {domain, f"mail.{domain}", f"smtp.{domain}"}
            ]

        deadline = monotonic() + 18

        def verify(rows, probe, protocol):
            for host, port, security in rows:
                if not manual and monotonic() >= deadline:
                    break
                try:
                    outcome = probe(host, port, security, login, password)
                except ExternalWebmailError:
                    continue
                if outcome == "ok":
                    return host, port, security
                if outcome == "auth":
                    raise ExternalSetupError(
                        f"{protocol} rejected sign-in. Check the mailbox or app password and server settings.",
                        authentication_failed=True,
                    )
                if outcome == "uncertain":
                    raise ExternalSetupError(
                        f"{protocol} sign-in was interrupted. Please try again."
                    )
            raise ExternalSetupError(
                f"No secure {protocol} connection was found. Enter your provider’s server settings."
            )

        incoming_match = verify(incoming, self.call_probe_imap, "IMAP")
        outgoing_match = verify(outgoing, self.call_probe_smtp, "SMTP")

        config = self.normalized_config(
            address=mailbox,
            username=login,
            password=password,
            display_name=display_name,
            imap_host=incoming_match[0],
            imap_port=incoming_match[1],
            imap_security=incoming_match[2],
            smtp_host=outgoing_match[0],
            smtp_port=outgoing_match[1],
            smtp_security=outgoing_match[2],
        )

        # The probes above have already authenticated both IMAP and SMTP. Do not
        # repeat those network round trips just to create the session. Persist the
        # session and remember the verified profile for future fast sign-ins.
        token = self.call_persist_verified_session(config)

        supplied_matches = (
            (imap_host or "").strip().lower() == incoming_match[0]
            and int(imap_port or 993) == incoming_match[1]
            and (imap_security or "ssl").strip().lower() == incoming_match[2]
            and (smtp_host or "").strip().lower() == outgoing_match[0]
            and int(smtp_port or 587) == outgoing_match[1]
            and (smtp_security or "starttls").strip().lower() == outgoing_match[2]
        )
        return ExternalConnectionResult(
            token=token, config=config, auto_configured=not supplied_matches
        )
