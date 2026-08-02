"""Docker HEALTHCHECK probe.

A separate script rather than an inline shell one-liner so the Dockerfile's
HEALTHCHECK can use exec form (no shell, no quoting to get wrong). Hits
``/healthz`` — liveness only, matching that endpoint's own contract: it
touches no dependency, so a database blip must not fail the container health
check any more than it fails the request itself.
"""

from __future__ import annotations

import os
import sys
import urllib.request

port = os.environ.get("PORT", "8000")
url = f"http://127.0.0.1:{port}/healthz"

try:
    with urllib.request.urlopen(url, timeout=2) as response:
        sys.exit(0 if response.status == 200 else 1)
except OSError:
    sys.exit(1)
