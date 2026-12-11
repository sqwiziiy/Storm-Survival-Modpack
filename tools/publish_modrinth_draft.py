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


API = "https://api.modrinth.com/v2"
USER_AGENT = "sqwiziiy/Storm-Survival-Modpack/1.0.0 (GitHub Actions)"


def request(url: str, *, token: str | None = None, method: str = "GET", data: bytes | None = None, content_type: str | None = None):
    headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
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
        detail = error.read().decode("utf-8", "replace")[:1500]
        raise RuntimeError(f"HTTP {error.code} from {urllib.parse.urlparse(url).hostname}: {detail}") from None


def require_public_source(url: str) -> None:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT}, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=45) as response:
            if not 200 <= response.status < 300:
                raise RuntimeError("version-matched source URL is not publicly reachable")
    except urllib.error.HTTPError as error:
        raise RuntimeError(f"version-matched source URL returned HTTP {error.code}") from None


def main() -> int:
    token = os.environ.get("MODRINTH_TOKEN", "")
    project_id = os.environ.get("MODRINTH_PROJECT_ID", "")
    if not token or not project_id:
        raise RuntimeError("MODRINTH_TOKEN secret and MODRINTH_PROJECT_ID variable must both be configured")
    version = os.environ["VERSION"]
    tag = os.environ["TAG"]
    filename = os.environ["FILENAME"]
    repo = os.environ["GITHUB_REPOSITORY"]
    pack_path = pathlib.Path("release-assets") / filename
    checksum_path = pathlib.Path(str(pack_path) + ".sha256")
    if not pack_path.is_file() or not checksum_path.is_file():
        raise RuntimeError("validated release artifact or checksum is missing")
    digest256 = hashlib.sha256(pack_path.read_bytes()).hexdigest()
    digest512 = hashlib.sha512(pack_path.read_bytes()).hexdigest()
    if checksum_path.read_text(encoding="utf-8").split()[0] != digest256:
        raise RuntimeError("downloaded artifact checksum does not match its sidecar")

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
        "game_versions": ["1.20.1"],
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
