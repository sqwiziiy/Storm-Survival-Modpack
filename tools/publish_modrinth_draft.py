#!/usr/bin/env python3
"""Preflight or create a draft from one validated Storm Survival release asset."""

from __future__ import annotations

import argparse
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
APPROVED_PROJECT_ID = "SOC4cNtx"
EXPECTED_SLUG = "storm-survival-mentality"
EXPECTED_TITLE = "Storm Survival"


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
    except urllib.error.URLError:
        raise RuntimeError(f"request to {urllib.parse.urlparse(url).hostname} failed") from None


def safe_text(value: object, limit: int = 100) -> str:
    if not isinstance(value, str):
        return "<missing>"
    return "".join(ch if ch.isprintable() and ch not in "\r\n\t" else "?" for ch in value)[:limit]


def require_public_source(url: str) -> None:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT}, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=45) as response:
            if not 200 <= response.status < 300:
                raise RuntimeError("version-matched source URL is not publicly reachable")
    except urllib.error.HTTPError as error:
        raise RuntimeError(f"version-matched source URL returned HTTP {error.code}") from None


def verify_project_id(project: dict, configured_id: str) -> None:
    if configured_id != APPROVED_PROJECT_ID:
        raise RuntimeError("MODRINTH_PROJECT_ID must equal the owner-approved ID SOC4cNtx for this recovery")
    if not isinstance(project, dict) or project.get("id") != configured_id:
        actual = project.get("id") if isinstance(project, dict) else None
        raise RuntimeError(f"project ID mismatch: expected {configured_id}, received {safe_text(actual)}")


def _environment_is_client_only(value: object) -> bool:
    # V2 project environment is an array; an empty array means no project-wide
    # environment was inferred. The version created below carries the target.
    return value in (None, [], ["client_only"], "client_only")


def verify_project(project: dict, configured_id: str, *, bootstrap: bool = False) -> None:
    print("Modrinth project identity: " + json.dumps({
        "id": safe_text(project.get("id")), "slug": safe_text(project.get("slug")),
        "title": safe_text(project.get("title")), "project_type": safe_text(project.get("project_type")),
    }, ensure_ascii=True))
    verify_project_id(project, configured_id)
    if project.get("slug") != EXPECTED_SLUG or project.get("title") != EXPECTED_TITLE:
        print(f"Review note: current owner-provided identity is {EXPECTED_TITLE!r} / {EXPECTED_SLUG!r}; returned title/slug are diagnostic only.")
    status = project.get("status")
    if status not in {"draft", "approved"}:
        raise RuntimeError(f"project status {safe_text(status)} is not eligible; expected draft or approved")
    project_type = project.get("project_type")
    if project_type == "project":
        if not bootstrap:
            raise RuntimeError("generic project type is eligible only for a verified empty first-version draft")
        if status != "draft":
            raise RuntimeError("generic first-version project must remain draft")
        if project.get("versions") != []:
            raise RuntimeError("generic project versions field is not explicitly empty")
        if project.get("project_types", []) != []:
            raise RuntimeError("generic project has contradictory modern project_types metadata")
        loaders = project.get("loaders", [])
        if not isinstance(loaders, list) or loaders:
            raise RuntimeError("generic project has contradictory loader metadata")
        if not _environment_is_client_only(project.get("environment")):
            raise RuntimeError("generic project has incompatible or ambiguous environment metadata")
        if project.get("client_side", "unknown") not in {None, "unknown", "required"}:
            raise RuntimeError("generic project has incompatible legacy client-side metadata")
        if project.get("server_side", "unknown") not in {None, "unknown", "unsupported"}:
            raise RuntimeError("generic project has incompatible legacy server-side metadata")
        return
    if project_type != "modpack":
        raise RuntimeError(f"project_type mismatch: expected modpack, received {safe_text(project_type)}")
    environment = project.get("environment")
    if environment is not None:
        safe_env = [safe_text(item, 40) for item in environment] if isinstance(environment, list) else safe_text(environment)
        if environment != ["client_only"]:
            raise RuntimeError(f"project environment mismatch: expected ['client_only'], received {safe_env}")
    elif project.get("client_side") == "unsupported" or project.get("server_side") != "unsupported":
        raise RuntimeError(
            "project environment mismatch: expected client_only; legacy values are "
            f"client_side={safe_text(project.get('client_side'))}, server_side={safe_text(project.get('server_side'))}"
        )


