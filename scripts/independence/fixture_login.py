"""Use only with a disposable, newly enrolled test account and an in-process client."""

from time import time
from unittest.mock import patch


def fixture_login(client, path, credentials, *, seed=None):
    if seed is None:
        result = client.post(path, json=credentials)
        assert result.status_code == 200
        return result

    import pyotp

    otp = pyotp.TOTP(seed)
    # Use a real step boundary. Pick two distinct synthetic codes, since
    # adjacent intervals can legitimately produce the same six digits.
    boundary = int(time()) // otp.interval * otp.interval
    for _ in range(3):
        previous = otp.at(boundary - 1)
        current = otp.at(boundary)
        if previous != current:
            break
        boundary -= otp.interval
    else:
        raise AssertionError("No distinct adjacent fixture codes")

    # Limit the clock override to factor verification and security events in
    # these synchronous requests. Keep password work, session time and the
    # actual verifier intact, independent of the runner's hashing latency.
    with patch("ithute_shared.security.time", return_value=boundary):
        assert client.post(path, json=credentials).status_code == 401
        expired = client.post(path, json={**credentials, "code": previous})
        assert expired.status_code == 401
        payload = {**credentials, "code": current}
        result = client.post(path, json=payload)
        assert result.status_code == 200
        assert client.post(path, json=payload).status_code == 401
    return result

def configured_fixture_login(product, engine, *, identity=None, security=None, organisations=None):
    """Load actual isolated product settings before connecting the fixture login.

    No environment mapping, secret export, provider discovery, or new schema.
    Keep established session lifetimes and explicitly refuse legacy file
    authentication for the new independent fixture path. The historical
    direct-ProductLogin tests and default compatibility remain separate.
    """
    from ithute_shared.settings import ProductSettings

    prefix = f"ITHUTE_{product.upper()}_PRODUCT_"
    sibling = "billing" if product == "hardware" else "hardware"
    values = {
        prefix + "SESSION_SECONDS": "1800",
        prefix + "SECURITY": str(security is not None).lower(),
        prefix + "SSO": str(identity is not None).lower(),
        prefix + "ORGANISATIONS": str(organisations is not None).lower(),
        prefix + "LEGACY_SESSIONS_FILE": "false",
        f"ITHUTE_{sibling.upper()}_PRODUCT_SECURITY": "not-applicable",
        "DATABASE_URL": "not-a-product-default",
    }
    settings = ProductSettings.load(product, values)
    assert settings.product == product and settings.session_seconds == 1800
    assert not settings.legacy_sessions_file
    login = settings.login(engine, identity=identity, security=security, organisations=organisations)
    assert login.engine is engine and login.product == product
    assert not login.legacy_sessions_file
    return login
