import re
from fastapi import HTTPException

QUEUE_ID_RE = re.compile(r"^[A-F0-9]{5,32}$", re.IGNORECASE)


def _queue_id(value: str) -> str:
    clean = value.strip().rstrip("*!")
    if not QUEUE_ID_RE.fullmatch(clean):
        raise HTTPException(status_code=422, detail="Invalid Postfix queue ID")
    return clean.upper()


class DeliveryQueue:
    def __init__(self, request):
        self.request = request

    def queue_list(self) -> dict:
        return self.request("/queue")

    def queue_deferred(self) -> dict:
        return self.request("/queue/deferred")

    def queue_summary(self) -> dict:
        return self.request("/queue/summary")

    def tls_status(self) -> dict:
        return self.request("/tls/status")

    def queue_flush(self) -> dict:
        return self.request("/queue/flush", "POST")

    def queue_retry(self, queue_id: str) -> dict:
        return self.request(f"/queue/items/{queue_id}", "POST")

    def queue_delete(self, queue_id: str) -> dict:
        return self.request(f"/queue/items/{queue_id}", "DELETE")
