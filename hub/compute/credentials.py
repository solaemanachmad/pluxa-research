"""Dedicated provider credentials; never persist tokens in job specifications."""
import os
from urllib.parse import urlsplit

import httpx

from hub.compute.adapter import RemoteProvider
from hub.compute.transport import HttpTransport


def remote(name, environment=None):
    if name not in {"pc", "kaggle"}:
        raise ValueError("Unknown provider")
    env = os.environ if environment is None else environment
    prefix = "COMPUTE_" + name.upper()
    endpoint = env[prefix + "_URL"]
    token = env[prefix + "_TOKEN"]
    if len(token) < 32 or any(c.isspace() for c in token):
        raise ValueError("Invalid dedicated provider credential")
    other = env.get("COMPUTE_" + ("KAGGLE" if name == "pc" else "PC") + "_TOKEN")
    if token == other:
        raise ValueError("Provider credentials must be distinct")
    url = urlsplit(endpoint)
    if url.scheme != "https" or not url.hostname or url.username or url.password or url.query or url.fragment:
        raise ValueError("Invalid provider HTTPS endpoint")
    client = httpx.AsyncClient(headers={"Authorization": "Bearer " + token},
                               trust_env=False, follow_redirects=False)
    return RemoteProvider(name, HttpTransport(client, endpoint)), client
