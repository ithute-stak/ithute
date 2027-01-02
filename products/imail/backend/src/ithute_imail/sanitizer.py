"""Product-local HTML policy for compose, mobile and webmail."""

import re

import nh3


class MailStyles:
    """Allow simple newsletter formatting without external resources."""

    def __init__(self, allowed_css_properties):
        self.allowed_css_properties = frozenset(allowed_css_properties)

    def sanitize_css(self, style):
        declarations = []
        for item in style[:8192].split(";"):
            key, _, value = item.partition(":")
            key, value = key.strip().lower(), value.strip()
            if key not in self.allowed_css_properties:
                continue
            # No escapes, comments, substitutions or arbitrary functions.
            if re.fullmatch(r"""[a-zA-Z0-9#.,'" %+-]+""", value) or re.fullmatch(
                r"(?:rgb|hsl)a?\([0-9., %+-]+\)", value, re.I
            ):
                declarations.append(f"{key}:{value};")
        return "".join(declarations)


def clean_html(value, *, tags, attributes, allowed=None, css=None, image_schemes=()):
    # nh3 drops exceptions in Python attribute callbacks. Fail the whole
    # operation if a validator rejects an oversized or corrupt attachment.
    errors = []

    def check(tag, name, raw):
        if errors:
            return None
        try:
            if allowed is not None and not allowed(tag, name, raw):
                return None
            if name == "style":
                return css.sanitize_css(raw) if css else None
            if name == "href" and not re.match(r"^(?:https?://|mailto:|#)", raw, re.I):
                return None
            return raw
        except Exception as exc:
            errors.append(exc)
            return None

    cleaned = nh3.clean(
        value,
        tags=set(tags),
        clean_content_tags={"script", "style", "title", "template", "iframe"},
        attributes={tag: set(names) for tag, names in attributes.items()},
        attribute_filter=check,
        url_schemes={"http", "https", "mailto", *image_schemes},
        link_rel=None,
    )
    if errors:
        raise errors[0]
    return cleaned