def verify_team_access(project: dict, token: str) -> None:
    _, user = request(f"{API}/user", token=token)
    team_id = project.get("team")
    if not isinstance(team_id, str) or not user.get("id"):
        raise RuntimeError("authenticated user or project team identity could not be verified")
    _, members = request(f"{API}/team/{urllib.parse.quote(team_id, safe='')}/members", token=token)
    member = next((entry for entry in members if entry.get("user", {}).get("id") == user["id"]), None)
    permissions = member.get("permissions") if member else None
    if not member or not member.get("accepted") or not isinstance(permissions, int) or not (permissions & 1):
        raise RuntimeError("authenticated account lacks accepted team membership with UPLOAD_VERSION permission")


def file_hashes(path: pathlib.Path) -> tuple[str, str, int]:
    data = path.read_bytes()
    return hashlib.sha256(data).hexdigest(), hashlib.sha512(data).hexdigest(), len(data)


def primary_file(item: dict) -> dict | None:
    files = item.get("files", []) if isinstance(item, dict) else []
    if not isinstance(files, list) or any(not isinstance(entry, dict) for entry in files):
        return None
    primary = [entry for entry in files if entry.get("primary") is True]
    return primary[0] if len(primary) == 1 and len(files) == 1 else None


def verify_version_metadata(item: dict, *, project_id: str, version: str, minecraft: str,
                            filename: str, size: int, sha512: str, expected_status: str | None = None) -> dict:
    primary = primary_file(item) if isinstance(item, dict) else None
    game_versions = item.get("game_versions") if isinstance(item, dict) else None
    loaders = item.get("loaders") if isinstance(item, dict) else None
    hashes = primary.get("hashes") if primary else None
    if (not isinstance(item, dict) or not isinstance(item.get("id"), str)
            or item.get("project_id") != project_id or item.get("version_number") != version
            or item.get("version_type") != "release"
            or (expected_status is not None and item.get("status") != expected_status)
            or item.get("environment") != "client_only"
            or not isinstance(game_versions, list) or minecraft not in game_versions
            or not isinstance(loaders, list) or "fabric" not in loaders
            or not primary or primary.get("filename") != filename or primary.get("size") != size
            or not isinstance(hashes, dict) or hashes.get("sha512") != sha512):
        raise RuntimeError("Modrinth version details do not match the requested release metadata and primary file")
    return primary


def require_modrinth_file_identical(file_info: dict, pack_path: pathlib.Path, *, expected_sha256: str, expected_sha512: str) -> None:
    url = file_info.get("url")
    parsed = urllib.parse.urlparse(url) if isinstance(url, str) else None
    if not parsed or parsed.scheme != "https" or parsed.hostname != "cdn.modrinth.com":
        raise RuntimeError("Modrinth file has no safe HTTPS download URL")
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    digest = hashlib.sha512()
    sha256 = hashlib.sha256()
    size = 0
    try:
        with urllib.request.urlopen(req, timeout=60) as response, pack_path.open("rb") as expected:
            while True:
                chunk = response.read(1024 * 1024)
                if not chunk:
                    break
                if expected.read(len(chunk)) != chunk:
                    raise RuntimeError("Modrinth file is not byte-identical to the authoritative GitHub asset")
                digest.update(chunk)
                sha256.update(chunk)
                size += len(chunk)
            if expected.read(1):
                raise RuntimeError("Modrinth file is shorter than the authoritative artifact")
    except urllib.error.HTTPError as error:
        raise RuntimeError(f"Modrinth file download returned HTTP {error.code}") from None
    if size != pack_path.stat().st_size or digest.hexdigest() != expected_sha512 or sha256.hexdigest() != expected_sha256:
        raise RuntimeError("downloaded Modrinth bytes or API hashes do not match the authoritative artifact")


def validate_artifact(pack_path: pathlib.Path, checksum_path: pathlib.Path, lock_path: pathlib.Path, pack_toml: pathlib.Path, filename: str) -> tuple[dict, str, str, int]:
    if pack_path.name != filename or not pack_path.is_file() or not checksum_path.is_file():
        raise RuntimeError("expected release asset or checksum sidecar is missing or has the wrong filename")
    try:
        verify_sidecar(pack_path, checksum_path)
    except ValueError as error:
        raise RuntimeError("release asset does not match its SHA-256 sidecar") from error
    summary = validate(str(pack_path), str(lock_path), str(pack_toml))
    sha256, sha512, size = file_hashes(pack_path)
    return summary, sha256, sha512, size


