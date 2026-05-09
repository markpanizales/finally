"""Tests for SSE streaming endpoint."""

from __future__ import annotations

import asyncio
import json
from unittest.mock import MagicMock

import pytest
from fastapi import FastAPI
from fastapi.routing import APIRouter
from fastapi.testclient import TestClient

from app.market.cache import PriceCache
from app.market.stream import _generate_events, create_stream_router


def _make_request(disconnected_after: int = 0) -> MagicMock:
    """Create a mock FastAPI Request that disconnects after N is_disconnected() calls."""
    request = MagicMock()
    request.client = MagicMock()
    request.client.host = "127.0.0.1"
    call_count = 0

    async def is_disconnected() -> bool:
        nonlocal call_count
        call_count += 1
        return call_count > disconnected_after

    request.is_disconnected = is_disconnected
    return request


class TestCreateStreamRouter:
    """Tests for the create_stream_router factory."""

    def test_returns_api_router(self):
        """create_stream_router returns a FastAPI APIRouter."""
        cache = PriceCache()
        router = create_stream_router(cache)
        assert isinstance(router, APIRouter)

    def test_router_has_prices_route(self):
        """The router exposes GET /prices (prefix is /api/stream, route is /prices)."""
        cache = PriceCache()
        router = create_stream_router(cache)
        paths = [route.path for route in router.routes]
        assert "/prices" in paths

    def test_router_has_correct_prefix(self):
        """The router's prefix is /api/stream."""
        cache = PriceCache()
        router = create_stream_router(cache)
        assert router.prefix == "/api/stream"

    def test_router_mounts_into_app(self):
        """The router mounts into a FastAPI app at /api/stream/prices."""
        cache = PriceCache()
        router = create_stream_router(cache)
        app = FastAPI()
        app.include_router(router)
        routes = {r.path for r in app.routes}
        assert "/api/stream/prices" in routes


