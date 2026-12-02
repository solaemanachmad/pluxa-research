"""Local artifact collection for trusted, quiescent experiment directories."""
import hashlib
import json
import os
import tempfile
from pathlib import Path

from hub.compute.artifacts import manifest


class Collector:
    def __init__(self, root):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def store(self, source, digest, size):
        target = self.root / digest
        fd, temporary = tempfile.mkstemp(dir=self.root)
        try:
            actual = hashlib.sha256()
            count = 0
            with os.fdopen(fd, "wb") as output, source.open("rb") as stream:
                while chunk := stream.read(1024 * 1024):
                    count += len(chunk)
                    if count > size:
                        raise ValueError("Artifact changed during collection")
                    actual.update(chunk)
                    output.write(chunk)
                if count != size or actual.hexdigest() != digest:
                    raise ValueError("Artifact changed during collection")
                output.flush()
                os.fsync(output.fileno())
            os.replace(temporary, target)
        finally:
            Path(temporary).unlink(missing_ok=True)
        return digest

    def collect(self, job, provider, execution, directory):
        source = Path(directory).resolve(strict=True)
        if self.root.is_relative_to(source) or source.is_relative_to(self.root):
            raise ValueError("Artifact source and storage must be disjoint")
        record = manifest(job, provider, execution, source)
        for entry in record["files"]:
            path = source / entry["path"]
            if path.is_symlink() or not path.resolve().is_relative_to(source):
                raise ValueError("Invalid artifact path")
            entry["object"] = self.store(path, entry["sha256"], entry["size"])
        payload = json.dumps(record, sort_keys=True, separators=(",", ":")).encode()
        digest = hashlib.sha256(payload).hexdigest()
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "manifest.json"
            path.write_bytes(payload)
            self.store(path, digest, len(payload))
        return digest
