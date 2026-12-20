from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import httpx
import weather_gateway as w

from test_weather_gateway import fixture, response


now = datetime(
    2026, 12, 18, 4, 28,
    tzinfo=timezone.utc
)

raw = fixture(now)

snapshot = w.parse_weather(raw, now)

snapshot["hourly_next_24"] = w.parse_hourly(
    raw, now, snapshot["utc_offset_seconds"]
)

snapshot["hourly_status"] = "success"

location = {
    "latitude": 12.2958,
    "longitude": 76.6394,
    "confirmed": True
}

clock = [now]

gateway = w.WeatherGateway(
    clock=lambda: clock[0]
)

failure = {"status": "weather_unavailable"}

with patch(
    "weather_gateway.fetch_weather_bundle",
    side_effect=[snapshot, failure]
) as fetch:

    first = gateway.get("farmer_a", location)

    assert first["delivery_mode"] == "live_retrieval"

    clock[0] += timedelta(seconds=30)

    cached = gateway.get("farmer_a", location)

    assert cached["delivery_mode"] == "fresh_cache"
    assert cached["retrieved_at"] == first["retrieved_at"]
    assert fetch.call_count == 1

    print("Fresh cache avoids repeated network request: PASS")

    assert w.weather_facts(cached, clock[0]) is not None

    print("Fresh validated snapshot eligible for AI: PASS")

    clock[0] += timedelta(minutes=3)

    fallback = gateway.get("farmer_a", location)

    assert fetch.call_count == 2
    assert fallback["status"] == "cached_weather"
    assert w.weather_facts(fallback, clock[0]) is None

    print("Hour boundary forces refresh: PASS")
    print("Display-only fallback excluded from AI: PASS")


assert w.weather_facts(
    first, now + timedelta(minutes=16)
) is None

print("Stale forecast rejected: PASS")


assert w.weather_facts(
    first, now + timedelta(days=1)
) is None

print("Incorrect local date rejected: PASS")


request = httpx.Request("GET", "https://example.org")

http_503 = httpx.Response(503, request=request)
http_429 = httpx.Response(429, request=request)

current_fixture = fixture(datetime.now(timezone.utc))

with patch(
    "weather_gateway.httpx.get",
    side_effect=[http_503, response(current_fixture)]
) as get, patch("weather_gateway.time.sleep"):

    result = w.fetch_weather_bundle(12, 76)

    assert result["status"] == "success"
    assert get.call_count == 2

print("HTTP 503 recovery: PASS")


with patch(
    "weather_gateway.httpx.get",
    return_value=http_503
) as get, patch("weather_gateway.time.sleep"):

    result = w.fetch_weather_bundle(12, 76)

    assert result["status"] == "weather_unavailable"
    assert get.call_count == 2

print("Persistent HTTP 503 retry limit: PASS")


with patch(
    "weather_gateway.httpx.get",
    return_value=http_429
) as get:

    result = w.fetch_weather_bundle(12, 76)

    assert result["status"] == "weather_unavailable"
    assert get.call_count == 1

print("HTTP 429 not retried: PASS")


with patch(
    "weather_gateway.httpx.get",
    side_effect=[
        httpx.ReadTimeout("Synthetic timeout"),
        response(current_fixture)
    ]
) as get, patch("weather_gateway.time.sleep"):

    result = w.fetch_weather_bundle(12, 76)

    assert result["status"] == "success"
    assert get.call_count == 2

print("Temporary timeout recovery: PASS")


print("\nTotal passed: 10/10")
