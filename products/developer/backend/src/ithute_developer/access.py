from fastapi import HTTPException


def request_history(auth_request, token):
    try:
        response = auth_request(
            "GET", "/v1/account/developer/access-requests", token=token
        )
    except Exception as exc:
        raise HTTPException(
            status_code=503, detail="Developer requests unavailable"
        ) from exc
    if response.status_code in (401, 403):
        raise HTTPException(
            status_code=response.status_code,
            detail="Ithute Auth authorization required",
        )
    if response.status_code != 200:
        raise HTTPException(status_code=502, detail="Developer requests unavailable")
    return response.json()


def request_access(auth_request, token, payload):
    try:
        response = auth_request(
            "POST",
            "/v1/account/developer/access-requests",
            token=token,
            json_body=payload.model_dump(),
        )
    except Exception as exc:
        raise HTTPException(
            status_code=503, detail="Developer requests unavailable"
        ) from exc
    if response.status_code in (401, 403, 409, 422, 429):
        raise HTTPException(
            status_code=response.status_code, detail="Developer request rejected"
        )
    if response.status_code != 201:
        raise HTTPException(status_code=502, detail="Developer requests unavailable")
    return response.json()


def review_queue(auth_request, token, _upstream):
    return _upstream(
        auth_request("GET", "/v1/admin/developer/access-requests", token=token),
        service="!thute Auth",
    )


def review_decision(auth_request, token, _upstream, request_id, payload):
    return _upstream(
        auth_request(
            "POST",
            f"/v1/admin/developer/access-requests/{request_id}/decision",
            token=token,
            json_body=payload.model_dump(),
        ),
        service="!thute Auth",
    )
