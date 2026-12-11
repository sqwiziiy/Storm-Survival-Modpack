#!/usr/bin/env python3
"""Create an unpublished Modrinth draft from the already validated build artifact."""

from __future__ import annotations

import hashlib
import json
import os
import pathlib
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from validate_mrpack import release_metadata, validate
from release_artifact import verify_sidecar


API = "https://api.modrinth.com/v2"
USER_AGENT = "sqwiziiy/Storm-Survival-Modpack (GitHub Actions)"


def request(url: str, *, token: str | None = None, method: str = "GET", data: bytes | None = None, content_type: str | None = None):
    release_version = os.environ.get("VERSION", "unconfigured")
    headers = {"User-Agent": f"{USER_AGENT}; release/{release_version}", "Accept": "application/json"}
    if token:
        headers["Authorization"] = token
    if content_type:
        headers["Content-Type"] = content_type
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=45) as response:
            body = response.read()
            return response.status, json.loads(body) if body else None
    except urllib.error.HTTPError as error:
        raise RuntimeError(f"HTTP {error.code} from {urllib.parse.urlparse(url).hostname}") from None


def require_public_source(url: str) -> None:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT}, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=45) as response:
            if not 200 <= response.status < 300:
                raise RuntimeError("version-matched source URL is not publicly reachable")
    except urllib.error.HTTPError as error:
        raise RuntimeError(f"version-matched source URL returned HTTP {error.code}") from None


def require_modrinth_file_identical(file_info: dict, pack_path: pathlib.Path) -> None:
    url = file_info.get("url")
    parsed_url = urllib.parse.urlparse(url) if isinstance(url, str) else None
    if not parsed_url or parsed_url.scheme != "https" or parsed_url.hostname != "cdn.modrinth.com":
        raise RuntimeError("existing Modrinth file has no safe HTTPS download URL")
    req = urllib.request.Request(url, headers={"User-Agent": f"{USER_AGENT}; release/{os.environ.get('VERSION', 'unknown')}"})
    digest = hashlib.sha512()
    size = 0
    try:
        with urllib.request.urlopen(req, timeout=60) as response, pack_path.open("rb") as expected:
            if not 200 <= response.status < 300:
                raise RuntimeError("existing Modrinth file could not be fetched for byte comparison")
            while True:
                actual_chunk = response.read(1024 * 1024)
                if not actual_chunk:
                    break
                expected_chunk = expected.read(len(actual_chunk))
                if actual_chunk != expected_chunk:
                    raise RuntimeError("existing Modrinth file is not byte-identical to the authoritative artifact")
                digest.update(actual_chunk)
                size += len(actual_chunk)
            if expected.read(1):
                raise RuntimeError("existing Modrinth file is shorter than the authoritative artifact")
    except urllib.error.HTTPError as error:
        raise RuntimeError(f"existing Modrinth file download returned HTTP {error.code}") from None
    if size != pack_path.stat().st_size or digest.hexdigest() != file_info.get("hashes", {}).get("sha512"):
        raise RuntimeError("existing Modrinth file size or SHA-512 does not match its API metadata")


