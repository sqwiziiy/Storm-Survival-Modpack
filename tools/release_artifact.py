#!/usr/bin/env python3
"""Select and verify the single authoritative artifact for a tagged release."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import pathlib
import re
import shutil
import sys
import urllib.error
import urllib.parse
import urllib.request

from validate_mrpack import release_metadata, validate


def sha256_file(path: pathlib.Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def sidecar_text(pack: pathlib.Path) -> str:
    return f"{sha256_file(pack)}  {pack.name}\n"


def verify_sidecar(pack: pathlib.Path, sidecar: pathlib.Path) -> None:
    expected = sidecar_text(pack)
    try:
        actual = sidecar.read_text(encoding="ascii")
    except OSError as error:
        raise ValueError("release checksum sidecar is missing or unreadable") from error
    if actual != expected:
        raise ValueError("release artifact does not match its checksum sidecar")


def require_identical(reference: pathlib.Path, candidate: pathlib.Path) -> None:
    if not reference.is_file() or not candidate.is_file() or reference.read_bytes() != candidate.read_bytes():
        raise ValueError("published artifact is not byte-identical to the authoritative artifact")


def select_authoritative(
    fresh: pathlib.Path,
    output_dir: pathlib.Path,
    filename: str,
    lock: pathlib.Path,
    pack_toml: pathlib.Path,
    *,
    release_exists: bool,
    release_pack: pathlib.Path | None = None,
    release_sidecar: pathlib.Path | None = None,
) -> pathlib.Path:
    metadata = release_metadata(str(pack_toml))
    expected_name = f"storm-survival-{metadata['version']}+mc{metadata['minecraft']}.mrpack"
    if filename != expected_name:
        raise ValueError("artifact filename does not match pack.toml")
    if not lock.is_file():
        raise ValueError("reviewed content lock for this pack version is missing")

    if release_exists:
        if release_pack is None or release_sidecar is None or not release_pack.is_file():
            raise ValueError("tagged GitHub release exists but its pack asset is missing")
        if release_pack.name != filename:
            raise ValueError("tagged GitHub release has an unexpected pack filename")
        verify_sidecar(release_pack, release_sidecar)
        chosen = release_pack
    else:
        if not fresh.is_file():
            raise ValueError("fresh Packwiz export is missing")
        chosen = fresh

    validate(str(chosen), str(lock), str(pack_toml))
    output_dir.mkdir(parents=True, exist_ok=True)
    output = output_dir / filename
    if chosen.resolve() != output.resolve():
        shutil.copyfile(chosen, output)
    (output_dir / f"{filename}.sha256").write_text(sidecar_text(output), encoding="ascii")
    return output


def _request(url: str, token: str, accept: str) -> tuple[int, bytes]:
    request = urllib.request.Request(
        url,
        headers={
            "Accept": accept,
            "Authorization": f"Bearer {token}",
            "User-Agent": "Storm-Survival-release-preflight",
            "X-GitHub-Api-Version": "2022-11-28",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=45) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return 404, b""
        raise RuntimeError(f"GitHub API request failed with HTTP {error.code}; no artifact was selected") from None
    except urllib.error.URLError:
        raise RuntimeError("GitHub API request failed; no artifact was selected") from None


def get_release(repo: str, tag: str, token: str) -> dict | None:
    url = f"https://api.github.com/repos/{repo}/releases/tags/{urllib.parse.quote(tag, safe='')}"
    status, body = _request(url, token, "application/vnd.github+json")
    if status == 404:
        return None
    if status != 200:
        raise RuntimeError(f"GitHub release lookup returned HTTP {status}")
    try:
        result = json.loads(body)
    except json.JSONDecodeError:
        raise RuntimeError("GitHub release lookup returned invalid JSON") from None
    if not isinstance(result, dict) or not isinstance(result.get("assets"), list):
        raise RuntimeError("GitHub release response has an invalid asset list")
    return result


def download_assets(repo: str, release: dict, token: str, filename: str, directory: pathlib.Path) -> tuple[pathlib.Path, pathlib.Path]:
    expected = {filename, f"{filename}.sha256"}
    selected: dict[str, dict] = {}
    for asset in release["assets"]:
        name = asset.get("name")
        if name in expected:
            if name in selected:
                raise RuntimeError(f"GitHub release contains duplicate {name} assets")
            selected[name] = asset
    if set(selected) != expected:
        raise RuntimeError("tagged GitHub release is missing the pack or checksum asset")
    directory.mkdir(parents=True, exist_ok=True)
    paths = []
    for name in (filename, f"{filename}.sha256"):
        asset_url = selected[name].get("url")
        if not isinstance(asset_url, str) or not asset_url.startswith("https://api.github.com/"):
            raise RuntimeError("GitHub release asset URL is invalid")
        status, content = _request(asset_url, token, "application/octet-stream")
        if status != 200:
            raise RuntimeError(f"GitHub release asset download returned HTTP {status}")
        if selected[name].get("size") != len(content):
            raise RuntimeError(f"GitHub release asset size metadata does not match {name}")
        destination = directory / name
        destination.write_bytes(content)
        paths.append(destination)
    return paths[0], paths[1]


def main() -> int:
    parser = argparse.ArgumentParser()
    subparsers = parser.add_subparsers(dest="command", required=True)
    select = subparsers.add_parser("select")
    select.add_argument("--fresh", type=pathlib.Path, required=True)
    select.add_argument("--output-dir", type=pathlib.Path, required=True)
    select.add_argument("--filename", required=True)
    select.add_argument("--tag", required=True)
    select.add_argument("--repo", required=True)
    select.add_argument("--lock", type=pathlib.Path, required=True)
    select.add_argument("--pack", type=pathlib.Path, default=pathlib.Path("pack.toml"))
    verify = subparsers.add_parser("verify-existing")
    verify.add_argument("--pack", type=pathlib.Path, required=True)
    verify.add_argument("--sidecar", type=pathlib.Path, required=True)
    verify.add_argument("--filename", required=True)
    verify.add_argument("--tag", required=True)
    verify.add_argument("--repo", required=True)
    verify.add_argument("--lock", type=pathlib.Path, required=True)
    verify.add_argument("--pack-toml", type=pathlib.Path, default=pathlib.Path("pack.toml"))
    args = parser.parse_args()
    try:
        token = os.environ.get("GITHUB_TOKEN", "")
        if not token:
            raise RuntimeError("read-only GITHUB_TOKEN is unavailable")
        release = get_release(args.repo, args.tag, token)
        if args.command == "select":
            release_pack = release_sidecar = None
            if release is not None:
                scratch = args.output_dir / "existing-release"
                release_pack, release_sidecar = download_assets(args.repo, release, token, args.filename, scratch)
            chosen = select_authoritative(
                args.fresh,
                args.output_dir,
                args.filename,
                args.lock,
                args.pack,
                release_exists=release is not None,
                release_pack=release_pack,
                release_sidecar=release_sidecar,
            )
            print(f"Validated authoritative release artifact: {chosen.name}")
            return 0
        if release is None:
            print("ABSENT: no existing GitHub release for this tag.")
            return 0
        downloaded_pack, downloaded_sidecar = download_assets(
            args.repo, release, token, args.filename, args.pack.parent / ".release-verify"
        )
        verify_sidecar(downloaded_pack, downloaded_sidecar)
        validate(str(downloaded_pack), str(args.lock), str(args.pack_toml))
        try:
            require_identical(args.pack, downloaded_pack)
        except ValueError as error:
            raise RuntimeError("existing GitHub release pack is not byte-identical to the authoritative run artifact") from error
        if downloaded_sidecar.read_text(encoding="ascii") != sidecar_text(args.pack):
            raise RuntimeError("existing GitHub release checksum is not byte-identical to the authoritative sidecar")
        print("Existing GitHub release assets match the validated authoritative artifact byte-for-byte.")
        return 0
    except (OSError, KeyError, ValueError, RuntimeError) as error:
        print(f"release artifact verification failed: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
