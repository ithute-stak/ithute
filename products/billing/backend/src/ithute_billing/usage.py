from dataclasses import dataclass, asdict
from uuid import UUID


@dataclass(frozen=True, slots=True)
class Usage:
    tenant: UUID
    mailboxes: int
    domains: int
    allocated_storage_bytes: int
    api_keys: int
    hosted_projects: int
    hosting_storage_bytes: int
    hosting_database_count: int
    hosting_database_storage_bytes: int
    hosting_source_storage_bytes: int

    def metrics(self):
        result = asdict(self)
        del result["tenant"]
        if any(type(value) is not int or value < 0 for value in result.values()):
            raise ValueError("Usage counts must be nonnegative integers")
        return result
