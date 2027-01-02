"""Compatibility imports for existing tenant checks."""

from ithute_identity.policy import ROLE_PERMISSIONS, has_permission, select_provider, validate_local_session

__all__ = ["ROLE_PERMISSIONS", "has_permission", "select_provider", "validate_local_session"]
