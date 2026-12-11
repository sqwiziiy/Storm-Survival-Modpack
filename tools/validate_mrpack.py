#!/usr/bin/env python3
"""Validate a Packwiz export against an explicitly reviewed release baseline."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import tomllib
import zipfile
from pathlib import PurePosixPath


def fail(message: str) -> None:
    raise ValueError(message)


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def release_metadata(pack_path: str = "pack.toml") -> dict[str, str]:
    with open(pack_path, "rb") as handle:
        pack = tomllib.load(handle)
    version = pack.get("version")
    versions = pack.get("versions", {})
    minecraft = versions.get("minecraft")
    fabric = versions.get("fabric")
    if not isinstance(version, str) or not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version):
        fail("pack.toml version is not a safe numeric release version")
    if not isinstance(minecraft, str) or not re.fullmatch(r"[0-9]+\.[0-9]+(?:\.[0-9]+)?", minecraft):
        fail("pack.toml Minecraft version is missing or unsafe")
    if not isinstance(fabric, str) or not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", fabric):
        fail("pack.toml Fabric loader version is missing or unsafe")
    return {"version": version, "minecraft": minecraft, "fabric-loader": fabric}


def validate(archive_path: str, lock_path: str, pack_path: str = "pack.toml") -> dict:
    with open(lock_path, "r", encoding="utf-8") as handle:
        lock = json.load(handle)
    with open(pack_path, "rb") as handle:
        pack = tomllib.load(handle)

    release = lock["release"]
    if pack.get("version") != release["version"]:
        fail("pack.toml version does not match the release lock")
    versions = pack.get("versions", {})
    if versions.get("minecraft") != release["minecraft"] or versions.get("fabric") != release["fabric-loader"]:
        fail("pack.toml Minecraft/Fabric versions do not match the release lock")

    with zipfile.ZipFile(archive_path) as archive:
        corrupt_member = archive.testzip()
        if corrupt_member is not None:
            fail(f"archive CRC check failed for {corrupt_member}")
        infos = archive.infolist()
        files = [info for info in infos if not info.is_dir()]
        names = [info.filename for info in files]
        if len(names) != len(set(names)):
            fail("archive contains duplicate member paths")
        for name in names:
            path = PurePosixPath(name)
            if path.is_absolute() or ".." in path.parts or "\\" in name:
                fail(f"unsafe archive path: {name}")
        if "modrinth.index.json" not in names:
            fail("missing modrinth.index.json")
        manifest = json.loads(archive.read("modrinth.index.json"))
        manifest_files = manifest.get("files")
        if not isinstance(manifest_files, list):
            fail("manifest files must be an array")
        manifest["files"] = sorted(manifest_files, key=lambda item: item["path"])
        canonical = json.dumps(manifest, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
        expected = lock["archive"]
        if sha256(canonical) != expected["manifest_sha256"]:
            fail("manifest differs from the reviewed content lock")
        if manifest.get("game") != "minecraft" or manifest.get("versionId") != release["version"]:
            fail("manifest game/version mismatch")
        dependencies = manifest.get("dependencies", {})
        if dependencies.get("minecraft") != release["minecraft"] or dependencies.get("fabric-loader") != release["fabric-loader"]:
            fail("manifest Minecraft/Fabric dependencies mismatch")
        if len(manifest_files) != expected["download_count"]:
            fail("manifest download count mismatch")
        actual_classes = {
            key: sum(item["path"].startswith(f"{key}/") for item in manifest_files)
            for key in expected["downloads_by_path"]
        }
        if actual_classes != expected["downloads_by_path"]:
            fail("manifest download path classes mismatch")
        for item in manifest_files:
            path = item.get("path", "")
            if not (path.startswith(("mods/", "resourcepacks/", "shaderpacks/"))):
                fail(f"unexpected download path: {path}")
            if len(item.get("downloads", [])) != 1 or not item["downloads"][0].startswith("https://cdn.modrinth.com/"):
                fail(f"unexpected download source: {path}")
            hashes = item.get("hashes", {})
            if not re.fullmatch(r"[0-9a-f]{40}", hashes.get("sha1", "")) or not re.fullmatch(r"[0-9a-f]{128}", hashes.get("sha512", "")):
                fail(f"invalid pinned download hashes: {path}")
            if "env" not in item or not isinstance(item["env"], dict):
                fail(f"missing side flags: {path}")

        actual_overrides = {name: sha256(archive.read(name)) for name in names if name.startswith("overrides/")}
        expected_overrides = lock["overrides"]
        expected_members = {"modrinth.index.json", *expected_overrides}
        if set(names) != expected_members:
            fail(f"archive member mismatch (missing={sorted(expected_members - set(names))}, extra={sorted(set(names) - expected_members)})")
        if actual_overrides != expected_overrides:
            missing = sorted(set(expected_overrides) - set(actual_overrides))
            extra = sorted(set(actual_overrides) - set(expected_overrides))
            changed = sorted(name for name in set(actual_overrides) & set(expected_overrides) if actual_overrides[name] != expected_overrides[name])
            fail(f"override mismatch (missing={missing}, extra={extra}, changed={changed})")
        if len(actual_overrides) != expected["override_count"]:
            fail("override count mismatch")
        if any(name.lower().endswith((".jar", ".mrpack")) for name in actual_overrides):
            fail("embedded mod/archive payload found in overrides")
        required = {
            "overrides/config/smallships-common.toml",
            "overrides/config/smallships-client.toml",
            "overrides/config/cinematicweather.json",
            "overrides/config/paxi/datapacks/storm-survival-farmland-compat-0.1.0+mc1.20.1.zip",
            "overrides/config/paxi/datapacks/storm-survival-runtime-compat-0.1.0+mc1.20.1.zip",
            "overrides/licenses/FARMLAND-COMPAT-MIT.txt",
            "overrides/licenses/MPL-2.0-NOTICE.txt",
        }
        if not required.issubset(actual_overrides):
            fail(f"required release members missing: {sorted(required - set(actual_overrides))}")
        common = tomllib.loads(archive.read("overrides/config/smallships-common.toml").decode())
        client = tomllib.loads(archive.read("overrides/config/smallships-client.toml").decode())
        if common.get("schematicVersion") != 5 or client.get("schematicVersion") != 2:
            fail("Small Ships first-launch config values changed")
        weather = json.loads(archive.read("overrides/config/cinematicweather.json"))
        if weather.get("enableItemWindPush") is not False:
            fail("cinematicweather enableItemWindPush must remain false")

    return {
        "version": release["version"],
        "downloads": expected["download_count"],
        "download_classes": expected["downloads_by_path"],
        "overrides": expected["override_count"],
        "manifest_sha256": expected["manifest_sha256"],
        "override_content_match": True,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("archive")
    parser.add_argument("--lock")
    parser.add_argument("--pack", default="pack.toml")
    args = parser.parse_args()
    try:
        metadata = release_metadata(args.pack)
        lock_path = args.lock or f".github/release-baselines/{metadata['version']}.json"
        print(json.dumps(validate(args.archive, lock_path, args.pack), indent=2, sort_keys=True))
        return 0
    except (OSError, KeyError, ValueError, zipfile.BadZipFile, json.JSONDecodeError, tomllib.TOMLDecodeError) as error:
        print(f"validation failed: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
