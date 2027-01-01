from unittest import TestCase
from uuid import uuid4
from pydantic import ValidationError
from ithute_domains.certificate_contract import RenewalIntent


class CertificateContract(TestCase):
    def setUp(self):
        self.intent = dict(request_id=str(uuid4()), domain_id=str(uuid4()), tenant_id=str(uuid4()),
            actor_id=str(uuid4()), name="fixture.invalid", dns_mode="external",
            verified_at="2026-12-31T11:00:00.123456+00:00", zone_revision=4)

    def test_exact_json_roundtrip(self):
        self.assertEqual(RenewalIntent.model_validate(self.intent).model_dump(mode="json"), self.intent)

    def test_refuses_bad_revision_time_and_provider_fields(self):
        for changed in ({"issued": True}, {"token": "synthetic"}, {"zone_revision": True},
                        {"zone_revision": "4"}, {"zone_revision": -1}, {"zone_revision": 2**31},
                        {"verified_at": "today"}, {"dns_mode": "remote"}, {"request_id": "invalid"}):
            with self.subTest(changed=changed), self.assertRaises(ValidationError):
                RenewalIntent.model_validate({**self.intent, **changed})
