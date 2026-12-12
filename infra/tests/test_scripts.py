"""Behavioral checks for deployment safeguards using a fake CLI, not cloud calls."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

INFRA = Path(__file__).resolve().parents[1]
GIT_BASH = Path("C:/Program Files/Git/bin/bash.exe")
BASH = os.environ.get("BASH_EXE") or (str(GIT_BASH) if GIT_BASH.exists() else shutil.which("bash"))


@unittest.skipUnless(BASH, "Bash is required")
class InfrastructureScripts(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="samanvaya-infra-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.state_file = self.root / "state.json"
        self.state_file.write_text("{}")
        self.bin = self.root / "bin"
        self.bin.mkdir()
        mock = INFRA / "tests/fake_gcloud.py"
        python = Path(sys.executable).as_posix()
        for name, extra in (("gcloud", f'"{mock.as_posix()}" '), ("python3", "")):
            wrapper = self.bin / name
            wrapper.write_text(f'#!/usr/bin/env bash\nexec "{python}" {extra}"$@"\n', newline="\n")
            wrapper.chmod(0o755)
        # Small isolated tree for deploy.sh's source/lockfile preflight.
        shutil.copytree(INFRA / "gcp", self.root / "infra/gcp")
        for file in ("apps/web/package-lock.json", "apps/api/uv.lock", "Dockerfile", "infra/cloudbuild.yaml", ".gcloudignore"):
            target = self.root / file
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text("")
        self.env = {**os.environ, "PATH": str(self.bin) + os.pathsep + os.environ["PATH"],
                    "PROJECT_ID": "example-project-123", "REGION": "asia-south1", "FIRESTORE_LOCATION": "asia-south1",
                    "FAKE_GCLOUD_STATE": str(self.state_file), "PYTHONDONTWRITEBYTECODE": "1"}
        for key in ("SERVICE", "REPOSITORY", "EVIDENCE_BUCKET", "BUILD_SOURCE_BUCKET", "GRANT_CALLER_BUILD_ACTAS", "TRIGGER_NAME"):
            self.env.pop(key, None)

    def state(self):
        return json.loads(self.state_file.read_text())

    def seed(self, **values):
        self.state_file.write_text(json.dumps(values))

    def run_script(self, name, success=True):
        result = subprocess.run([BASH, (self.root / "infra/gcp" / name).as_posix()],
                                env=self.env, cwd=self.root, text=True, capture_output=True, timeout=60)
        if success:
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        else:
            self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        return result

    def test_missing_explicit_location_makes_no_cloud_calls(self):
        self.env.pop("FIRESTORE_LOCATION")
        self.run_script("bootstrap.sh", success=False)
        self.assertFalse(self.state().get("calls"))

    def test_disabled_billing_stops_before_any_mutation(self):
        self.seed(billing=False)
        self.run_script("bootstrap.sh", success=False)
        self.assertEqual(len(self.state()["calls"]), 1)
        self.assertEqual(self.state()["calls"][0][:3], ["billing", "projects", "describe"])

    def test_database_location_and_type_mismatch_stop_setup(self):
        for db in ({"locationId": "us-central1", "type": "FIRESTORE_NATIVE"},
                   {"locationId": "asia-south1", "type": "DATASTORE_MODE"}):
            with self.subTest(db=db):
                self.seed(db=db)
                result = self.run_script("bootstrap.sh", success=False)
                self.assertIn("No migration or replacement", result.stderr)
                self.assertFalse(any("create" in c for c in self.state()["calls"]))

    def test_list_failure_is_not_treated_as_missing_resource(self):
        self.seed(fail_prefix=["firestore", "databases", "list"])
        self.run_script("bootstrap.sh", success=False)
        self.assertFalse(any("create" in c for c in self.state()["calls"]))

    def test_initial_setup_and_rerun_preserve_resource_count(self):
        self.run_script("bootstrap.sh")
        first = self.state()
        self.assertEqual(len([c for c in first["calls"] if "create" in c]), 6)
        database_create = next(c for c in first["calls"] if c[:3] == ["firestore", "databases", "create"])
        self.assertIn("--delete-protection", database_create)
        self.run_script("bootstrap.sh")
        second = self.state()
        self.assertEqual(len([c for c in second["calls"] if "create" in c]), 6)
        self.assertEqual(len(second["buckets"]), 2)
        self.assertEqual(len(second["accounts"]), 2)
        for call in second["calls"]:
            if call[:3] in (["storage", "buckets", "create"], ["storage", "buckets", "update"]):
                self.assertIn("--uniform-bucket-level-access", call)
                self.assertIn("--public-access-prevention", call)

    def test_existing_bucket_wrong_project_or_location_is_not_modified(self):
        for number, location in (("999999999999", "ASIA-SOUTH1"), ("123456789012", "US-CENTRAL1")):
            with self.subTest(number=number, location=location):
                self.seed(buckets={"example-project-123-evidence": {"projectNumber": number, "location": location}})
                self.run_script("bootstrap.sh", success=False)
                self.assertFalse(any(c[:3] == ["storage", "buckets", "update"] for c in self.state()["calls"]))

    def test_roles_are_scoped_and_build_cannot_read_evidence(self):
        self.run_script("bootstrap.sh")
        grants = [c for c in self.state()["calls"] if "add-iam-policy-binding" in c]
        self.assertEqual(len(grants), 8)
        project_roles = {next(a for a in c if a.startswith("--role=")) for c in grants if c[0] == "projects"}
        self.assertEqual(project_roles, {"--role=roles/datastore.user", "--role=roles/aiplatform.user",
                                        "--role=roles/run.developer", "--role=roles/logging.logWriter"})
        for c in grants:
            if any("sam-build@" in a for a in c if a.startswith("--member=")):
                self.assertNotIn("gs://example-project-123-evidence", c)
            if "--role=roles/iam.serviceAccountUser" in c:
                self.assertEqual(c[3], "sam-runtime@example-project-123.iam.gserviceaccount.com")
                self.assertEqual(c[:3], ["iam", "service-accounts", "add-iam-policy-binding"])

    def test_optional_actas_grants_only_current_user_on_build_account(self):
        self.env["GRANT_CALLER_BUILD_ACTAS"] = "1"
        self.run_script("bootstrap.sh")
        grants = [c for c in self.state()["calls"] if "--member=user:owner@example.test" in c]
        self.assertEqual(len(grants), 1)
        self.assertEqual(grants[0][3], "sam-build@example-project-123.iam.gserviceaccount.com")

    def test_deploy_explicit_identity_and_private_source_bucket(self):
        self.run_script("deploy.sh")
        call = next(c for c in self.state()["calls"] if c[:2] == ["builds", "submit"])
        self.assertIn("--service-account=projects/example-project-123/serviceAccounts/sam-build@example-project-123.iam.gserviceaccount.com", call)
        self.assertIn("--gcs-source-staging-dir=gs://example-project-123-build-source/source", call)
        self.assertIn("--config=infra/cloudbuild.yaml", call)
        self.assertIn("--region=asia-south1", call)
        self.assertFalse(any("allow-unauthenticated" in a for a in call))

    def test_deploy_missing_lockfile_stops_before_submission(self):
        (self.root / "apps/api/uv.lock").unlink()
        self.run_script("deploy.sh", success=False)
        self.assertFalse(any(c[:2] == ["builds", "submit"] for c in self.state()["calls"]))

    def test_trigger_uses_main_and_explicit_identity_and_refuses_overwrite(self):
        self.env["GITHUB_REPOSITORY_RESOURCE"] = "projects/example-project-123/locations/asia-south1/connections/team/repositories/app"
        self.run_script("create-trigger.sh")
        call = next(c for c in self.state()["calls"] if c[:4] == ["builds", "triggers", "create", "github"])
        self.assertIn("--branch-pattern=^main$", call)
        self.assertIn("--service-account=projects/example-project-123/serviceAccounts/sam-build@example-project-123.iam.gserviceaccount.com", call)
        self.run_script("create-trigger.sh", success=False)
        self.assertEqual(len([c for c in self.state()["calls"] if c[:4] == ["builds", "triggers", "create", "github"]]), 1)


if __name__ == "__main__":
    unittest.main()
