"""Bind the iMail push service to the hosted mailbox infrastructure."""

from app.core.security import decrypt_secret, encrypt_secret, hash_token
from app.services.mail_notifications import push
from app.services.webmail import _close_imap, _imap, _redis, _session_key

DUE = push.DUE
SIGNER = push.SIGNER


class HostedPush(push.PushService):
    """Resolve the host queue and signing key at use time."""

    @property
    def queue_key(self):
        return DUE

    @property
    def signer_key(self):
        return SIGNER


service = HostedPush(
    probe=lambda *args: inbox(*args),
    encrypt=encrypt_secret,
    decrypt=decrypt_secret,
    hash_token=hash_token,
    imap=lambda *args: _imap(*args),
    close_imap=lambda client: _close_imap(client),
    session_key=_session_key,
    redis=lambda: _redis(),
)

# Keep existing imports and provider transport hooks available to callers.
INTERVAL = push.INTERVAL
PROVIDERS = push.PROVIDERS
httpx = push.httpx
origin = push.origin
public_key = push.public_key
arrived = push.arrived
signing_key = service.signing_key
send = service.send
inbox = service.inbox
record_key = service.record_key
register = service.register
revoke = service.revoke
active = service.active
check_one = service.check_one
tick = service.tick
worker = service.worker
lifespan = service.lifespan
browser_push = service.browser_push
