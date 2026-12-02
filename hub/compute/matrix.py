"""Pure experiment planning; no execution or implicit approval."""
from dataclasses import replace
from itertools import product
from math import prod
import hashlib
import json

from hub.compute.contracts import Job


def expand(template: Job, axes: dict[str, list], limit: int = 100) -> list[Job]:
    if not 1 <= limit <= 1000:
        raise ValueError("Invalid matrix limit")
    names = sorted(axes)
    if any(not name or not isinstance(axes[name], list) or not axes[name] for name in names):
        raise ValueError("Each axis requires a name and nonempty list")
    if prod(len(axes[name]) for name in names) > limit:
        raise ValueError("Matrix exceeds job limit")
    jobs = []
    seen = set()
    for values in product(*(axes[name] for name in names)):
        config = {**template.config, **dict(zip(names, values))}
        encoded = json.dumps(config, sort_keys=True, separators=(",", ":"), allow_nan=False)
        digest = hashlib.sha256(encoded.encode()).hexdigest()[:24]
        if digest in seen:
            raise ValueError("Duplicate matrix configuration")
        seen.add(digest)
        jobs.append(replace(template, id=f"{template.id}-{digest}", config=config))
    return jobs
