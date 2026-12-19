"""Backend weather handoff. Only server-authenticated owner IDs may be used.
Location confirmation must be collected by the UI; do not infer consent here.
Cache is process-local, bounded, and never treated as live weather.
"""
from collections import OrderedDict
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from threading import RLock
import httpx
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
        response = httpx.get(API_URL, params=params, timeout=httpx.Timeout(10, connect=5), follow_redirects=False)
        response.raise_for_status()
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


class WeatherGateway:
    """Bounded per-owner/location cache. Cached snapshots are display-only."""
    def __init__(self, max_entries=64, cache_minutes=60):
        if not 1 <= max_entries <= 512 or not 1 <= cache_minutes <= 60:
            raise ValueError('Invalid cache limits')
        self.max_entries = max_entries
        self.ttl = timedelta(minutes=cache_minutes)
        self.cache = OrderedDict()
        self.lock = RLock()

    def get(self, owner_id, location):
        if not isinstance(owner_id, str) or not owner_id.strip():
            raise ValueError('Authenticated owner required')
        if not isinstance(location, dict) or location.get('confirmed') is not True:
            return {'status': 'location_confirmation_required'}
        lat, lon = location.get('latitude'), location.get('longitude')
        validate_coordinates(lat, lon)
        key = (owner_id, float(lat), float(lon))
        result = fetch_weather_bundle(lat, lon)
        now = datetime.now(timezone.utc)
        with self.lock:
            for k, snapshot in list(self.cache.items()):
                age = now - datetime.fromisoformat(snapshot['retrieved_at'])
                if age < timedelta(0) or age > self.ttl:
                    self.cache.pop(k, None)
            if result['status'] == 'success':
                result['delivery_mode'] = 'live_retrieval'
                self.cache[key] = deepcopy(result)
                self.cache.move_to_end(key)
                while len(self.cache) > self.max_entries:
                    self.cache.popitem(last=False)
                return result
            saved = self.cache.get(key)
            if saved is not None:
                self.cache.move_to_end(key)
                saved = deepcopy(saved)
                saved['status'] = 'cached_weather'
                saved['delivery_mode'] = 'cached_display_only'
                saved['cache_age_seconds'] = int((now - datetime.fromisoformat(saved['retrieved_at'])).total_seconds())
                return saved
        return result

    def clear_owner(self, owner_id):
        with self.lock:
            for key in list(self.cache):
                if key[0] == owner_id:
                    del self.cache[key]


def weather_facts(result, now=None):
    """Trusted facts only, excluding user-entered labels and precise coordinates.
    Cached/unavailable/old data is not eligible for AI or new reports.
    """
    if result.get('status') != 'success' or result.get('delivery_mode') != 'live_retrieval':
        return None
    now = now or datetime.now(timezone.utc)
    age = now - datetime.fromisoformat(result['retrieved_at'])
    zone = timezone(timedelta(seconds=result['utc_offset_seconds']))
    if age < timedelta(0) or age > timedelta(minutes=15) or now.astimezone(zone).date().isoformat() != result['reference_date']:
        return None
    fields = ('source', 'timezone', 'retrieved_at', 'reference_date', 'current',
              'previous_week', 'recent_week', 'week_over_week', 'today', 'tomorrow',
              'forecast_days', 'hourly_next_24', 'hourly_status', 'limitations')
    return deepcopy({field: result[field] for field in fields})


def tomorrow_voice(facts, language):
    """Deterministic weather facts for TTS; never send AI output through this path.
    The argument must be the internal weather_facts result, not client JSON.
    """
    if language not in LANGUAGES:
        raise ValueError('Unsupported language')
    unavailable = {'en': 'Weather data is unavailable. Please try again later.',
                   'ta': 'வானிலை தகவல் கிடைக்கவில்லை. பின்னர் மீண்டும் முயற்சி செய்யவும்.',
                   'kn': 'ಹವಾಮಾನ ಮಾಹಿತಿ ಲಭ್ಯವಿಲ್ಲ. ನಂತರ ಮತ್ತೆ ಪ್ರಯತ್ನಿಸಿ.'}
    if facts is None:
        return unavailable[language]
    day = facts['tomorrow']
    low = number(day['minimum_temperature_c'])
    high = number(day['maximum_temperature_c'])
    probability = number(day['maximum_hourly_precipitation_probability'], 0, 100)
    if None in (low, high, probability):
        return unavailable[language]
    date = datetime.strptime(day['date'], '%Y-%m-%d').date().isoformat()
    if language == 'en':
        return (f'Open-Meteo forecast for {date}: {low:g} to {high:g} degrees Celsius. '
                f'The highest hourly precipitation probability is {probability:g} percent. '
                'This is an estimate, not a guarantee. Check actual soil moisture before irrigating.')
    if language == 'ta':
        return (f'Open-Meteo கணிப்பின்படி {date} அன்று வெப்பநிலை {low:g} முதல் {high:g} டிகிரி செல்சியஸ் வரை இருக்கும். '
                f'ஒரு மணி நேரத்திற்கான அதிகபட்ச மழைப்பொழிவு வாய்ப்பு {probability:g} சதவீதம். '
                'இது ஒரு கணிப்பு மட்டுமே. நீர்ப்பாசனம் செய்வதற்கு முன் மண்ணின் உண்மையான ஈரப்பதத்தை சரிபார்க்கவும்.')
    return (f'Open-Meteo ಮುನ್ಸೂಚನೆಯ ಪ್ರಕಾರ {date} ರಂದು ತಾಪಮಾನ {low:g} ರಿಂದ {high:g} ಡಿಗ್ರಿ ಸೆಲ್ಸಿಯಸ್ ವರೆಗೆ ಇರಬಹುದು. '
            f'ಒಂದು ಗಂಟೆಯ ಗರಿಷ್ಠ ಮಳೆಯ ಸಂಭವನೀಯತೆ {probability:g} ಶೇಕಡಾ. '
            'ಇದು ಅಂದಾಜು ಮಾತ್ರ. ನೀರಾವರಿಗೂ ಮೊದಲು ಮಣ್ಣಿನ ನಿಜವಾದ ತೇವಾಂಶವನ್ನು ಪರಿಶೀಲಿಸಿ.')
