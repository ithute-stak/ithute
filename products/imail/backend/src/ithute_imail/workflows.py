"""Mount already bound iMail workflows in their compatibility order."""

from .accounts.routes import bind as bind_accounts_routes
from .business.checkout import bind as bind_business_checkout
from .business.routes import bind as bind_business_routes
from .composition import MailBackend, MailRouters, preserve_business_schema
from .composition.routes import install
from .drafts.full import bind as bind_drafts_full
from .external.aliases import bind as bind_external_aliases
from .external.automatic import bind as bind_external_automatic
from .external.compose import bind as bind_external_compose
from .external.counts import bind as bind_external_counts
from .external.events import bind as bind_external_events
from .external.known import bind as bind_external_known
from .external.preferences import bind as bind_external_preferences
from .external.registration import bind as bind_external_registration
from .external.routes import bind as bind_external_routes
from .hosted.intelligence import bind as bind_hosted_intelligence
from .hosted.messages import bind as bind_hosted_messages
from .hosted.reputation import bind as bind_hosted_reputation
from .hosted.session import bind as bind_hosted_session
from .inbox.content import bind as bind_inbox_content
from .migration.connected import bind as bind_migration_connected
from .migration.external import bind as bind_migration_external
from .migration.transfer import bind as bind_migration_transfer
from .notifications.stream import bind as bind_notifications_stream
from .productivity import evidence, ingestion
from .productivity.followups import bind as bind_productivity_followups
from .productivity.mdn import parse_mdn
from .productivity.mdn_attribution import ReceiptAttribution, attribute_receipt
from .productivity.routes import bind as bind_productivity_routes
from .productivity.scheduler import bind as bind_productivity_scheduler
from .runtime import MailEvents, lifespan_for

__all__ = [
    "MailBackend",
    "MailEvents",
    "MailRouters",
    "ReceiptAttribution",
    "attribute_receipt",
    "bind_accounts_routes",
    "bind_business_checkout",
    "bind_business_routes",
    "bind_drafts_full",
    "bind_external_aliases",
    "bind_external_automatic",
    "bind_external_compose",
    "bind_external_counts",
    "bind_external_events",
    "bind_external_known",
    "bind_external_preferences",
    "bind_external_registration",
    "bind_external_routes",
    "bind_hosted_intelligence",
    "bind_hosted_messages",
    "bind_hosted_reputation",
    "bind_hosted_session",
    "bind_inbox_content",
    "bind_migration_connected",
    "bind_migration_external",
    "bind_migration_transfer",
    "bind_notifications_stream",
    "bind_productivity_followups",
    "bind_productivity_routes",
    "bind_productivity_scheduler",
    "evidence",
    "ingestion",
    "install",
    "lifespan_for",
    "parse_mdn",
    "preserve_business_schema",
]
