"""Prepare a self-contained quote from reader-safe markup and this message's images."""
import re

from app.services.webmail import WebmailError
from app.services.webmail_polish import sanitize_html


def compose_quote(markup: str, pictures: dict[str, str]) -> str:
    # The reader has already removed remote sources, source sets, data URLs
    # and events. Recheck every inserted picture with the outbound policy.
    budget = 1_800_000
    slots = 8

    def picture(match):
        nonlocal budget, slots
        data = pictures.get(match[1])
        if not data or len(data) > budget or not slots:
            return ""
        budget -= len(data)
        slots -= 1
        kind = "png" if data.startswith("iVBOR") else "jpeg"
        return f' src="data:image/{kind};base64,{data}"'

    if not markup:
        return ""
    resolved = re.sub(r' src="cid:([a-zA-Z0-9._@+-]{1,180})"', picture, markup)
    if len(resolved) > 1_950_000:
        return ""
    try:
        return sanitize_html(resolved)
    except WebmailError:
        # An invalid MIME part must never prevent reading or replying.
        return sanitize_html(markup)
