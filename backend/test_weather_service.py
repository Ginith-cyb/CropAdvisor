from copy import deepcopy
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import httpx

from weather_service import (
    parse_weather,
    fetch_weather,
    WeatherDataError
)

now = datetime(
    2026, 12, 17, 18, 49,
    tzinfo=timezone.utc
)

first = datetime(2026, 12, 2)

data = {
    "timezone": "Asia/Kolkata",
    "utc_offset_seconds": 19800,
    "current": {
        "time": "2026-12-18T00:15",
        "temperature_2m": 20,
        "relative_humidity_2m": 60,
        "wind_speed_10m": 5,
        "soil_moisture_3_to_9cm": 0.1
    },
    "daily": {
        "time": [
            (first + timedelta(days=i)).date().isoformat()
            for i in range(23)
        ],
        "temperature_2m_max": [30] * 23,
        "temperature_2m_min": [18] * 23,
        "rain_sum": [0] * 23,
        "showers_sum": [0] * 23,
        "precipitation_probability_max": [0] * 23,
        "wind_speed_10m_max": [10] * 23,
        "et0_fao_evapotranspiration": [4] * 23
    }
}


data["current_units"] = {
    "temperature_2m": "\u00b0C",
    "relative_humidity_2m": "%",
    "wind_speed_10m": "km/h",
    "soil_moisture_3_to_9cm": "m\u00b3/m\u00b3"
}

data["daily_units"] = {
    "temperature_2m_max": "\u00b0C",
    "temperature_2m_min": "\u00b0C",
    "rain_sum": "mm",
    "showers_sum": "mm",
    "precipitation_probability_max": "%",
    "wind_speed_10m_max": "km/h",
    "et0_fao_evapotranspiration": "mm"
}

result = parse_weather(data, now)

assert result["reference_date"] == "2026-12-18"
assert result["tomorrow"]["date"] == "2026-12-19"
assert len(result["historical_days"]) == 14
assert len(result["forecast_days"]) == 7

print("Midnight date alignment: PASS")

assert result["recent_week"]["total_rainfall_mm"] == 0
assert result["tomorrow"]["maximum_hourly_precipitation_probability"] == 0

print("Zero rainfall preservation: PASS")

missing = deepcopy(data)
missing["daily"]["rain_sum"][2] = None

assert parse_weather(missing, now)["previous_week"]["total_rainfall_mm"] is None

print("Missing data handling: PASS")

tests = [
    (
        "Stale weather rejection",
        lambda d: d["current"].update(
            {"time": "2026-12-17T18:00"}
        )
    ),
    (
        "Future timestamp rejection",
        lambda d: d["current"].update(
            {"time": "2026-12-18T04:00"}
        )
    ),
    (
        "Invalid humidity rejection",
        lambda d: d["current"].update(
            {"relative_humidity_2m": 110}
        )
    ),
    (
        "Duplicate date rejection",
        lambda d: d["daily"]["time"].__setitem__(
            3, d["daily"]["time"][2]
        )
    ),
    (
        "Array length mismatch rejection",
        lambda d: d["daily"]["rain_sum"].pop()
    ),
    (
        "Negative rainfall rejection",
        lambda d: d["daily"]["rain_sum"].__setitem__(5, -1)
    ),
    (
        "Invalid temperature range rejection",
        lambda d: d["daily"]["temperature_2m_min"].__setitem__(
            5, 40
        )
    )
]


tests.extend([
    (
        "Fahrenheit rejection",
        lambda d: d["current_units"].update(
            {"temperature_2m": "\u00b0F"}
        )
    ),
    (
        "Incorrect rainfall unit rejection",
        lambda d: d["daily_units"].update(
            {"rain_sum": "inch"}
        )
    ),
    (
        "Missing metadata rejection",
        lambda d: d.pop("current_units")
    ),
    (
        "Timezone mismatch rejection",
        lambda d: d.update(
            {"utc_offset_seconds": 0}
        )
    ),
    (
        "Unknown timezone rejection",
        lambda d: d.update(
            {"timezone": "Invalid/Timezone"}
        )
    )
])

passed = 3

for label, modify in tests:

    invalid = deepcopy(data)
    modify(invalid)

    try:
        parse_weather(invalid, now)
    except WeatherDataError:
        passed += 1
        print(label + ": PASS")
    else:
        raise AssertionError(label)

try:
    fetch_weather(100, 76)
except WeatherDataError:
    passed += 1
    print("Invalid coordinates rejection: PASS")
else:
    raise AssertionError("Invalid coordinates accepted")

with patch(
    "weather_service.httpx.get",
    side_effect=httpx.ConnectError("Synthetic failure")
):
    result = fetch_weather(12.2958, 76.6394)

    assert result["status"] == "weather_unavailable"

    passed += 1
    print("Network failure handling: PASS")

print(f"\nTotal passed: {passed}/17")
