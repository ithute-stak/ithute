from unittest import TestCase
from uuid import uuid4
from pydantic import ValidationError
from ithute_hosting.project_status_contract import StatusReview


class ReviewContract(TestCase):
    def test_exact_status_fields(self):
        review = dict(request_id=str(uuid4()), project_id=str(uuid4()),
                      tenant_id=str(uuid4()), actor_id=str(uuid4()), node_id=str(uuid4()),
                      name="Local", slug="local", runtime="static", hostname=None, domain_id=None,
                      storage_mb=512, memory_mb=256, cpu_millicores=300, pid_limit=64,
                      history_count=1, status="configured", target_status="suspended",
                      updated_at="2027-01-01T00:00:00+00:00")
        self.assertEqual(StatusReview.model_validate(review).model_dump(mode="json"), review)
        for invalid in (dict(review, status="running"), dict(review, target_status="deployed"),
                        dict(review, storage_mb="512"), dict(review, history_count=True),
                        dict(review, request_id=str(uuid4())[0:-1]),
                        dict(review, deploy=True), dict(review, password="fixture")):
            with self.subTest(keys=invalid.keys()), self.assertRaises(ValidationError):
                StatusReview.model_validate(invalid)
