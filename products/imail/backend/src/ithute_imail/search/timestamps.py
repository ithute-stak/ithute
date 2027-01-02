from email.utils import parsedate_to_datetime


def message_timestamp(value: str) -> float:
    try:
        dt = parsedate_to_datetime(value)
        if dt.tzinfo is None:
            dt = dt.astimezone()
        return dt.timestamp()
    except Exception:  # noqa: BLE001 - preserve legacy fallback for malformed headers
        return 0.0
