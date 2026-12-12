#!/usr/bin/env python3
"""Recover the V1 Modrinth draft from the existing immutable GitHub release."""

from __future__ import annotations

import argparse
import hashlib
import os
import pathlib
import sys

from publish_modrinth_draft import require_public_source, run as publish
from release_artifact import download_assets, get_release, verify_sidecar
from validate_mrpack import release_metadata, validate

TAG = "v1.0.0"
SOURCE_COMMIT = "85b1c2f104dd61a8de3b16244c2552e893c5450d"
FILENAME = "storm-survival-1.0.0+mc1.20.1.mrpack"
ARCHIVE_SHA256 = "aa93445232c9ab950c1592cc3def6d08732e0e21d5fc6df794d8b1006abe586f"
ARCHIVE_SIZE = 66318
REPOSITORY = "sqwiziiy/Storm-Survival-Modpack"


def check_source_identity(tag_commit: str, main_commit: str, reachable: bool) -> None:
    if tag_commit != SOURCE_COMMIT:
        raise RuntimeError(f"tag source commit mismatch: expected {SOURCE_COMMIT}, received {tag_commit}")
    if not reachable:
        raise RuntimeError("v1.0.0 source tag is not reachable from the verified main commit")
    if not main_commit or len(main_commit) != 40:
        raise RuntimeError("verified main commit identity is missing or malformed")


def verify_release_asset(pack: pathlib.Path, sidecar: pathlib.Path, lock: pathlib.Path, pack_toml: pathlib.Path) -> dict:
    if pack.name != FILENAME or not pack.is_file() or pack.stat().st_size != ARCHIVE_SIZE:
        raise RuntimeError("existing GitHub release asset has unexpected filename or size")
    try:
        verify_sidecar(pack, sidecar)
    except ValueError as error:
        raise RuntimeError("existing GitHub release sidecar does not match the archive") from error
    digest = hashlib.sha256(pack.read_bytes()).hexdigest()
    if digest != ARCHIVE_SHA256:
        raise RuntimeError("existing GitHub release asset SHA-256 differs from the approved V1 archive")
    summary = validate(str(pack), str(lock), str(pack_toml))
    return summary


def recover(mode: str, source: pathlib.Path, output: pathlib.Path, *, tag_commit: str, main_commit: str, reachable: bool) -> str:
    check_source_identity(tag_commit, main_commit, reachable)
    metadata = release_metadata(str(source / "pack.toml"))
    if metadata != {"version": "1.0.0", "minecraft": "1.20.1", "fabric-loader": "0.19.5"}:
        raise RuntimeError("tagged Packwiz metadata does not match the approved V1 release")
    version = metadata["version"]
    lock = source / ".github/release-baselines/1.0.0.json"
    if not lock.is_file():
        raise RuntimeError("version-matched tagged content lock is missing")
    gh_token = os.environ.get("GITHUB_TOKEN", "")
    if not gh_token:
        raise RuntimeError("read-only GITHUB_TOKEN is unavailable")
    release = get_release(REPOSITORY, TAG, gh_token)
    if not release or release.get("tag_name") != TAG or release.get("draft") is not False:
        raise RuntimeError("public v1.0.0 GitHub Release is missing or not published")
    output.mkdir(parents=True, exist_ok=True)
    pack, sidecar = download_assets(REPOSITORY, release, gh_token, FILENAME, output)
    validate_release = verify_release_asset(pack, sidecar, lock, source / "pack.toml")
    if validate_release.get("version") != version:
        raise RuntimeError("release asset validator returned an unexpected version")
    os.environ["VERSION"] = version
    os.environ["TAG"] = TAG
    os.environ["FILENAME"] = FILENAME
    os.environ["GITHUB_REPOSITORY"] = REPOSITORY
    os.environ["RELEASE_LOCK"] = str(lock)
    url = f"https://github.com/{REPOSITORY}/tree/{TAG}"
    require_public_source(url)
    # The publisher code and secret come from the trusted main checkout; all
    # release metadata, changelog, Packwiz root, and lock come from the tag.
    publish_mode = mode if mode in {"preflight", "reconcile"} else "create"
    return publish(publish_mode, pack_path=pack, checksum_path=sidecar, lock_path=lock,
                   pack_toml=source / "pack.toml", changelog_path=source / "CHANGELOG.md",
                   source_url=url)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=("preflight", "reconcile", "create_draft"), default="preflight")
    parser.add_argument("--source", type=pathlib.Path, required=True)
    parser.add_argument("--output", type=pathlib.Path, required=True)
    parser.add_argument("--tag-commit", required=True)
    parser.add_argument("--main-commit", required=True)
    parser.add_argument("--tag-reachable", choices=("true", "false"), required=True)
    args = parser.parse_args()
    if args.mode == "create_draft" and os.environ.get("ENABLE_MODRINTH_PUBLISH", "false").lower() != "true":
        raise RuntimeError("draft creation requires ENABLE_MODRINTH_PUBLISH=true")
    mode = args.mode if args.mode in {"preflight", "reconcile"} else "create"
    return_value = recover(mode, args.source, args.output, tag_commit=args.tag_commit,
                           main_commit=args.main_commit, reachable=args.tag_reachable == "true")
    print(f"Recovery mode completed: {return_value}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (KeyError, OSError, ValueError, RuntimeError) as error:
        print(f"Modrinth recovery preflight failed: {error}", file=sys.stderr)
        raise SystemExit(1)