def version_changelog(changelog_path: pathlib.Path, version: str, source_url: str) -> str:
    text = changelog_path.read_text(encoding="utf-8")
    match = re.search(rf"(?ms)^##\s+{re.escape(version)}\b[^\n]*\n(.*?)(?=^##\s+|\Z)", text)
    if not match:
        raise RuntimeError("matching version entry is missing from tagged CHANGELOG.md")
    return match.group(1).strip() + f"\n\nSource for this version: {source_url}\n"


def run(mode: str = "create", *, pack_path: pathlib.Path | None = None, checksum_path: pathlib.Path | None = None,
        lock_path: pathlib.Path | None = None, pack_toml: pathlib.Path = pathlib.Path("pack.toml"),
        changelog_path: pathlib.Path = pathlib.Path("CHANGELOG.md"), source_url: str | None = None,
        expected_project_id: str = APPROVED_PROJECT_ID) -> str:
    token = os.environ.get("MODRINTH_TOKEN", "")
    project_id = os.environ.get("MODRINTH_PROJECT_ID", "")
    if not token or not project_id:
        raise RuntimeError("MODRINTH_TOKEN secret and MODRINTH_PROJECT_ID variable must both be configured")
    if mode not in {"preflight", "create"}:
        raise RuntimeError("mode must be preflight or create")
    metadata = release_metadata(str(pack_toml))
    version = os.environ["VERSION"]
    if version != metadata["version"]:
        raise RuntimeError("workflow version does not match tagged pack.toml")
    tag = os.environ["TAG"]
    filename = os.environ["FILENAME"]
    expected_filename = f"storm-survival-{version}+mc{metadata['minecraft']}.mrpack"
    if filename != expected_filename or tag != f"v{version}":
        raise RuntimeError("release tag or filename does not match tagged pack.toml")
    pack_path = pack_path or pathlib.Path("release-assets") / filename
    checksum_path = checksum_path or pathlib.Path(str(pack_path) + ".sha256")
    lock_path = lock_path or pathlib.Path(os.environ.get("RELEASE_LOCK", f".github/release-baselines/{version}.json"))
    if not lock_path.is_file():
        raise RuntimeError("reviewed content lock is missing for the tagged pack version")
    if project_id != expected_project_id:
        raise RuntimeError(f"configured project ID does not match required recovery ID {expected_project_id}")
    summary, sha256, sha512, size = validate_artifact(pack_path, checksum_path, lock_path, pack_toml, filename)
    if source_url is None:
        repo = os.environ["GITHUB_REPOSITORY"]
        github_token = os.environ.get("GITHUB_TOKEN", "")
        _, repository = request(f"https://api.github.com/repos/{repo}", token=github_token)
        if repository.get("private") is not False:
            raise RuntimeError("source repository is not verified public")
        source_url = f"https://github.com/{repo}/tree/{urllib.parse.quote(tag, safe='')}"
        require_public_source(source_url)
    _, project = request(f"{API}/project/{urllib.parse.quote(project_id, safe='')}", token=token)
    verify_project_id(project, project_id)
    verify_team_access(project, token)
    _, versions = request(f"{API}/project/{urllib.parse.quote(project_id, safe='')}/version", token=token)
    if not isinstance(versions, list):
        raise RuntimeError("Modrinth version-list response was not an array")
    if not isinstance(project.get("versions"), list):
        raise RuntimeError("project response does not contain a complete versions array")
    if any(not isinstance(item, dict) or item.get("project_id") != project_id or not isinstance(item.get("id"), str)
           for item in versions):
        raise RuntimeError("version inventory contains malformed or mismatched project records")
    listed_ids = {item["id"] for item in versions}
    project_ids = set(project["versions"])
    if (any(not isinstance(item, str) for item in project["versions"])
            or len(listed_ids) != len(versions) or len(project_ids) != len(project["versions"])
            or listed_ids != project_ids):
        raise RuntimeError("authenticated version inventory does not match the project's complete versions array")
    bootstrap = project.get("project_type") == "project"
    if bootstrap and (project.get("status") != "draft" or project["versions"] or versions):
        raise RuntimeError("generic project is not an explicitly empty draft; first-version path rejected")
    verify_project(project, project_id, bootstrap=bootstrap)
    print("Modrinth preflight evidence: " + json.dumps({
        "project_status": safe_text(project.get("status")),
        "project_type": safe_text(project.get("project_type")),
        "project_versions": len(project["versions"]), "authenticated_versions": len(versions),
        "bootstrap": bootstrap,
    }, ensure_ascii=True))
    existing = [item for item in versions if item.get("version_number") == version]
    if len(existing) > 1:
        raise RuntimeError("multiple Modrinth versions already use this version number")
    if existing:
        item = existing[0]
        try:
            primary = verify_version_metadata(item, project_id=project_id, version=version,
                minecraft=metadata["minecraft"], filename=filename, size=size, sha512=sha512)
        except RuntimeError:
            primary = None
        if primary:
            require_modrinth_file_identical(primary, pack_path, expected_sha256=sha256, expected_sha512=sha512)
            validate(str(pack_path), str(lock_path), str(pack_toml))
            message = f"Existing version {version} is byte-identical; status left unchanged ({safe_text(item.get('status'))})."
            print(message)
            return "identical"
        raise RuntimeError("a conflicting Modrinth version already uses this version number; no overwrite attempted")
    notes = version_changelog(changelog_path, version, source_url)
    if mode == "preflight":
        print(f"Read-only preflight passed: would create draft {version} ({filename}, {size} bytes, sha256 {sha256}); no version exists.")
        print("GET checks verified USER_READ/PROJECT_READ endpoints and team upload permission; VERSION_CREATE scope is not introspectable here and remains runtime-unverified.")
        return "would-create"
    body_metadata = {
        "name": "Storm Survival V1", "version_number": version, "changelog": notes,
        "dependencies": [], "game_versions": [metadata["minecraft"]], "version_type": "release",
        "loaders": ["fabric"], "featured": False, "status": "draft", "project_id": project_id,
        "file_parts": ["primary"], "primary_file": "primary", "environment": "client_only",
    }
    boundary = "storm-survival-modrinth-upload"
    body = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"data\"\r\nContent-Type: application/json\r\n\r\n"
            + json.dumps(body_metadata, separators=(",", ":"))
            + f"\r\n--{boundary}\r\nContent-Disposition: form-data; name=\"primary\"; filename=\"{filename}\"\r\nContent-Type: application/octet-stream\r\n\r\n").encode() \
            + pack_path.read_bytes() + f"\r\n--{boundary}--\r\n".encode()
    _, created = request(f"{API}/version", token=token, method="POST", data=body, content_type=f"multipart/form-data; boundary={boundary}")
    created_id = created.get("id") if isinstance(created, dict) else None
    if not isinstance(created_id, str) or not created_id:
        raise RuntimeError("Modrinth create response omitted the version ID; reconcile inventory before any retry")
    # Treat POST as only an acknowledgement. Verify the persisted version using
    # the authenticated read endpoint before considering the upload complete.
    _, detailed = request(f"{API}/version/{urllib.parse.quote(created_id, safe='')}", token=token)
    uploaded = verify_version_metadata(detailed, project_id=project_id, version=version,
        minecraft=metadata["minecraft"], filename=filename, size=size, sha512=sha512, expected_status="draft")
    if created_id != detailed.get("id"):
        raise RuntimeError("Modrinth version read-back ID differs from the create response")
    _, resulting_project = request(f"{API}/project/{urllib.parse.quote(project_id, safe='')}", token=token)
    verify_project_id(resulting_project, project_id)
    if (resulting_project.get("project_type") != "modpack"
            or not isinstance(resulting_project.get("versions"), list)
            or created_id not in resulting_project["versions"]):
        raise RuntimeError("created version did not classify the project as a modpack with the version present")
    require_modrinth_file_identical(uploaded, pack_path, expected_sha256=sha256, expected_sha512=sha512)
    print(f"Created draft version {safe_text(created.get('id'))} ({version}, {filename}, {size} bytes, sha256 {sha256}); no moderation submission was requested.")
    return "created"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=("preflight", "create"), default="create")
    parser.add_argument("--pack", type=pathlib.Path)
    parser.add_argument("--sidecar", type=pathlib.Path)
    parser.add_argument("--lock", type=pathlib.Path)
    parser.add_argument("--pack-toml", type=pathlib.Path, default=pathlib.Path("pack.toml"))
    parser.add_argument("--changelog", type=pathlib.Path, default=pathlib.Path("CHANGELOG.md"))
    parser.add_argument("--source-url")
    args = parser.parse_args()
    run(args.mode, pack_path=args.pack, checksum_path=args.sidecar, lock_path=args.lock,
        pack_toml=args.pack_toml, changelog_path=args.changelog, source_url=args.source_url)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (KeyError, OSError, ValueError, RuntimeError) as error:
        print(f"Modrinth draft step failed: {error}", file=sys.stderr)
        raise SystemExit(1)
