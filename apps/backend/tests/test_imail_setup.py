from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.api.v1 import domain_onboarding as setup


def test_imail_checks_public_dns_before_provisioning(monkeypatch):
    tenant, domain = uuid4(), uuid4()
    row = SimpleNamespace(dns_mode=setup.DomainDnsMode.platform, mail_enabled=True,
                          status=setup.DomainStatus.pending_verification, ownership_verified_at=None)
    monkeypatch.setattr(setup, "settings", SimpleNamespace(nameserver_1="ns1.example.org", nameserver_2="ns2.example.org"))
    monkeypatch.setattr(setup, "_domain_or_404", lambda db, tid, did: row if (tid, did) == (tenant, domain) else None)
    grants = []
    monkeypatch.setattr(setup, "require_tenant_permission", lambda tid, permission, *_: grants.append((tid, permission)))
    checks = [{"id": key, "status": "healthy"} for key in setup._MAIL_CHECKS]
    ns = next(item for item in checks if item["id"] == "delegation")
    ns["observed"] = ["ns1.example.org.", "NS2.example.org"]
    monkeypatch.setattr(setup, "domain_mail_health", lambda *_: {"checks": checks, "dkim_selector": "mail"})
    calls = []
    monkeypatch.setattr(setup, "create_mailbox", lambda *args: calls.append(args))
    payload = setup.MailboxCreate(domain_id=domain, local_part="info", password="test-only")
    def create():
        setup.imail_create(tenant, domain, payload, None, None)
    with pytest.raises(HTTPException):
        create()
    row.status = setup.DomainStatus.verified
    row.ownership_verified_at = object()
    ns["observed"].append("old.example.org")
    with pytest.raises(HTTPException):
        create()
    ns["observed"].pop()
    for item in checks:
        item["status"] = "pending"
        with pytest.raises(HTTPException):
            create()
        item["status"] = "healthy"
    with pytest.raises(HTTPException):
        setup.imail_create(tenant, uuid4(), payload, None, None)
    assert not calls
    create()
    assert calls == [(tenant, payload, None, None)]
    assert (tenant, "mail.manage") in grants and (tenant, "dns.read") in grants
