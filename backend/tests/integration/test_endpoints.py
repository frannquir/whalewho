"""Every endpoint, over ASGI, in demo mode.

Ported from the throwaway ``smoke_tmp.py`` that printed these responses for a
human to eyeball. The assertions are the part that was missing: for each of the
twelve routes this checks the status, the envelope, the provenance, *and* that
the payload actually validates against the Pydantic model the route advertises —
so a schema and its handler cannot drift apart while both keep returning 200.

The two error cases matter just as much: a bad address and a bad cursor are the
client's fault, and the contract says they come back as RFC 7807
``application/problem+json`` with the ``request_id`` that is also in the logs.

Demo mode is on and the scheduler is off (both from the ``settings`` fixture), so
every answer here is fixture-served and deterministic.
"""

from __future__ import annotations

from typing import Any

import httpx
import pytest
from pydantic import TypeAdapter

from app.errors import CONTENT_TYPE
from app.schemas.common import Envelope
from app.schemas.meta import (
    HealthStatus,
    ProvidersPanel,
    ReadinessStatus,
    StatsOverview,
)
from app.schemas.tokens import Candle, TokenOverview, TokenSummary
from app.schemas.wallets import Holding, TradePage, WalletStats, WalletSummary

MINT = "DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263"
ADDRESS = "86xCnPeV69n6t3DnyGvkKobf9FdN2H9oiVDdaMpo2MMY"

# (id, path, model of the `data` member)
ENVELOPED: list[tuple[str, str, Any]] = [
    ("trending", "/api/v1/tokens/trending?limit=3", list[TokenSummary]),
    ("token-overview", f"/api/v1/tokens/{MINT}", TokenOverview),
    ("token-candles", f"/api/v1/tokens/{MINT}/candles?interval=1h&limit=3", list[Candle]),
    ("token-trades", f"/api/v1/tokens/{MINT}/trades?limit=2", TradePage),
    ("wallet-summary", f"/api/v1/wallets/{ADDRESS}", WalletSummary),
    ("wallet-holdings", f"/api/v1/wallets/{ADDRESS}/holdings", list[Holding]),
    ("wallet-trades", f"/api/v1/wallets/{ADDRESS}/trades?limit=3", TradePage),
    ("wallet-stats", f"/api/v1/wallets/{ADDRESS}/stats", WalletStats),
    ("stats-overview", "/api/v1/stats/overview", StatsOverview),
]

# Service introspection describes this process rather than upstream data, so it
# is deliberately not wrapped in the envelope.
BARE: list[tuple[str, str, Any]] = [
    ("meta-providers", "/api/v1/meta/providers", ProvidersPanel),
    ("healthz", "/api/v1/healthz", HealthStatus),
    ("readyz", "/api/v1/readyz", ReadinessStatus),
]


@pytest.mark.parametrize(
    ("path", "payload_model"),
    [pytest.param(path, model, id=name) for name, path, model in ENVELOPED],
)
async def test_enveloped_endpoints_serve_a_validated_snapshot(
    client: httpx.AsyncClient, envelope_of, path: str, payload_model: Any
) -> None:
    response = await client.get(path)

    assert response.status_code == 200
    body = envelope_of(response)
    # Demo mode means no live provider is even attempted, so anything other than
    # `snapshot` would mean the fallback path is not the one being exercised.
    assert body["meta"]["source"] == "snapshot"
    assert body["meta"]["stale"] is True

    # Validating the whole envelope rather than just `data` also proves `meta`
    # itself still matches the freshness contract every client branches on.
    TypeAdapter(Envelope[payload_model]).validate_python(body)


@pytest.mark.parametrize(
    ("path", "model"),
    [pytest.param(path, model, id=name) for name, path, model in BARE],
)
async def test_introspection_endpoints_match_their_schema(
    client: httpx.AsyncClient, path: str, model: Any
) -> None:
    response = await client.get(path)

    assert response.status_code == 200
    body = response.json()
    assert "meta" not in body, "introspection describes the service, not upstream data"
    model.model_validate(body)


@pytest.mark.parametrize(
    ("path", "expected_title"),
    [
        pytest.param(
            "/api/v1/wallets/NOTVALID/holdings",
            "Request validation failed",
            id="bad-address",
        ),
        pytest.param(
            f"/api/v1/wallets/{ADDRESS}/trades?cursor=zzzz!!!",
            "Invalid pagination cursor",
            id="bad-cursor",
        ),
    ],
)
async def test_client_errors_are_rfc7807_problems(
    client: httpx.AsyncClient, path: str, expected_title: str
) -> None:
    response = await client.get(path)

    assert response.status_code == 422
    assert response.headers["content-type"].startswith(CONTENT_TYPE)
    body = response.json()
    assert body["title"] == expected_title
    assert body["status"] == 422
    assert body["instance"] == path.split("?")[0]
    # The id that is also stamped on the server-side log line for this request:
    # without it a screenshot of a failure is not greppable against the logs.
    assert body["request_id"]
    assert body["request_id"] == response.headers["X-Request-ID"]


async def test_openapi_schema_builds(client: httpx.AsyncClient) -> None:
    """A response model that cannot be rendered to JSON Schema breaks /docs only.

    Cheap to assert here, and otherwise not noticed until someone opens the page.
    """
    def template(path: str) -> str:
        return path.split("?")[0].replace(MINT, "{mint}").replace(ADDRESS, "{address}")

    response = await client.get("/openapi.json")

    assert response.status_code == 200
    documented = set(response.json()["paths"])
    assert {template(path) for _, path, _ in ENVELOPED + BARE} <= documented
