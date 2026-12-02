"""Build deterministic provenance for completed research outputs."""
import hashlib
import json
from dataclasses import asdict
from pathlib import Path

from hub.compute.contracts import Job


def manifest(job: Job, provider: str, execution: str, directory, max_bytes=2**30):
    root = Path(directory).resolve(strict=True)
    if not root.is_dir():
        raise ValueError("Artifact directory required")
    files = []
    total = 0
    for path in sorted(root.rglob("*")):
        if path.is_symlink():
            raise ValueError("Artifact symlinks are not supported")
        if not path.is_file():
            continue
        if not path.resolve().is_relative_to(root):
            raise ValueError("Artifact escapes root")
        digest = hashlib.sha256()
        size = 0
        with path.open("rb") as stream:
            while chunk := stream.read(1024 * 1024):
                size += len(chunk)
                total += len(chunk)
                if total > max_bytes:
                    raise ValueError("Artifact size limit exceeded")
                digest.update(chunk)
        files.append({"path": path.relative_to(root).as_posix(),
                      "size": size, "sha256": digest.hexdigest()})
    spec = asdict(job)
    # Config values may contain sensitive research inputs; retain only a digest.
    config = spec.pop("config")
    spec["config_sha256"] = hashlib.sha256(
        json.dumps(config, sort_keys=True, allow_nan=False).encode()
    ).hexdigest()
    return {"version": 1, "job": spec, "provider": provider,
            "execution": execution, "files": files}
