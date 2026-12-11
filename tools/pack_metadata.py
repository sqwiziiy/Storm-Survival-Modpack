#!/usr/bin/env python3
"""Emit safe version fields and the explicitly reviewed lock path from pack.toml."""

from __future__ import annotations

import re
import sys
from pathlib import Path

from validate_mrpack import release_metadata


def main() -> int:
    try:
        metadata = release_metadata("pack.toml")
        lock = Path(".github/release-baselines") / f"{metadata['version']}.json"
        if not lock.is_file():
            raise ValueError(f"reviewed content lock is missing for pack version {metadata['version']}")
        fields = {
            "version": metadata["version"],
            "minecraft": metadata["minecraft"],
            "fabric_loader": metadata["fabric-loader"],
            "filename": f"storm-survival-{metadata['version']}+mc{metadata['minecraft']}.mrpack",
            "lock": str(lock),
        }
        for key, value in fields.items():
            if not re.fullmatch(r"[A-Za-z0-9._+/-]+", value):
                raise ValueError(f"unsafe metadata value for {key}")
            print(f"{key}={value}")
        return 0
    except (OSError, KeyError, ValueError) as error:
        print(f"pack metadata validation failed: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
