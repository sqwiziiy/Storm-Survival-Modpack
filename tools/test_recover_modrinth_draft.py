#!/usr/bin/env python3
"""Offline fail-closed tests for the pinned V1 recovery inputs."""

from __future__ import annotations

import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import recover_modrinth_draft as recovery


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.pack = self.root / recovery.FILENAME
        self.pack.write_bytes(b"not the release, mocked validation only")
        self.sidecar = Path(f"{self.pack}.sha256")
        self.lock = self.root / "lock.json"
        self.pack_toml = self.root / "pack.toml"

    def test_exact_tag_source_is_accepted(self):
        recovery.check_source_identity(recovery.SOURCE_COMMIT, recovery.SOURCE_COMMIT, True)

    def test_wrong_tag_source_commit_is_rejected(self):
        with self.assertRaisesRegex(RuntimeError, "tag source commit mismatch"):
            recovery.check_source_identity("0" * 40, recovery.SOURCE_COMMIT, True)

    def test_unreachable_tag_is_rejected(self):
        with self.assertRaisesRegex(RuntimeError, "not reachable"):
            recovery.check_source_identity(recovery.SOURCE_COMMIT, recovery.SOURCE_COMMIT, False)

    def test_asset_size_mismatch_is_rejected(self):
        with self.assertRaisesRegex(RuntimeError, "filename or size"):
            recovery.verify_release_asset(self.pack, self.sidecar, self.lock, self.pack_toml)

    def test_asset_hash_and_lock_are_checked_after_sidecar(self):
        self.pack.write_bytes(b"x" * recovery.ARCHIVE_SIZE)
        self.sidecar.write_text(f"{hashlib.sha256(self.pack.read_bytes()).hexdigest()}  {self.pack.name}\n", encoding="ascii")
        with patch.object(recovery, "validate", return_value={"version": "1.0.0"}) as validate:
            with self.assertRaisesRegex(RuntimeError, "SHA-256 differs"):
                recovery.verify_release_asset(self.pack, self.sidecar, self.lock, self.pack_toml)
            validate.assert_not_called()

    def test_mismatched_sidecar_blocks_recovery(self):
        self.pack.write_bytes(b"x" * recovery.ARCHIVE_SIZE)
        self.sidecar.write_text("0" * 64 + f"  {self.pack.name}\n", encoding="ascii")
        with self.assertRaisesRegex(RuntimeError, "sidecar"):
            recovery.verify_release_asset(self.pack, self.sidecar, self.lock, self.pack_toml)


if __name__ == "__main__":
    unittest.main(verbosity=2)
