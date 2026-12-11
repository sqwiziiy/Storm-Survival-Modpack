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
        def fake(url, **kwargs):
            if url.endswith("/project/SOC4cNtx"):
                return 200, self.project
            if url.endswith("/user"):
                return 200, {"id": "user-id"}
            if url.endswith("/team/team-id/members"):
                return 200, [{"user": {"id": "user-id"}, "accepted": True, "permissions": 1}]
            if url.endswith("/version"):
                return 200, versions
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

    def test_identical_existing_version_is_reused_without_status_change(self):
        data = self.pack.read_bytes()
        version = [{"project_id": "SOC4cNtx", "version_number": "1.0.0", "status": "draft", "files": [{
            "primary": True, "filename": self.pack.name, "size": len(data),
            "hashes": {"sha512": hashlib.sha512(data).hexdigest()}, "url": "https://cdn.modrinth.com/test",
        }]}]
        with patch.object(publisher, "request", side_effect=self.api(version)):
            with patch.object(publisher, "require_modrinth_file_identical") as identical:
                self.assertEqual(publisher.run("preflight", pack_path=self.pack, checksum_path=self.sidecar,
                    lock_path=self.lock, pack_toml=self.pack_toml, changelog_path=self.changelog,
                    source_url="https://example.invalid/source"), "identical")
                identical.assert_called_once()

    def test_conflicting_existing_version_fails_closed(self):
        version = [{"project_id": "SOC4cNtx", "version_number": "1.0.0", "status": "draft", "files": []}]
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
