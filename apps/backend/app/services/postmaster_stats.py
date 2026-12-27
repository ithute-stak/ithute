"""Aggregate-only Gmail Postmaster Tools v2 access. No Gmail mailbox scopes."""
from datetime import date, timedelta
from urllib.parse import quote

import httpx

from app.core.config import settings

METRICS = [
    {"name": "spam", "baseMetric": {"standardMetric": "SPAM_RATE"}},
    {"name": "errors", "baseMetric": {"standardMetric": "DELIVERY_ERROR_COUNT"}},
    {"name": "iprejects", "baseMetric": {"standardMetric": "DELIVERY_ERROR_COUNT"},
     "filter": 'error_type = "reject" AND error_reason = "low_ip_reputation"'},
]


async def authorize(client: httpx.AsyncClient) -> tuple[str, str]:
    credentials = dict(client_id=settings.postmaster_client_id,
                       client_secret=settings.postmaster_client_secret,
                       refresh_token=settings.postmaster_refresh_token)
    if not all(credentials.values()):
        return "", "Disconnected"
    try:
        response = await client.post("https://oauth2.googleapis.com/token",
                                     data={**credentials, "grant_type": "refresh_token"})
        response.raise_for_status()
        token = response.json()["access_token"]
        if isinstance(token, str) and token:
            return token, "Connected"
    except (httpx.HTTPError, ValueError, TypeError, KeyError):
        pass
    return "", "Authorization failed"


def google_date(day: date) -> dict:
    return {"year": day.year, "month": day.month, "day": day.day}


def latest(rows: list) -> dict:
    result = {}
    for row in rows:
        metric = row["metric"]
        if metric not in ("spam", "errors", "iprejects"):
            continue
        day = date(**row["date"]).isoformat()
        value = row.get("value", {})
        raw = value.get("doubleValue", value.get("floatValue", value.get("intValue")))
        if raw is None:
            continue
        number = float(raw) if metric == "spam" else int(raw)
        if number < 0 or (metric == "spam" and not 0 <= number <= 1):
            raise ValueError("Invalid Postmaster statistic")
        if metric not in result or day > result[metric]["day"]:
            result[metric] = {"day": day, "value": number}
    return {"status": "Reported" if result else "No data", **result}


async def traffic(client: httpx.AsyncClient, token: str, domain: str, today: date) -> dict:
    url = f"https://gmailpostmastertools.googleapis.com/v2/domains/{quote(domain, safe='')}/domainStats:query"
    period = {"start": google_date(today - timedelta(days=14)), "end": google_date(today - timedelta(days=1))}
    query = {"metricDefinitions": METRICS, "timeQuery": {"dateRanges": {"dateRanges": [period]}},
             "aggregationGranularity": "DAILY", "pageSize": 200}
    rows = []
    try:
        for _ in range(3):
            response = await client.post(url, json=query, headers={"Authorization": f"Bearer {token}"})
            if response.status_code in (403, 404):
                return {"status": "Check domain access"}
            response.raise_for_status()
            page = response.json()
            rows.extend(page.get("domainStats", []))
            if not page.get("nextPageToken"):
                return latest(rows)
            query["pageToken"] = page["nextPageToken"]
    except (httpx.HTTPError, ValueError, OverflowError, TypeError, AttributeError, KeyError):
        pass
    return {"status": "Unavailable"}
