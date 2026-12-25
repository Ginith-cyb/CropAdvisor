import math
import httpx

from datetime import datetime, timedelta, timezone

API_URL = "https://api.open-meteo.com/v1/forecast"
PAST_DAYS = 14
FORECAST_DAYS = 7

CURRENT_FIELDS = (
    "temperature_2m",
    "relative_humidity_2m",
    "wind_speed_10m",
    "soil_moisture_3_to_9cm",
)
DAILY_FIELDS = (
    "temperature_2m_max",
    "temperature_2m_min",
    "rain_sum",
    "showers_sum",
    "precipitation_probability_max",
    "wind_speed_10m_max",
    "et0_fao_evapotranspiration",
)


class WeatherDataError(ValueError):
    pass


def number(value, minimum=None, maximum=None):
    if value is None:
        return None
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(value)
    ):
        raise WeatherDataError("Invalid numerical value")
    if minimum is not None and value < minimum:
        raise WeatherDataError("Value below valid range")
    if maximum is not None and value > maximum:
        raise WeatherDataError("Value above valid range")
    return value


def validate_coordinates(latitude, longitude):
    if latitude is None or longitude is None:
        raise WeatherDataError("Location required")
    number(latitude, -90, 90)
    number(longitude, -180, 180)


def summarize_week(days):
    rainfall = [day["rainfall_mm"] for day in days]
    temperatures = [day["maximum_temperature_c"] for day in days]
    return {
        "start_date": days[0]["date"],
        "end_date": days[-1]["date"],
        "total_rainfall_mm": (
            round(sum(rainfall), 2)
            if all(v is not None for v in rainfall)
            else None
        ),
        "average_maximum_temperature_c": (
            round(sum(temperatures) / len(days), 2)
            if all(v is not None for v in temperatures)
            else None
        ),
    }


def difference(new, old):
    if new is None or old is None:
        return None
    return round(new - old, 2)



def validate_weather_metadata(data, retrieved_at):

    from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

    expected_units = {
        "current_units": {
            "temperature_2m": "\u00b0C",
            "relative_humidity_2m": "%",
            "wind_speed_10m": "km/h",
            "soil_moisture_3_to_9cm": "m\u00b3/m\u00b3"
        },
        "daily_units": {
            "temperature_2m_max": "\u00b0C",
            "temperature_2m_min": "\u00b0C",
            "rain_sum": "mm",
            "showers_sum": "mm",
            "precipitation_probability_max": "%",
            "wind_speed_10m_max": "km/h",
            "et0_fao_evapotranspiration": "mm"
        }
    }

    for section, fields in expected_units.items():

        units = data.get(section)

        if not isinstance(units, dict):
            raise WeatherDataError("Missing weather units")

        for field, expected in fields.items():

            if units.get(field) != expected:
                raise WeatherDataError(
                    "Incorrect weather unit: " + field
                )

    zone_name = data.get("timezone")
    offset = data.get("utc_offset_seconds")

    if type(offset) is not int:
        raise WeatherDataError("Invalid UTC offset")

    if retrieved_at.utcoffset() is None:
        raise WeatherDataError("Timezone-aware time required")

    if zone_name in ("Asia/Kolkata", "Asia/Calcutta"):
        expected_offset = 19800
    else:
        try:
            zone = ZoneInfo(zone_name)
            expected_offset = int(
                retrieved_at.astimezone(zone)
                .utcoffset().total_seconds()
            )
        except (ZoneInfoNotFoundError, TypeError, ValueError):
            raise WeatherDataError("Unknown timezone")

    if offset != expected_offset:
        raise WeatherDataError("Timezone offset mismatch")


