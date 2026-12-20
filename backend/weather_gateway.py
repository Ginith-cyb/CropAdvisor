"""Backend weather handoff. Only server-authenticated owner IDs may be used.
Location confirmation must be collected by the UI; do not infer consent here.
Cache is process-local, bounded, and never treated as live weather.
"""
from collections import OrderedDict
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from threading import RLock
import httpx
import time
from weather_service import (API_URL, CURRENT_FIELDS, DAILY_FIELDS, PAST_DAYS,
                             FORECAST_DAYS, WeatherDataError, number,
                             validate_coordinates, parse_weather)

GEOCODING_URL = 'https://geocoding-api.open-meteo.com/v1/search'
HOURLY_UNITS = {'temperature_2m': '°C', 'relative_humidity_2m': '%',
                'wind_speed_10m': 'km/h', 'precipitation_probability': '%',
                'precipitation': 'mm'}
LANGUAGES = {'en', 'ta', 'kn'}


def search_locations(query, language='en'):
    """Return candidate settlements in India; never auto-confirm a result."""
    if not isinstance(query, str) or not 2 <= len(query.strip()) <= 120:
        raise ValueError('Location search must contain 2–120 characters')
    if language not in LANGUAGES:
        raise ValueError('Unsupported language')
    query = query.strip()
    query = {'mysore': 'Mysuru', 'bangalore': 'Bengaluru'}.get(query.casefold(), query)
    try:
        response = httpx.get(GEOCODING_URL, params={'name': query, 'count': 20,
            'language': language, 'countryCode': 'IN'}, timeout=httpx.Timeout(8, connect=4),
            follow_redirects=False)
        response.raise_for_status()
        candidates = []
        for item in response.json().get('results', []):
            if item.get('country_code') != 'IN' or not str(item.get('feature_code', '')).startswith('PPL'):
                continue
            validate_coordinates(item['latitude'], item['longitude'])
            if not isinstance(item.get('name'), str) or not item['name'].strip():
                continue
            label = ', '.join(str(item[k]) for k in ('name', 'admin2', 'admin1', 'country') if item.get(k))
            candidates.append({'id': item.get('id'), 'label': label[:240],
                'latitude': item['latitude'], 'longitude': item['longitude'],
                'timezone': item.get('timezone'), 'confirmed': False})
            if len(candidates) == 8:
                break
        return {'status': 'confirmation_required' if candidates else 'no_locations', 'candidates': candidates, 'source': 'Open-Meteo geocoding', 'attribution': 'GeoNames'}
    except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError):
        return {'status': 'location_search_unavailable', 'candidates': [], 'source': 'Open-Meteo geocoding', 'attribution': 'GeoNames'}


def parse_hourly(data, retrieved_at, offset):
    units, hourly = data['hourly_units'], data['hourly']
    times = hourly['time']
    if not isinstance(times, list) or not times:
        raise WeatherDataError('Missing hourly timestamps')
    for field, unit in HOURLY_UNITS.items():
        if units.get(field) != unit or not isinstance(hourly[field], list) or len(hourly[field]) != len(times):
            raise WeatherDataError('Invalid hourly units or array length')
    zone = timezone(timedelta(seconds=offset))
    stamps = []
    for value in times:
        stamp = datetime.fromisoformat(value)
        if stamp.tzinfo is None:
            stamp = stamp.replace(tzinfo=zone)
        if stamp.utcoffset() != zone.utcoffset(None) or stamp.minute or stamp.second or stamp.microsecond:
            raise WeatherDataError('Invalid hourly timestamp')
        if stamps and stamp - stamps[-1] != timedelta(hours=1):
            raise WeatherDataError('Missing or unordered hourly timestamps')
        stamps.append(stamp)
    local = retrieved_at.astimezone(zone)
    start = local.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
    selected = [(i, stamp) for i, stamp in enumerate(stamps) if start <= stamp < start + timedelta(hours=24)]
    if len(selected) != 24 or selected[0][1] != start:
        raise WeatherDataError('Next 24 hourly forecasts unavailable')
    return [{'valid_at': stamp.isoformat(),
             'temperature_c': number(hourly['temperature_2m'][i]),
             'relative_humidity_percent': number(hourly['relative_humidity_2m'][i], 0, 100),
             'wind_speed_kmh': number(hourly['wind_speed_10m'][i], 0),
             'preceding_hour_precipitation_probability_percent': number(hourly['precipitation_probability'][i], 0, 100),
             'preceding_hour_precipitation_mm': number(hourly['precipitation'][i], 0)} for i, stamp in selected]


