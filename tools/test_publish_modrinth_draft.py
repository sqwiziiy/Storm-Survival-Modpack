#!/usr/bin/env python3
"""Offline safety tests for Modrinth identity and draft recovery behavior."""

from __future__ import annotations

import hashlib
import os
import tempfile
import unittest
import io
from pathlib import Path
from unittest.mock import patch

import publish_modrinth_draft as publisher


class PublisherTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.pack = self.root / "storm-survival-1.0.0+mc1.20.1.mrpack"
        self.pack.write_bytes(b"reviewed release bytes")
        self.sidecar = Path(f"{self.pack}.sha256")
        self.sidecar.write_text("mock", encoding="ascii")
        self.lock = self.root / "lock.json"
        self.lock.write_text("{}", encoding="utf-8")
        self.pack_toml = self.root / "pack.toml"
        self.pack_toml.write_text("", encoding="utf-8")
        self.changelog = self.root / "CHANGELOG.md"
        self.changelog.write_text("## 1.0.0 — Unreleased\n\nInitial release.\n", encoding="utf-8")
        self.project = {
            "id": "SOC4cNtx", "slug": "storm-survival-mentality", "title": "Storm Survival",
            "project_type": "modpack", "status": "draft", "environment": ["client_only"], "team": "team-id",
            "versions": [], "loaders": [], "client_side": "unknown", "server_side": "unknown",
        }
        self.env = patch.dict(os.environ, {
            "MODRINTH_TOKEN": "offline-placeholder", "MODRINTH_PROJECT_ID": "SOC4cNtx",
            "VERSION": "1.0.0", "TAG": "v1.0.0", "FILENAME": self.pack.name,
        })
        self.env.start()
        self.addCleanup(self.env.stop)
        self.metadata = patch.object(publisher, "release_metadata", return_value={
            "version": "1.0.0", "minecraft": "1.20.1", "fabric-loader": "0.19.5"
        })
        self.metadata.start()
        self.addCleanup(self.metadata.stop)
        self.validation = patch.object(publisher, "validate", return_value={"version": "1.0.0"})
        self.validation.start()
        self.addCleanup(self.validation.stop)
        self.sidecar_check = patch.object(publisher, "verify_sidecar")
        self.sidecar_check.start()
        self.addCleanup(self.sidecar_check.stop)

    def api(self, versions):
        project_versions = [item.get("id") for item in versions] if isinstance(versions, list) else []
        project = dict(self.project, versions=project_versions)
        def fake(url, **kwargs):
            if url.endswith("/project/SOC4cNtx"):
                return 200, project
            if url.endswith("/user"):
                return 200, {"id": "user-id"}
            if url.endswith("/team/team-id/members"):
                return 200, [{"user": {"id": "user-id"}, "accepted": True, "permissions": 1}]
            if url.endswith("/version"):
                return 200, versions
            if "/version_file/" in url:
                raise publisher.ModrinthHTTPError(404)
            if kwargs.get("method") == "POST":
                raise AssertionError("unexpected version creation")
            raise AssertionError(f"unexpected API request {url}")
        return fake

    def run_preflight(self, versions):
        with patch.object(publisher, "request", side_effect=self.api(versions)) as request:
            result = publisher.run("preflight", pack_path=self.pack, checksum_path=self.sidecar,
                                   lock_path=self.lock, pack_toml=self.pack_toml,
                                   changelog_path=self.changelog, source_url="https://example.invalid/source")
        self.assertFalse(any(call.kwargs.get("method") == "POST" for call in request.call_args_list))
        return result

    def test_owner_project_id_and_current_slug_are_accepted(self):
        publisher.verify_project(self.project, "SOC4cNtx")

    def test_title_rename_is_diagnostic_not_identity_gate(self):
        project = dict(self.project, title="Storm Survival: Seasons")
        publisher.verify_project(project, "SOC4cNtx")

    def test_wrong_returned_id_is_rejected(self):
        with self.assertRaisesRegex(RuntimeError, "project ID mismatch"):
            publisher.verify_project(dict(self.project, id="other-id"), "SOC4cNtx")

    def test_wrong_project_type_is_rejected(self):
        with self.assertRaisesRegex(RuntimeError, "project_type mismatch"):
            publisher.verify_project(dict(self.project, project_type="mod"), "SOC4cNtx")

    def test_generic_empty_draft_is_accepted_only_with_bootstrap_evidence(self):
        generic = dict(self.project, project_type="project", environment=[], versions=[], loaders=[])
        publisher.verify_project(generic, "SOC4cNtx", bootstrap=True)
        with self.assertRaisesRegex(RuntimeError, "empty first-version"):
            publisher.verify_project(generic, "SOC4cNtx")

    def test_generic_project_with_versions_is_rejected(self):
        generic = dict(self.project, project_type="project", versions=["version-id"])
        with self.assertRaisesRegex(RuntimeError, "explicitly empty"):
            publisher.verify_project(generic, "SOC4cNtx", bootstrap=True)

    def test_generic_non_draft_is_rejected(self):
        generic = dict(self.project, project_type="project", status="approved", versions=[])
        with self.assertRaisesRegex(RuntimeError, "must remain draft"):
            publisher.verify_project(generic, "SOC4cNtx", bootstrap=True)

    def test_generic_wrong_id_is_rejected(self):
        generic = dict(self.project, id="other-id", project_type="project", versions=[])
        with self.assertRaisesRegex(RuntimeError, "project ID mismatch"):
            publisher.verify_project(generic, "SOC4cNtx", bootstrap=True)

    def test_generic_allows_unknown_sides_but_rejects_incompatible_values(self):
        generic = dict(self.project, project_type="project", environment=[], versions=[])
        publisher.verify_project(generic, "SOC4cNtx", bootstrap=True)
        with self.assertRaisesRegex(RuntimeError, "server-side"):
            publisher.verify_project(dict(generic, server_side="required"), "SOC4cNtx", bootstrap=True)

    def test_generic_rejects_contradictory_environment_and_loaders(self):
        generic = dict(self.project, project_type="project", versions=[])
        with self.assertRaisesRegex(RuntimeError, "environment"):
            publisher.verify_project(dict(generic, environment=["server_only"]), "SOC4cNtx", bootstrap=True)
        with self.assertRaisesRegex(RuntimeError, "loader metadata"):
            publisher.verify_project(dict(generic, loaders=["fabric"]), "SOC4cNtx", bootstrap=True)

    def test_draft_status_and_client_only_environment_are_allowed(self):
        publisher.verify_project(self.project, "SOC4cNtx")

    def test_disallowed_project_status_is_rejected(self):
        with self.assertRaisesRegex(RuntimeError, "project status"):
            publisher.verify_project(dict(self.project, status="archived"), "SOC4cNtx")

    def test_disallowed_environment_is_rejected(self):
        with self.assertRaisesRegex(RuntimeError, "project environment mismatch"):
            publisher.verify_project(dict(self.project, environment=["client_and_server"]), "SOC4cNtx")

    def test_missing_upload_permission_is_rejected(self):
        bad = [{"user": {"id": "user-id"}, "accepted": True, "permissions": 0}]
        with patch.object(publisher, "request", side_effect=self.api([])) as request:
            request.side_effect = lambda url, **kwargs: (
                (200, self.project) if url.endswith("/project/SOC4cNtx") else
                (200, {"id": "user-id"}) if url.endswith("/user") else
                (200, bad) if url.endswith("/team/team-id/members") else (200, [])
            )
            with self.assertRaisesRegex(RuntimeError, "UPLOAD_VERSION"):
                publisher.verify_team_access(self.project, "offline-placeholder")

    def test_read_only_preflight_never_posts_and_reports_would_create(self):
        self.assertEqual(self.run_preflight([]), "would-create")

    def test_hash_reconcile_finds_hidden_draft_with_empty_project_aggregate(self):
        payload = self.pack.read_bytes()
        primary = {"primary": True, "filename": self.pack.name, "size": len(payload),
                   "hashes": {"sha512": hashlib.sha512(payload).hexdigest()},
                   "url": "https://cdn.modrinth.com/test"}
        hidden = {"id": "hidden-draft-id", "project_id": "SOC4cNtx", "version_number": "1.0.0",
                  "version_type": "release", "status": "draft", "environment": "client_only",
                  "game_versions": ["1.20.1"], "loaders": ["fabric"], "files": [primary]}
        self.project.update(project_type="project", environment=[], versions=[])
        methods = []

        def fake(url, **kwargs):
            methods.append(kwargs.get("method", "GET"))
            if url.endswith("/project/SOC4cNtx"):
                return 200, self.project
            if url.endswith("/user"):
                return 200, {"id": "user-id"}
            if url.endswith("/team/team-id/members"):
                return 200, [{"user": {"id": "user-id"}, "accepted": True, "permissions": 1}]
            if url.endswith("/project/SOC4cNtx/version"):
                return 200, []
            if "/version_file/" in url and "algorithm=sha1" in url:
                return 200, hidden
            if "/version_file/" in url:
                raise publisher.ModrinthHTTPError(404)
            if url.endswith("/version/hidden-draft-id"):
                return 200, hidden
            raise AssertionError(f"unexpected API request {url}")

        validated = []
        def validate_download(path, lock, pack_toml):
            validated.append(Path(path).read_bytes())
            return {"version": "1.0.0"}

        response = io.BytesIO(payload)
        response.status = 200
        with patch.object(publisher, "request", side_effect=fake):
            with patch.object(publisher, "validate", side_effect=validate_download):
                with patch.object(publisher.urllib.request, "urlopen", return_value=response):
                    result = publisher.run("reconcile", pack_path=self.pack, checksum_path=self.sidecar,
                        lock_path=self.lock, pack_toml=self.pack_toml, changelog_path=self.changelog,
                        source_url="https://example.invalid/source")
        self.assertEqual(result, "identical")
        self.assertEqual(set(methods), {"GET"})
        self.assertEqual(validated, [payload, payload])

    def test_hash_reconcile_404_is_unresolved_and_read_only(self):
        self.project.update(project_type="project", environment=[], versions=[])
        methods = []

        def fake(url, **kwargs):
            methods.append(kwargs.get("method", "GET"))
            if url.endswith("/project/SOC4cNtx"):
                return 200, self.project
            if url.endswith("/user"):
                return 200, {"id": "user-id"}
            if url.endswith("/team/team-id/members"):
                return 200, [{"user": {"id": "user-id"}, "accepted": True, "permissions": 1}]
            if url.endswith("/project/SOC4cNtx/version"):
                return 200, []
            if "/version_file/" in url:
                raise publisher.ModrinthHTTPError(404)
            raise AssertionError(f"unexpected API request {url}")

        with patch.object(publisher, "request", side_effect=fake):
            result = publisher.run("reconcile", pack_path=self.pack, checksum_path=self.sidecar,
                lock_path=self.lock, pack_toml=self.pack_toml, changelog_path=self.changelog,
                source_url="https://example.invalid/source")
        self.assertEqual(result, "unresolved-no-hash-match")
        self.assertEqual(set(methods), {"GET"})
        self.assertEqual(len([m for m in methods if m == "GET"]), 6)

    def test_hash_reconcile_refuses_foreign_project_without_disclosing_details(self):
        foreign = {"id": "foreign-version-id", "project_id": "FOREIGN-PROJECT-ID"}
        output = io.StringIO()
        with patch.object(publisher, "request", side_effect=publisher.ModrinthHTTPError(404)):
            with self.assertRaisesRegex(RuntimeError, "outside the owner-approved project"):
                with patch("sys.stdout", output):
                    publisher.verify_hash_match(foreign, project_id="SOC4cNtx", token="offline-placeholder",
                        pack_path=self.pack, filename=self.pack.name, version="1.0.0", minecraft="1.20.1",
                        sha1=hashlib.sha1(self.pack.read_bytes()).hexdigest(),
                        sha256=hashlib.sha256(self.pack.read_bytes()).hexdigest(),
                        sha512=hashlib.sha512(self.pack.read_bytes()).hexdigest(),
                        lock_path=self.lock, pack_toml=self.pack_toml)
        self.assertNotIn("FOREIGN-PROJECT-ID", output.getvalue())

    def test_hash_lookup_http_403_fails_without_retry(self):
        digest = hashlib.sha512(self.pack.read_bytes()).hexdigest()
        with patch.object(publisher, "request", side_effect=publisher.ModrinthHTTPError(403)) as request:
            with self.assertRaisesRegex(publisher.ModrinthHTTPError, "HTTP 403"):
                publisher.lookup_version_by_hash("offline-placeholder", digest, "sha512")
        request.assert_called_once()

    def test_hash_lookup_retries_transient_server_errors_only(self):
        digest = hashlib.sha512(self.pack.read_bytes()).hexdigest()
        with patch.object(publisher, "request", side_effect=[publisher.ModrinthHTTPError(503), (200, {"id": "v"})]) as request:
            with patch.object(publisher.time, "sleep") as sleep:
                self.assertEqual(publisher.lookup_version_by_hash("offline-placeholder", digest, "sha512"), {"id": "v"})
        self.assertEqual(request.call_count, 2)
        sleep.assert_called_once_with(1)

    def test_hash_lookup_respects_long_retry_after_without_retrying_early(self):
        digest = hashlib.sha512(self.pack.read_bytes()).hexdigest()
        with patch.object(publisher, "request", side_effect=publisher.ModrinthHTTPError(429, "30")) as request:
            with patch.object(publisher.time, "sleep") as sleep:
                with self.assertRaisesRegex(RuntimeError, "Retry-After exceeds"):
                    publisher.lookup_version_by_hash("offline-placeholder", digest, "sha512")
        request.assert_called_once()
        sleep.assert_not_called()

    def test_hash_match_wrong_version_or_status_fails_closed(self):
        payload = self.pack.read_bytes()
        for version, status in (("1.0.1", "draft"), ("1.0.0", "listed")):
            wrong = {"id": "version-id", "project_id": "SOC4cNtx", "version_number": version,
                     "version_type": "release", "status": status, "environment": "client_only",
                     "game_versions": ["1.20.1"], "loaders": ["fabric"], "files": []}
            with self.subTest(version=version, status=status):
                with self.assertRaisesRegex(RuntimeError, "unexpected version/status"):
                    publisher.verify_hash_match(wrong, project_id="SOC4cNtx", token="offline-placeholder",
                        pack_path=self.pack, filename=self.pack.name, version="1.0.0", minecraft="1.20.1",
                        sha1=hashlib.sha1(payload).hexdigest(),
                        sha256=hashlib.sha256(payload).hexdigest(), sha512=hashlib.sha512(payload).hexdigest(),
                        lock_path=self.lock, pack_toml=self.pack_toml)

    def test_reconciled_file_byte_mismatch_is_rejected(self):
        response = io.BytesIO(b"different bytes")
        response.status = 200
        file_info = {"url": "https://cdn.modrinth.com/test"}
        with patch.object(publisher.urllib.request, "urlopen", return_value=response):
            with self.assertRaisesRegex(RuntimeError, "not byte-identical"):
                publisher.download_and_validate_modrinth_file(file_info, self.pack, self.root / "downloaded.mrpack",
                    expected_sha256=hashlib.sha256(self.pack.read_bytes()).hexdigest(),
                    expected_sha512=hashlib.sha512(self.pack.read_bytes()).hexdigest(),
                    lock_path=self.lock, pack_toml=self.pack_toml)

    def test_generic_empty_draft_preflight_uses_explicit_empty_inventories(self):
        self.project.update(project_type="project", environment=[], versions=[])
        self.assertEqual(self.run_preflight([]), "would-create")

    def test_generic_bootstrap_rejects_inventory_mismatch(self):
        self.project.update(project_type="project", environment=[], versions=[])
        version = [{"id": "hidden-version", "project_id": "SOC4cNtx", "version_number": "0.1.0"}]
        with patch.object(publisher, "request", side_effect=self.api(version)):
            with self.assertRaisesRegex(RuntimeError, "not an explicitly empty draft"):
                publisher.run("preflight", pack_path=self.pack, checksum_path=self.sidecar,
                    lock_path=self.lock, pack_toml=self.pack_toml, changelog_path=self.changelog,
                    source_url="https://example.invalid/source")

    def test_malformed_version_inventory_fails_closed(self):
        with patch.object(publisher, "request", side_effect=self.api({"unexpected": "object"})):
            with self.assertRaisesRegex(RuntimeError, "was not an array"):
                publisher.run("preflight", pack_path=self.pack, checksum_path=self.sidecar,
                    lock_path=self.lock, pack_toml=self.pack_toml, changelog_path=self.changelog,
                    source_url="https://example.invalid/source")

    def test_identical_existing_version_is_reused_without_status_change(self):
        data = self.pack.read_bytes()
        version = [{"id": "existing-id", "project_id": "SOC4cNtx", "version_number": "1.0.0",
            "version_type": "release", "environment": "client_only", "game_versions": ["1.20.1"],
            "loaders": ["fabric"], "status": "draft", "files": [{
            "primary": True, "filename": self.pack.name, "size": len(data),
            "hashes": {"sha512": hashlib.sha512(data).hexdigest()}, "url": "https://cdn.modrinth.com/test",
        }]}]
        with patch.object(publisher, "request", side_effect=self.api(version)):
            with patch.object(publisher, "download_and_validate_modrinth_file") as identical:
                self.assertEqual(publisher.run("preflight", pack_path=self.pack, checksum_path=self.sidecar,
                    lock_path=self.lock, pack_toml=self.pack_toml, changelog_path=self.changelog,
                    source_url="https://example.invalid/source"), "identical")
                identical.assert_called_once()

    def test_create_posts_mrpack_metadata_then_reads_back_draft(self):
        payload = self.pack.read_bytes()
        primary = {"primary": True, "filename": self.pack.name, "size": len(payload),
                   "hashes": {"sha512": hashlib.sha512(payload).hexdigest()},
                   "url": "https://cdn.modrinth.com/test"}
        detailed = {"id": "version-id", "project_id": "SOC4cNtx", "version_number": "1.0.0",
                    "version_type": "release", "status": "draft", "environment": "client_only",
                    "game_versions": ["1.20.1"], "loaders": ["fabric"], "files": [primary]}
        initial = dict(self.project, project_type="project", environment=[], versions=[], loaders=[])
        post_project = dict(self.project, project_type="project", environment=[], versions=[])
        project_reads = 0

        def fake(url, **kwargs):
            nonlocal project_reads
            if url.endswith("/project/SOC4cNtx"):
                project_reads += 1
                return 200, initial if project_reads == 1 else post_project
            if url.endswith("/user"):
                return 200, {"id": "user-id"}
            if url.endswith("/team/team-id/members"):
                return 200, [{"user": {"id": "user-id"}, "accepted": True, "permissions": 1}]
            if url.endswith("/project/SOC4cNtx/version"):
                return 200, []
            if "/version_file/" in url:
                raise publisher.ModrinthHTTPError(404)
            if url.endswith("/version") and kwargs.get("method") == "POST":
                data = kwargs["data"]
                self.assertIn(b'"environment":"client_only"', data)
                self.assertIn(b'"loaders":["fabric"]', data)
                self.assertIn(f'filename="{self.pack.name}"'.encode(), data)
                self.assertTrue(data.endswith(payload + b"\r\n--storm-survival-modrinth-upload--\r\n"))
                return 200, detailed
            if url.endswith("/version/version-id"):
                return 200, detailed
            raise AssertionError(f"unexpected API request {url}")

        response = io.BytesIO(payload)
        response.status = 200
        with patch.object(publisher, "request", side_effect=fake):
            with patch.object(publisher.urllib.request, "urlopen", return_value=response) as download:
                self.assertEqual(publisher.run("create", pack_path=self.pack, checksum_path=self.sidecar,
                    lock_path=self.lock, pack_toml=self.pack_toml, changelog_path=self.changelog,
                    source_url="https://example.invalid/source"), "created")
                download.assert_called_once()

    def test_created_version_with_wrong_environment_is_rejected(self):
        with self.assertRaisesRegex(RuntimeError, "version details"):
            publisher.verify_version_metadata({"id": "v", "project_id": "SOC4cNtx", "version_number": "1.0.0",
                "version_type": "release", "status": "draft", "environment": "unknown",
                "game_versions": ["1.20.1"], "loaders": ["fabric"], "files": []},
                project_id="SOC4cNtx", version="1.0.0", minecraft="1.20.1", filename=self.pack.name,
                size=self.pack.stat().st_size, sha512=hashlib.sha512(self.pack.read_bytes()).hexdigest(),
                expected_status="draft")

    def test_conflicting_existing_version_fails_closed(self):
        version = [{"id": "existing-id", "project_id": "SOC4cNtx", "version_number": "1.0.0", "status": "draft", "files": []}]
        with patch.object(publisher, "request", side_effect=self.api(version)):
            with self.assertRaisesRegex(RuntimeError, "conflicting Modrinth version"):
                publisher.run("preflight", pack_path=self.pack, checksum_path=self.sidecar,
                    lock_path=self.lock, pack_toml=self.pack_toml, changelog_path=self.changelog,
                    source_url="https://example.invalid/source")

    def test_existing_file_bytes_are_compared(self):
        payload = self.pack.read_bytes()
        response = io.BytesIO(payload)
        response.status = 200
        file_info = {"url": "https://cdn.modrinth.com/test"}
        with patch.object(publisher.urllib.request, "urlopen", return_value=response):
            publisher.require_modrinth_file_identical(file_info, self.pack,
                expected_sha256=hashlib.sha256(payload).hexdigest(),
                expected_sha512=hashlib.sha512(payload).hexdigest())

    def test_existing_file_byte_mismatch_is_rejected(self):
        response = io.BytesIO(b"different")
        response.status = 200
        with patch.object(publisher.urllib.request, "urlopen", return_value=response):
            with self.assertRaisesRegex(RuntimeError, "not byte-identical"):
                publisher.require_modrinth_file_identical({"url": "https://cdn.modrinth.com/test"}, self.pack,
                    expected_sha256="0" * 64, expected_sha512="0" * 128)


if __name__ == "__main__":
    unittest.main(verbosity=2)