def parse_weather(data, retrieved_at):
    validate_weather_metadata(data, retrieved_at)
    if retrieved_at.utcoffset() is None:
        raise WeatherDataError("Timezone-aware time required")

    offset = data["utc_offset_seconds"]
    if type(offset) is not int:
        raise WeatherDataError("Invalid timezone offset")
    number(offset, -43200, 50400)

    zone_name = data["timezone"]
    if not isinstance(zone_name, str) or not zone_name.strip():
        raise WeatherDataError("Missing timezone")

    local_zone = timezone(timedelta(seconds=offset))
    local_now = retrieved_at.astimezone(local_zone)
    today = local_now.date()
    current = data["current"]
    daily = data["daily"]

    current_time = datetime.fromisoformat(current["time"])
    if current_time.tzinfo is None:
        current_time = current_time.replace(tzinfo=local_zone)

    age = (retrieved_at - current_time).total_seconds()
    if age > 5400 or age < -900:
        raise WeatherDataError("Stale or invalid current weather timestamp")

    expected_dates = [
        (today + timedelta(days=i)).isoformat()
        for i in range(-PAST_DAYS, FORECAST_DAYS)
    ]
    received = daily["time"]

    if not isinstance(received, list) or not received:
        raise WeatherDataError("Missing weather dates")

    first = datetime.strptime(
        received[0], "%Y-%m-%d"
    ).date()

    if received != [
        (first + timedelta(days=i)).isoformat()
        for i in range(len(received))
    ]:
        raise WeatherDataError("Invalid or unordered weather dates")

    for field in DAILY_FIELDS:
        if not isinstance(daily[field], list) or len(daily[field]) != len(received):
            raise WeatherDataError("Weather array length mismatch")

    positions = {
        day: i for i, day in enumerate(received)
    }

    if any(day not in positions for day in expected_dates):
        raise WeatherDataError("Required weather dates unavailable")

    daily = {
        field: [
            daily[field][positions[day]]
            for day in expected_dates
        ]
        for field in ("time", *DAILY_FIELDS)
    }

    days = []
    for i, day in enumerate(expected_dates):
        minimum = number(daily["temperature_2m_min"][i])
        maximum = number(daily["temperature_2m_max"][i])
        if minimum is not None and maximum is not None and minimum > maximum:
            raise WeatherDataError("Invalid temperature range")

        rain = number(daily["rain_sum"][i], 0)
        showers = number(daily["showers_sum"][i], 0)
        rainfall = (
            round(rain + showers, 2)
            if rain is not None and showers is not None
            else None
        )
        probability = number(daily["precipitation_probability_max"][i], 0, 100)
        days.append({
            "date": day,
            "minimum_temperature_c": minimum,
            "maximum_temperature_c": maximum,
            "rainfall_mm": rainfall,
            "maximum_hourly_precipitation_probability": (
                probability if i >= PAST_DAYS else None
            ),
            "maximum_wind_speed_kmh": number(daily["wind_speed_10m_max"][i], 0),
            "reference_evapotranspiration_mm": number(
                daily["et0_fao_evapotranspiration"][i], 0
            ),
            "data_type": (
                "historical_model_estimate" if i < PAST_DAYS else "forecast"
            ),
        })

    previous_week = summarize_week(days[0:7])
    recent_week = summarize_week(days[7:14])
    return {
        "status": "success",
        "source": "Open-Meteo",
        "timezone": zone_name,
        "utc_offset_seconds": offset,
        "retrieved_at": retrieved_at.isoformat(),
        "reference_date": today.isoformat(),
        "current": {
            "valid_at": current_time.isoformat(),
            "temperature_c": number(current["temperature_2m"]),
            "relative_humidity_percent": number(current["relative_humidity_2m"], 0, 100),
            "wind_speed_kmh": number(current["wind_speed_10m"], 0),
            "modelled_soil_moisture_3_to_9cm": number(
                current["soil_moisture_3_to_9cm"], 0, 1
            ),
        },
        "historical_days": days[:PAST_DAYS],
        "previous_week": previous_week,
        "recent_week": recent_week,
        "week_over_week": {
            "rainfall_change_mm": difference(
                recent_week["total_rainfall_mm"], previous_week["total_rainfall_mm"]
            ),
            "average_max_temperature_change_c": difference(
                recent_week["average_maximum_temperature_c"],
                previous_week["average_maximum_temperature_c"],
            ),
        },
        "today": days[PAST_DAYS],
        "tomorrow": days[PAST_DAYS + 1],
        "forecast_days": days[PAST_DAYS:],
        "limitations": [
            "Weather values are model estimates.",
            "Forecasts are uncertain and may change.",
            "Past rainfall cannot guarantee future rain.",
            "Maximum hourly precipitation probability is not a whole-day probability.",
            "Modelled soil moisture is not a direct field measurement.",
            "Reference evapotranspiration is not a crop-specific irrigation requirement.",
        ],
    }


def fetch_weather(latitude, longitude):
    validate_coordinates(latitude, longitude)
    params = {
        "latitude": latitude,
        "longitude": longitude,
        "timezone": "auto",
        "past_days": PAST_DAYS + 1,
        "forecast_days": FORECAST_DAYS + 1,
        "temperature_unit": "celsius",
        "wind_speed_unit": "kmh",
        "precipitation_unit": "mm",
        "current": ",".join(CURRENT_FIELDS),
        "daily": ",".join(DAILY_FIELDS),
    }
    try:
        response = httpx.get(
            API_URL,
            params=params,
            timeout=httpx.Timeout(10.0, connect=5.0),
            follow_redirects=False,
        )
        response.raise_for_status()
        return parse_weather(response.json(), datetime.now(timezone.utc))
    except (httpx.HTTPError, ValueError, KeyError, TypeError, IndexError) as error:
        return {
            "status": "weather_unavailable",
            "source": "Open-Meteo",
            "error": type(error).__name__,
        }
