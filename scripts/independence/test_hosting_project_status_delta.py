"""Pure exact-change regression; actual PostgreSQL/Chromium run is separate."""
from copy import deepcopy
import json
from unittest import TestCase
from scripts.independence.hosting_project_status_delta import exact_delta


class ProjectDelta(TestCase):
    def setUp(self):
        self.review = dict(request_id="receipt", project_id="project", tenant_id="tenant",
                           actor_id="owner", node_id="node", name="Fixture", slug="fixture",
                           runtime="static", hostname=None, domain_id=None, storage_mb=512, memory_mb=256,
                           cpu_millicores=300, pid_limit=64, status="configured",
                           target_status="suspended", history_count=1,
                           updated_at="2027-01-01T00:00:00+00:00")
        self.receipt = dict(review=self.review, status="suspended",
                            updated_at="2027-01-01T00:01:00+00:00")
        self.project = {k: self.review[k] for k in ("tenant_id", "node_id", "name", "slug", "runtime",
                         "hostname", "domain_id", "storage_mb", "memory_mb", "cpu_millicores", "pid_limit",
                         "status", "updated_at")}
        self.project.update(id="project", source_repository=None, source_branch="main")
        self.event = dict(id="receipt", resource_id="project", resource="hosting_project",
                          action="hosting.project.status.reviewed", tenant_id="tenant",
                          actor="owner", details=json.dumps(self.receipt))
        self.prior_event = dict(id="created", resource_id="project", resource="hosting_project",
                                action="hosting.project.create", tenant_id="tenant", actor="owner")
        self.projects, self.audit = ("hosting", "hosting_projects"), ("hosting", "hosting_audit")
        self.before = {self.projects: [json.dumps(self.project), '{"id":"foreign","status":"configured"}'],
                       self.audit: [json.dumps(self.prior_event)], ("hosting", "hosting_accounts"): ['{"tenant_id":"tenant"}'],
                       ("hosting", "hosting_databases"): [], ("hosting", "hosting_sources"): []}
        self.after = deepcopy(self.before)
        self.after[self.projects][0] = json.dumps(dict(self.project, status="suspended",
                                                       updated_at=self.receipt["updated_at"]))
        self.after[self.audit].append(json.dumps(self.event))

    def test_exact_delta(self):
        exact_delta(self.before, self.after, self.receipt)

    def test_unrelated_and_existing_records_are_immutable(self):
        for table in self.before:
            modified = deepcopy(self.after)
            modified[table].append('{"id":"unexpected"}')
            with self.subTest(table=table), self.assertRaises(AssertionError):
                exact_delta(self.before, modified, self.receipt)

    def test_all_identity_metadata_and_receipt_values_match(self):
        for key, value in (("storage_mb", 513), ("node_id", "wrong"), ("domain_id", "different"), ("source_branch", "other"),
                           ("status", "configured"), ("updated_at", "2027-01-01T00:02:00+00:00")):
            modified = deepcopy(self.after)
            row = json.loads(modified[self.projects][0])
            row[key] = value
            modified[self.projects][0] = json.dumps(row)
            with self.subTest(key=key), self.assertRaises(AssertionError):
                exact_delta(self.before, modified, self.receipt)
        for key, value in (("actor", "peer"), ("tenant_id", "foreign"), ("resource_id", "other"),
                           ("details", "{}")):
            modified = deepcopy(self.after)
            modified[self.audit][-1] = json.dumps(dict(self.event, **{key: value}))
            with self.subTest(key=key), self.assertRaises(AssertionError):
                exact_delta(self.before, modified, self.receipt)
