"""Ithute providers for the iMail backend. No worker starts at import."""

from app.api.v1 import (
    external_webmail,
    external_webmail_counts,
    external_webmail_events,
    external_webmail_known,
    external_webmail_preferences,
    external_webmail_register,
    external_webmail_rich,
    external_webmail_rich_alias,
    external_webmail_smart,
    office_cloud,
    webmail,
    webmail_compose_tools,
    webmail_connected_accounts,
    webmail_content,
    webmail_drafts_plus,
    webmail_events,
    webmail_migration_center,
    webmail_productivity,
)
from app.core.config import settings
from app.services import imail_ipay, scheduled_mail
from app.services.mail_events import publish_mail_event
from app.services.mail_workflows import MailBackend, MailEvents, MailRouters

mail_backend = MailBackend(
    routers=MailRouters(
        webmail=webmail.router,
        webmail_connected_accounts=webmail_connected_accounts.router,
        webmail_productivity=webmail_productivity.router,
        office_cloud=office_cloud.router,
        webmail_compose_tools=webmail_compose_tools.router,
        webmail_migration_center=webmail_migration_center.router,
        external_webmail_counts=external_webmail_counts.router,
        external_webmail_rich_alias=external_webmail_rich_alias.router,
        external_webmail_smart=external_webmail_smart.router,
        external_webmail=external_webmail.router,
        external_webmail_rich=external_webmail_rich.router,
        external_webmail_known=external_webmail_known.router,
        external_webmail_register=external_webmail_register.router,
        external_webmail_preferences=external_webmail_preferences.router,
        webmail_drafts_plus=webmail_drafts_plus.router,
        webmail_content=webmail_content.router,
        external_webmail_events=external_webmail_events.router,
        webmail_events=webmail_events.router,
    ),
    events=MailEvents(
        settings.webmail_session_cookie_name,
        webmail._scoped_credentials,
        publish_mail_event,
    ),
    services=imail_ipay.lifespan,
    start_scheduler=scheduled_mail.start_scheduled_mail_worker,
)

lifespan = mail_backend.lifespan
after_response = mail_backend.events.after_response
