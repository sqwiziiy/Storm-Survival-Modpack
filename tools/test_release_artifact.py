#!/usr/bin/env python3
"""Exercise immutable release-artifact selection without GitHub API writes."""

from __future__ import annotations

import hashlib
import os
import tempfile
import unittest
import zipfile
from unittest.mock import patch
from pathlib import Path

from release_artifact import get_release, require_identical, select_authoritative
from validate_mrpack import release_metadata


class ReleaseArtifactTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.root = Path(__file__).resolve().parents[1]
        cls.metadata = release_metadata(str(cls.root / "pack.toml"))
        cls.filename = f"storm-survival-{cls.metadata['version']}+mc{cls.metadata['minecraft']}.mrpack"
        cls.lock = cls.root / ".github/release-baselines" / f"{cls.metadata['version']}.json"
        cls.baseline = Path(os.environ["MRPACK_BASELINE"])

    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory(prefix="storm-survival-release-artifact-test-")
        self.addCleanup(self.temp.cleanup)
        self.root_dir = Path(self.temp.name)
        self.fresh = self.root_dir / self.filename
        self.fresh.write_bytes(self.baseline.read_bytes())
        self.output = self.root_dir / "selected"

    def _sidecar(self, pack: Path) -> Path:
        pack.parent.mkdir(parents=True, exist_ok=True)
        sidecar = Path(f"{pack}.sha256")
        sidecar.write_text(f"{hashlib.sha256(pack.read_bytes()).hexdigest()}  {pack.name}\n", encoding="ascii")
        return sidecar

    def _same_content_different_zip(self, source: Path, destination: Path) -> None:
        destination.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(source) as source_zip, zipfile.ZipFile(destination, "w", zipfile.ZIP_DEFLATED) as target:
            for info in source_zip.infolist():
                replacement = zipfile.ZipInfo(info.filename, date_time=(2026, 12, 11, 12, 34, 56))
                replacement.compress_type = zipfile.ZIP_DEFLATED
                replacement.external_attr = info.external_attr
                target.writestr(replacement, source_zip.read(info.filename))

    def test_missing_release_uses_validated_fresh_export(self) -> None:
        selected = select_authoritative(
            self.fresh, self.output, self.filename, self.lock, self.root / "pack.toml", release_exists=False
        )
        self.assertEqual(selected.read_bytes(), self.fresh.read_bytes())
        self.assertEqual(Path(f"{selected}.sha256").read_text(encoding="ascii"), self._sidecar(selected).read_text(encoding="ascii"))

    def test_existing_content_equivalent_zip_is_authoritative(self) -> None:
        existing = self.root_dir / "existing" / self.filename
        self._same_content_different_zip(self.baseline, existing)
        self.assertNotEqual(hashlib.sha256(existing.read_bytes()).hexdigest(), hashlib.sha256(self.fresh.read_bytes()).hexdigest())
        sidecar = self._sidecar(existing)
        selected = select_authoritative(
            self.fresh,
            self.output,
            self.filename,
            self.lock,
            self.root / "pack.toml",
            release_exists=True,
            release_pack=existing,
            release_sidecar=sidecar,
        )
        self.assertEqual(selected.read_bytes(), existing.read_bytes())
        self.assertNotEqual(selected.read_bytes(), self.fresh.read_bytes())

    def test_existing_release_missing_asset_fails_closed(self) -> None:
        with self.assertRaisesRegex(ValueError, "pack asset is missing"):
            select_authoritative(
                self.fresh,
                self.output,
                self.filename,
                self.lock,
                self.root / "pack.toml",
                release_exists=True,
            )

    def test_existing_release_missing_sidecar_fails_closed(self) -> None:
        existing = self.root_dir / "existing" / self.filename
        existing.parent.mkdir(parents=True, exist_ok=True)
        existing.write_bytes(self.baseline.read_bytes())
        with self.assertRaisesRegex(ValueError, "sidecar"):
            select_authoritative(
                self.fresh,
                self.output,
                self.filename,
                self.lock,
                self.root / "pack.toml",
                release_exists=True,
                release_pack=existing,
                release_sidecar=Path(f"{existing}.sha256"),
            )

    def test_conflicting_sidecar_fails_closed(self) -> None:
        existing = self.root_dir / "existing" / self.filename
        existing.parent.mkdir(parents=True, exist_ok=True)
        existing.write_bytes(self.baseline.read_bytes())
        sidecar = self._sidecar(existing)
        sidecar.write_text("0" * 64 + f"  {self.filename}\n", encoding="ascii")
        with self.assertRaisesRegex(ValueError, "checksum sidecar"):
            select_authoritative(
                self.fresh,
                self.output,
                self.filename,
                self.lock,
                self.root / "pack.toml",
                release_exists=True,
                release_pack=existing,
                release_sidecar=sidecar,
            )

    def test_content_equivalence_does_not_replace_byte_identity(self) -> None:
        existing = self.root_dir / "existing" / self.filename
        self._same_content_different_zip(self.baseline, existing)
        with self.assertRaisesRegex(ValueError, "not byte-identical"):
            require_identical(self.fresh, existing)

    @patch("release_artifact._request", return_value=(404, b""))
    def test_only_release_lookup_404_means_absent(self, mocked_request) -> None:
        self.assertIsNone(get_release("owner/repo", f"v{self.metadata['version']}", "test-token"))

    @patch("release_artifact._request", side_effect=RuntimeError("GitHub API request failed with HTTP 403; no artifact was selected"))
    def test_non_404_release_lookup_is_not_absence(self, mocked_request) -> None:
        with self.assertRaisesRegex(RuntimeError, "HTTP 403"):
            get_release("owner/repo", f"v{self.metadata['version']}", "test-token")


if __name__ == "__main__":
    unittest.main(verbosity=2)