def main() -> int:
    token = os.environ.get("MODRINTH_TOKEN", "")
    project_id = os.environ.get("MODRINTH_PROJECT_ID", "")
    if not token or not project_id:
        raise RuntimeError("MODRINTH_TOKEN secret and MODRINTH_PROJECT_ID variable must both be configured")
    metadata = release_metadata("pack.toml")
    version = os.environ["VERSION"]
    if version != metadata["version"]:
        raise RuntimeError("workflow version does not match pack.toml")
    tag = os.environ["TAG"]
    filename = os.environ["FILENAME"]
    expected_filename = f"storm-survival-{version}+mc{metadata['minecraft']}.mrpack"
    if filename != expected_filename or tag != f"v{version}":
        raise RuntimeError("release tag or filename does not match pack.toml")
    lock_path = pathlib.Path(os.environ.get("RELEASE_LOCK", f".github/release-baselines/{version}.json"))
    if not lock_path.is_file():
        raise RuntimeError("reviewed content lock is missing for this pack version")
    repo = os.environ["GITHUB_REPOSITORY"]
    pack_path = pathlib.Path("release-assets") / filename
    checksum_path = pathlib.Path(str(pack_path) + ".sha256")
    if not pack_path.is_file() or not checksum_path.is_file():
        raise RuntimeError("validated release artifact or checksum is missing")
    digest256 = hashlib.sha256(pack_path.read_bytes()).hexdigest()
    digest512 = hashlib.sha512(pack_path.read_bytes()).hexdigest()
    try:
        verify_sidecar(pack_path, checksum_path)
    except ValueError as error:
        raise RuntimeError("downloaded artifact checksum does not match its sidecar") from error
    validate(str(pack_path), str(lock_path), "pack.toml")

    # Do not publish a version whose editable matching source is inaccessible.
    github_token = os.environ.get("GITHUB_TOKEN", "")
    status, repository = request(f"https://api.github.com/repos/{repo}", token=github_token)
    if repository.get("private") is not False:
        raise RuntimeError("source repository is not verified public")
    source_url = f"https://github.com/{repo}/tree/{urllib.parse.quote(tag, safe='')}"
    require_public_source(source_url)

    _, project = request(f"{API}/project/{urllib.parse.quote(project_id, safe='')}", token=token)
    if (
        project.get("id") != project_id
        or project.get("slug") != "storm-survival"
        or project.get("title") != "Storm Survival"
        or project.get("project_type") != "modpack"
    ):
        raise RuntimeError("configured project ID does not resolve to Storm Survival / storm-survival")
    if project.get("status") not in {"draft", "approved"}:
        raise RuntimeError(f"project status {project.get('status')!r} is not eligible for an owner-reviewed release")
    if project.get("client_side") == "unsupported" or project.get("server_side") != "unsupported":
        raise RuntimeError("verified project environment is incompatible with a client-only pack")
    _, user = request(f"{API}/user", token=token)
    team_id = project.get("team")
    if not team_id or not user.get("id"):
        raise RuntimeError("authenticated user or project team identity could not be verified")
    _, members = request(f"{API}/team/{urllib.parse.quote(team_id, safe='')}/members", token=token)
    member = next((entry for entry in members if entry.get("user", {}).get("id") == user["id"]), None)
    if not member or not member.get("accepted") or not (member.get("permissions", 0) & 1):
        raise RuntimeError("authenticated Modrinth account lacks verified upload permission on this project team")
    _, versions = request(f"{API}/project/{urllib.parse.quote(project_id, safe='')}/version", token=token)
    existing = [item for item in versions if item.get("version_number") == version]
    if len(existing) > 1:
        raise RuntimeError("multiple Modrinth versions already use this version number")
    if existing:
        item = existing[0]
        files = item.get("files", [])
        primary = next((entry for entry in files if entry.get("primary")), files[0] if files else None)
        if (
            item.get("project_id") == project_id
            and primary
            and primary.get("filename") == filename
            and primary.get("size") == pack_path.stat().st_size
            and primary.get("hashes", {}).get("sha512") == digest512
        ):
            require_modrinth_file_identical(primary, pack_path)
            print(f"Existing version {version} is byte-identical; left status unchanged ({item.get('status')}).")
            return 0
        raise RuntimeError("a conflicting Modrinth version already uses this version number; no overwrite attempted")

    changelog = pathlib.Path("CHANGELOG.md").read_text(encoding="utf-8")
    match = re.search(rf"(?ms)^##\s+{re.escape(version)}\b[^\n]*\n(.*?)(?=^##\s+|\Z)", changelog)
    if not match:
        raise RuntimeError("matching version entry is missing from CHANGELOG.md")
    notes = match.group(1).strip() + f"\n\nSource for this version: {source_url}\n"
    metadata = {
        "name": "Storm Survival V1",
        "version_number": version,
        "changelog": notes,
        "dependencies": [],
        "game_versions": [metadata["minecraft"]],
        "version_type": "release",
        "loaders": ["fabric"],
        "featured": False,
        "status": "draft",
        "project_id": project_id,
        "file_parts": ["primary"],
        "primary_file": "primary",
        "environment": "client_only",
    }
    boundary = "storm-survival-modrinth-upload"
    body = (
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"data\"\r\n"
        "Content-Type: application/json\r\n\r\n"
        + json.dumps(metadata, separators=(",", ":"))
        + f"\r\n--{boundary}\r\nContent-Disposition: form-data; name=\"primary\"; filename=\"{filename}\"\r\n"
        "Content-Type: application/octet-stream\r\n\r\n"
    ).encode() + pack_path.read_bytes() + f"\r\n--{boundary}--\r\n".encode()
    _, created = request(f"{API}/version", token=token, method="POST", data=body, content_type=f"multipart/form-data; boundary={boundary}")
    files = created.get("files", [])
    uploaded = next((entry for entry in files if entry.get("primary")), files[0] if files else None)
    if (
        created.get("id") is None
        or created.get("project_id") != project_id
        or created.get("version_number") != version
        or created.get("version_type") != "release"
        or created.get("status") != "draft"
        or not uploaded
        or uploaded.get("filename") != filename
        or uploaded.get("size") != pack_path.stat().st_size
        or uploaded.get("hashes", {}).get("sha512") != digest512
    ):
        raise RuntimeError("Modrinth response did not confirm the requested draft and primary file")
    print(f"Created Modrinth draft {created['id']} for the configured Storm Survival project; no moderation submission was requested.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (KeyError, OSError, ValueError, RuntimeError) as error:
        print(f"Modrinth draft step failed: {error}", file=sys.stderr)
        raise SystemExit(1)