class TestGenerateEvents:
    """Tests for the _generate_events async generator."""

    @pytest.mark.asyncio
    async def test_first_event_is_retry_directive(self):
        """First yielded value is the SSE retry directive."""
        cache = PriceCache()
        request = _make_request(disconnected_after=0)
        events = []

        async for event in _generate_events(cache, request, interval=0.0):
            events.append(event)
            break

        assert events[0] == "retry: 1000\n\n"

    @pytest.mark.asyncio
    async def test_stops_on_client_disconnect(self):
        """Generator terminates when request.is_disconnected() returns True."""
        cache = PriceCache()
        cache.update("AAPL", 190.00)
        request = _make_request(disconnected_after=1)
        events = []

        async for event in _generate_events(cache, request, interval=0.0):
            events.append(event)

        # Generator must finish and not run forever
        assert len(events) >= 1
        assert events[0] == "retry: 1000\n\n"

    @pytest.mark.asyncio
    async def test_sends_price_data_when_cache_has_prices(self):
        """Generator emits data events when the cache has prices."""
        cache = PriceCache()
        cache.update("AAPL", 190.50)
        cache.update("GOOGL", 175.25)
        request = _make_request(disconnected_after=2)
        events = []

        async for event in _generate_events(cache, request, interval=0.0):
            events.append(event)

        data_events = [e for e in events if e.startswith("data:")]
        assert len(data_events) >= 1

        payload = json.loads(data_events[0][len("data: "):].strip())
        assert "AAPL" in payload
        assert "GOOGL" in payload

    @pytest.mark.asyncio
    async def test_data_event_contains_all_price_update_fields(self):
        """Data events contain every expected PriceUpdate field."""
        cache = PriceCache()
        cache.update("AAPL", 190.50)
        request = _make_request(disconnected_after=2)
        events = []

        async for event in _generate_events(cache, request, interval=0.0):
            events.append(event)

        data_events = [e for e in events if e.startswith("data:")]
        assert len(data_events) >= 1

        payload = json.loads(data_events[0][len("data: "):].strip())
        aapl = payload["AAPL"]
        for field in ("ticker", "price", "previous_price", "timestamp", "change", "change_percent", "direction"):
            assert field in aapl, f"Missing field: {field}"
        assert aapl["ticker"] == "AAPL"
        assert aapl["price"] == 190.50

    @pytest.mark.asyncio
    async def test_empty_cache_emits_no_data_events(self):
        """No data events are emitted when the cache is empty."""
        cache = PriceCache()
        request = _make_request(disconnected_after=3)
        events = []

        async for event in _generate_events(cache, request, interval=0.0):
            events.append(event)

        data_events = [e for e in events if e.startswith("data:")]
        assert len(data_events) == 0

    @pytest.mark.asyncio
    async def test_no_duplicate_events_when_cache_unchanged(self):
        """Generator does not re-emit data if the cache version hasn't changed."""
        cache = PriceCache()
        cache.update("AAPL", 190.50)
        # Allow 4 loop iterations; cache never changes
        request = _make_request(disconnected_after=4)
        events = []

        async for event in _generate_events(cache, request, interval=0.0):
            events.append(event)

        data_events = [e for e in events if e.startswith("data:")]
        # Only one data event — version only advances on the initial write
        assert len(data_events) == 1

    @pytest.mark.asyncio
    async def test_emits_new_event_when_cache_updates(self):
        """A new data event is emitted each time the cache version advances."""
        cache = PriceCache()
        cache.update("AAPL", 190.00)

        call_count = 0

        async def is_disconnected() -> bool:
            nonlocal call_count
            call_count += 1
            if call_count == 2:
                cache.update("AAPL", 191.00)  # Bump cache on second check
            return call_count > 5

        request = MagicMock()
        request.client = MagicMock()
        request.client.host = "127.0.0.1"
        request.is_disconnected = is_disconnected

        events = []
        async for event in _generate_events(cache, request, interval=0.0):
            events.append(event)

        data_events = [e for e in events if e.startswith("data:")]
        # First event at 190.00, second event at 191.00
        assert len(data_events) >= 2

    @pytest.mark.asyncio
    async def test_handles_request_with_no_client(self):
        """Generator handles requests where request.client is None."""
        cache = PriceCache()
        cache.update("AAPL", 190.00)

        request = MagicMock()
        request.client = None
        call_count = 0

        async def is_disconnected() -> bool:
            nonlocal call_count
            call_count += 1
            return call_count > 1

        request.is_disconnected = is_disconnected
        events = []

        async for event in _generate_events(cache, request, interval=0.0):
            events.append(event)

        assert len(events) >= 1

    @pytest.mark.asyncio
    async def test_handles_cancelled_error_gracefully(self):
        """Generator cleans up gracefully on asyncio.CancelledError."""
        cache = PriceCache()
        cache.update("AAPL", 190.00)

        call_count = 0

        async def is_disconnected() -> bool:
            nonlocal call_count
            call_count += 1
            if call_count >= 2:
                raise asyncio.CancelledError()
            return False

        request = MagicMock()
        request.client = MagicMock()
        request.client.host = "127.0.0.1"
        request.is_disconnected = is_disconnected

        events = []
        # _generate_events catches CancelledError internally, so the async for completes
        async for event in _generate_events(cache, request, interval=0.0):
            events.append(event)

        assert len(events) >= 1  # At minimum the retry directive was yielded

    @pytest.mark.asyncio
    async def test_data_event_format_is_valid_sse(self):
        """Data events follow the 'data: ...\n\n' SSE format."""
        cache = PriceCache()
        cache.update("AAPL", 190.50)
        request = _make_request(disconnected_after=2)
        events = []

        async for event in _generate_events(cache, request, interval=0.0):
            events.append(event)

        data_events = [e for e in events if e.startswith("data:")]
        assert len(data_events) >= 1
        for event in data_events:
            assert event.startswith("data: "), "SSE data event must start with 'data: '"
            assert event.endswith("\n\n"), "SSE event must end with double newline"


class TestStreamEndpointIntegration:
    """Integration tests using FastAPI TestClient."""

    def test_prices_endpoint_content_type(self):
        """GET /api/stream/prices returns text/event-stream content type."""
        cache = PriceCache()
        cache.update("AAPL", 190.00)
        router = create_stream_router(cache)
        app = FastAPI()
        app.include_router(router)

        with TestClient(app, raise_server_exceptions=False) as client:
            with client.stream("GET", "/api/stream/prices") as response:
                assert response.status_code == 200
                assert "text/event-stream" in response.headers.get("content-type", "")

    def test_prices_endpoint_cache_control_header(self):
        """GET /api/stream/prices sets Cache-Control: no-cache."""
        cache = PriceCache()
        router = create_stream_router(cache)
        app = FastAPI()
        app.include_router(router)

        with TestClient(app, raise_server_exceptions=False) as client:
            with client.stream("GET", "/api/stream/prices") as response:
                assert response.headers.get("cache-control") == "no-cache"

    def test_prices_endpoint_connection_keep_alive_header(self):
        """GET /api/stream/prices sets Connection: keep-alive."""
        cache = PriceCache()
        router = create_stream_router(cache)
        app = FastAPI()
        app.include_router(router)

        with TestClient(app, raise_server_exceptions=False) as client:
            with client.stream("GET", "/api/stream/prices") as response:
                assert response.headers.get("connection") == "keep-alive"
