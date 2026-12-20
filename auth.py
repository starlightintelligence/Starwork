"""Auth module for Starwork — validates API key against the server."""

import asyncio
import json
import os
import ssl
import urllib.request
import urllib.error
from urllib.parse import urlparse


def validate_api_key(api_key: str, server_url: str) -> dict | None:
    """Validate an API key against the Starlight server.

    Returns user info dict on success, None on failure.
    """
    # Convert wss:// to https:// for the HTTP check
    http_url = server_url.replace("wss://", "https://").replace("ws://", "http://")
    # Use the bridge status endpoint with the API key as Bearer token
    url = http_url.rstrip("/") + "/api/local/bridge/status"

    req = urllib.request.Request(url, headers={
        "Authorization": f"Bearer {api_key}",
    })
    # Verify TLS for anything that is not loopback. The API key is a bearer
    # credential: accepting any certificate let a network attacker impersonate
    # the API, capture the key and proxy the whole session. A self-signed local
    # deployment (Caddy internal TLS) opts out with STARWORK_INSECURE_TLS=1.
    ctx = ssl.create_default_context()
    host = (urlparse(http_url).hostname or "")
    insecure = os.environ.get("STARWORK_INSECURE_TLS", "").strip().lower() in ("1", "true", "yes")
    if host in ("localhost", "127.0.0.1", "::1") or insecure:
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
    try:
        with urllib.request.urlopen(req, timeout=10, context=ctx) as resp:
            if resp.status == 200:
                return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError:
        return None
    except Exception:
        return None
    return None
