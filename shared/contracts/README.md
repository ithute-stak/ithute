# API contract v1

The [access failure examples](v1/errors.json) are executable fixtures for both packages. Keep v1 compatible and add a new version for breaking changes. No existing endpoints adopt this contract automatically.

| Case | Response |
| --- | --- |
| Verified caller | Endpoint-defined JSON object for the shared GET client |
| Missing authentication | HTTP 401 with code `unauthenticated` |
| Wrong tenant | HTTP 403 with code `forbidden` |
| Unknown error or mismatched ID | Flutter reports `request_failed` |
| Malformed successful JSON or non-object | Flutter reports `invalid_response` |

Each handled response carries a server-generated `X-Request-ID` of 32 lowercase hexadecimal characters. Access errors repeat this ID in `request_id` alongside a stable `code` and generic `detail`. The fixture ID is illustrative. The client matches header names case-insensitively and checks the ID before interpreting an access error. Products supply user-facing text. No credential, session token, role or tenant assertion travels in this error format.