def fetch_weather_bundle(latitude, longitude):
    """One API call for daily, current and hourly data; daily parser is reused."""
    validate_coordinates(latitude, longitude)
    params = {'latitude': latitude, 'longitude': longitude, 'timezone': 'auto',
              'past_days': PAST_DAYS + 1, 'forecast_days': FORECAST_DAYS + 1,
              'temperature_unit': 'celsius', 'wind_speed_unit': 'kmh',
              'precipitation_unit': 'mm', 'current': ','.join(CURRENT_FIELDS),
              'daily': ','.join(DAILY_FIELDS), 'hourly': ','.join(HOURLY_UNITS)}
    try:
        for attempt in range(2):

            try:
                response = httpx.get(
                    API_URL,
                    params=params,
                    timeout=httpx.Timeout(10, connect=5),
                    follow_redirects=False
                )

                response.raise_for_status()
                break

            except httpx.HTTPStatusError as error:

                if (
                    attempt == 1
                    or error.response.status_code not in (502, 503, 504)
                    or error.response.headers.get("Retry-After")
                ):
                    raise

            except (httpx.TimeoutException, httpx.NetworkError):

                if attempt == 1:
                    raise

            time.sleep(0.3)

        data = response.json()
        now = datetime.now(timezone.utc)
        result = parse_weather(data, now)
        # If hourly data is malformed, retain validated daily data, not invented hourly values.
        try:
            result['hourly_next_24'] = parse_hourly(data, now, result['utc_offset_seconds'])
            result['hourly_status'] = 'success'
        except (ValueError, KeyError, TypeError, IndexError, AttributeError):
            result['hourly_next_24'] = []
            result['hourly_status'] = 'unavailable'
        return result
    except (httpx.HTTPError, ValueError, KeyError, TypeError, IndexError, AttributeError) as error:
        return {'status': 'weather_unavailable', 'source': 'Open-Meteo', 'error': type(error).__name__}



def snapshot_clock(snapshot, now):

    try:
        retrieved = datetime.fromisoformat(
            snapshot["retrieved_at"]
        )

        if retrieved.tzinfo is None:
            return None

        zone = timezone(
            timedelta(seconds=snapshot["utc_offset_seconds"])
        )

        local_now = now.astimezone(zone)
        local_retrieved = retrieved.astimezone(zone)

        age = now - retrieved

        if age < timedelta(0):
            return None

        if (
            snapshot["reference_date"] != local_now.date().isoformat()
            or local_retrieved.date() != local_now.date()
        ):
            return None

        same_hour = (
            local_now.replace(minute=0, second=0, microsecond=0)
            ==
            local_retrieved.replace(minute=0, second=0, microsecond=0)
        )

        return age, same_hour, zone

    except (ValueError, TypeError, KeyError, OverflowError):
        return None


