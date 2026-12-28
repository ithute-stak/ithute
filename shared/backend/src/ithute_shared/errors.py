from enum import Enum


class AccessError(Enum):
    UNAUTHENTICATED = (401, "Authentication required")
    FORBIDDEN = (403, "Access denied")

    def exception(self):
        return AccessDenied(self)


class AccessDenied(Exception):
    def __init__(self, error: AccessError):
        super().__init__(error.name)
        self.error = error
