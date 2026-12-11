#!/usr/bin/env python3
"""Positive and negative tests for the selected reviewed content lock."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
import zipfile
from pathlib import Path

from validate_mrpack import release_metadata, validate


class MrpackValidatorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.baseline = Path(os.environ["MRPACK_BASELINE"])
        cls.root = Path(__file__).resolve().parents[1]
        metadata = release_metadata(str(cls.root / "pack.toml"))
        cls.lock = cls.root / ".github/release-baselines" / f"{metadata['version']}.json"
        cls.lock_data = json.loads(cls.lock.read_text(encoding="utf-8"))
        cls.pack = cls.root / "pack.toml"

    def _mutated(self, name: str, mutation) -> Path:
        directory = Path(tempfile.mkdtemp(prefix="storm-survival-validator-test-"))
        output = directory / name
        with zipfile.ZipFile(self.baseline) as source, zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as target:
            for info in source.infolist():
                if mutation(info.filename, source.read(info.filename), target):
                    continue
        self.addCleanup(lambda: __import__("shutil").rmtree(directory, ignore_errors=True))
        return output

    def test_approved_baseline_passes(self) -> None:
        result = validate(str(self.baseline), str(self.lock), str(self.pack))
        self.assertEqual(result["downloads"], self.lock_data["archive"]["download_count"])
        self.assertEqual(result["overrides"], self.lock_data["archive"]["override_count"])

    def test_changed_config_fails(self) -> None:
        changed = False

        def mutate(name, data, target):
            nonlocal changed
            if name == "overrides/config/cinematicweather.json":
                target.writestr(name, data + b"\n")
                changed = True
            else:
                target.writestr(name, data)
            return True

        archive = self._mutated("changed-config.mrpack", mutate)
        self.assertTrue(changed)
        with self.assertRaisesRegex(ValueError, "override mismatch"):
            validate(str(archive), str(self.lock), str(self.pack))

    def test_changed_manifest_fails(self) -> None:
        def mutate(name, data, target):
            if name == "modrinth.index.json":
                manifest = json.loads(data)
                manifest["versionId"] = "1.0.1"
                data = json.dumps(manifest).encode()
            target.writestr(name, data)
            return True

        archive = self._mutated("changed-manifest.mrpack", mutate)
        with self.assertRaisesRegex(ValueError, "manifest differs"):
            validate(str(archive), str(self.lock), str(self.pack))

    def test_unexpected_file_fails(self) -> None:
        def mutate(name, data, target):
            target.writestr(name, data)
            if name == "modrinth.index.json":
                target.writestr("overrides/private-test.txt", b"extra")
            return True

        archive = self._mutated("unexpected-file.mrpack", mutate)
        with self.assertRaisesRegex(ValueError, "archive member mismatch"):
            validate(str(archive), str(self.lock), str(self.pack))

    def test_missing_notice_fails(self) -> None:
        def mutate(name, data, target):
            if name != "overrides/licenses/FARMLAND-COMPAT-MIT.txt":
                target.writestr(name, data)
            return True

        archive = self._mutated("missing-notice.mrpack", mutate)
        with self.assertRaisesRegex(ValueError, "archive member mismatch"):
            validate(str(archive), str(self.lock), str(self.pack))


if __name__ == "__main__":
    unittest.main(verbosity=2)