class WeatherGateway:

    def __init__(
        self,
        max_entries=64,
        cache_minutes=60,
        fresh_minutes=5,
        clock=None
    ):

        if not 1 <= max_entries <= 512:
            raise ValueError("Invalid cache capacity")

        if not 1 <= cache_minutes <= 60:
            raise ValueError("Invalid cache duration")

        if not 0 <= fresh_minutes <= 15:
            raise ValueError("Invalid freshness duration")

        self.max_entries = max_entries
        self.ttl = timedelta(minutes=cache_minutes)

        self.fresh_ttl = min(
            self.ttl,
            timedelta(minutes=fresh_minutes)
        )

        self.cache = OrderedDict()
        self.lock = RLock()
        self.clock = clock or (
            lambda: datetime.now(timezone.utc)
        )

    def prune(self, now):

        for key, snapshot in list(self.cache.items()):

            state = snapshot_clock(snapshot, now)

            if state is None or state[0] > self.ttl:
                self.cache.pop(key, None)

    def get(self, owner_id, location):

        if not isinstance(owner_id, str) or not owner_id.strip():
            raise ValueError("Authenticated owner required")

        if (
            not isinstance(location, dict)
            or location.get("confirmed") is not True
        ):
            return {"status": "location_confirmation_required"}

        lat = location.get("latitude")
        lon = location.get("longitude")

        validate_coordinates(lat, lon)

        key = (owner_id, float(lat), float(lon))

        now = self.clock()

        # Check recent cache before making a network request.

        with self.lock:

            self.prune(now)

            saved = self.cache.get(key)

            if saved is not None:

                state = snapshot_clock(saved, now)

                if (
                    state is not None
                    and self.fresh_ttl > timedelta(0)
                    and state[0] <= self.fresh_ttl
                    and state[1]
                    and weather_facts(saved, now) is not None
                ):

                    self.cache.move_to_end(key)

                    result = deepcopy(saved)

                    result["delivery_mode"] = "fresh_cache"
                    result["cache_age_seconds"] = int(
                        state[0].total_seconds()
                    )

                    return result

        # Network requests must not hold the cache lock.

        result = fetch_weather_bundle(lat, lon)
        now = self.clock()

        with self.lock:

            self.prune(now)

            if result.get("status") == "success":

                result["delivery_mode"] = "live_retrieval"

                if weather_facts(result, now) is not None:

                    self.cache[key] = deepcopy(result)
                    self.cache.move_to_end(key)

                    while len(self.cache) > self.max_entries:
                        self.cache.popitem(last=False)

                    return result

            saved = self.cache.get(key)

            if saved is not None:

                state = snapshot_clock(saved, now)

                if state is not None:

                    self.cache.move_to_end(key)

                    result = deepcopy(saved)

                    result["status"] = "cached_weather"
                    result["delivery_mode"] = "cached_display_only"
                    result["cache_age_seconds"] = int(
                        state[0].total_seconds()
                    )

                    return result

        return {
            "status": "weather_unavailable",
            "source": "Open-Meteo"
        }

    def clear_owner(self, owner_id):

        with self.lock:

            for key in list(self.cache):

                if key[0] == owner_id:
                    del self.cache[key]


def weather_facts(result, now=None):

    if not isinstance(result, dict):
        return None

    if (
        result.get("status") != "success"
        or result.get("delivery_mode") not in (
            "live_retrieval", "fresh_cache"
        )
    ):
        return None

    now = now or datetime.now(timezone.utc)

    state = snapshot_clock(result, now)

    if state is None or state[0] > timedelta(minutes=15):
        return None

    age, same_hour, zone = state

    try:

        local = now.astimezone(zone)

        if result["today"]["date"] != local.date().isoformat():
            return None

        if result["tomorrow"]["date"] != (
            local.date() + timedelta(days=1)
        ).isoformat():
            return None

        fields = (
            "source", "timezone", "retrieved_at",
            "reference_date", "current",
            "previous_week", "recent_week", "week_over_week",
            "today", "tomorrow", "forecast_days",
            "hourly_next_24", "hourly_status", "limitations"
        )

        facts = deepcopy({
            field: result[field] for field in fields
        })

        facts["delivery_mode"] = result["delivery_mode"]
        facts["snapshot_age_seconds"] = int(age.total_seconds())

        # Discard hourly data if its original time window has passed.

        if not same_hour:
            facts["hourly_next_24"] = []
            facts["hourly_status"] = "unavailable"

        return facts

    except (ValueError, TypeError, KeyError):
        return None



def tomorrow_voice(facts, language):

    from weather_language import tomorrow_voice as render

    return render(facts, language)
