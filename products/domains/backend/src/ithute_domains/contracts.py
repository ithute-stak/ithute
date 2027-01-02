"""Compatibility API for the application composition root."""

from .registrar import (
    OPEN_STATUSES,
    _normalize_domain,
    DomainOrderCreate,
    OwnerDomainOrderPatch,
    _out,
    request_order,
    change_order,
)
from .certificates import _certificate_issuer, _certificate_expiry
from .claims import create_claim
from .defaults import desired_package_records, merge_defaults
from .records import (
    _clean_nameservers,
    _next_soa_serial,
    normalize_record_name,
    _canonical_hostname,
    _normalize_mx,
    _normalize_srv,
    _normalize_txt,
    validate_record,
)
from .ownership import (
    normalize_domain,
    new_verification_token,
    token_hash,
    verification_value,
    record_name,
    _normalize_nameservers,
    check_ownership,
    confirm,
)

__all__ = [
    "DomainOrderCreate",
    "OPEN_STATUSES",
    "OwnerDomainOrderPatch",
    "_canonical_hostname",
    "_certificate_expiry",
    "_certificate_issuer",
    "_clean_nameservers",
    "_next_soa_serial",
    "_normalize_domain",
    "_normalize_mx",
    "_normalize_nameservers",
    "_normalize_srv",
    "_normalize_txt",
    "_out",
    "change_order",
    "check_ownership",
    "confirm",
    "create_claim",
    "desired_package_records",
    "merge_defaults",
    "new_verification_token",
    "normalize_domain",
    "normalize_record_name",
    "record_name",
    "request_order",
    "token_hash",
    "validate_record",
    "verification_value",
]
