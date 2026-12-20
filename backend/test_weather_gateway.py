from copy import deepcopy
from datetime import datetime, timedelta, timezone
from unittest.mock import patch
import unittest
import httpx
import weather_gateway as w


def fixture(now):
    zone = timezone(timedelta(hours=5, minutes=30))
    local = now.astimezone(zone)
    day = local.date()
    first = datetime.combine(day - timedelta(days=16), datetime.min.time())
    times = [(first + timedelta(hours=i)).isoformat(timespec='minutes') for i in range(24 * 25)]
    dates = [(first + timedelta(days=i)).date().isoformat() for i in range(25)]
    n = len(dates)
    return {'timezone': 'Asia/Kolkata', 'utc_offset_seconds': 19800,
            'current': {'time': local.replace(tzinfo=None, second=0, microsecond=0).isoformat(timespec='minutes'),
                'temperature_2m': 20, 'relative_humidity_2m': 60, 'wind_speed_10m': 5, 'soil_moisture_3_to_9cm': .1},
            'current_units': {'temperature_2m': '°C', 'relative_humidity_2m': '%', 'wind_speed_10m': 'km/h', 'soil_moisture_3_to_9cm': 'm³/m³'},
            'daily_units': {'temperature_2m_max': '°C', 'temperature_2m_min': '°C', 'rain_sum': 'mm', 'showers_sum': 'mm', 'precipitation_probability_max': '%', 'wind_speed_10m_max': 'km/h', 'et0_fao_evapotranspiration': 'mm'},
            'daily': {'time': dates, 'temperature_2m_max': [30]*n, 'temperature_2m_min': [18]*n,
                'rain_sum': [0]*n, 'showers_sum': [0]*n, 'precipitation_probability_max': [0]*n,
                'wind_speed_10m_max': [10]*n, 'et0_fao_evapotranspiration': [4]*n},
            'hourly_units': dict(w.HOURLY_UNITS),
            'hourly': {'time': times, 'temperature_2m': [22]*len(times), 'relative_humidity_2m': [60]*len(times),
                'wind_speed_10m': [5]*len(times), 'precipitation_probability': [0]*len(times), 'precipitation': [0]*len(times)}}


def response(payload):
    return httpx.Response(200, json=payload, request=httpx.Request('GET', 'https://example.org'))


class WeatherGatewayTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime.now(timezone.utc)
        self.data = fixture(self.now)
        self.loc = {'latitude': 12.2958, 'longitude': 76.6394, 'confirmed': True}

    def bundle(self):
        with patch('weather_gateway.httpx.get', return_value=response(self.data)) as get:
            result = w.fetch_weather_bundle(12.2958, 76.6394)
            get.assert_called_once()
        self.assertEqual(result['status'], 'success', result)
        return result

    def test_one_call_and_hourly(self):
        result = self.bundle()
        self.assertEqual(len(result['hourly_next_24']), 24)
        self.assertEqual(result['hourly_next_24'][0]['preceding_hour_precipitation_probability_percent'], 0)

    def test_bad_hourly_preserves_daily(self):
        self.data['hourly_units']['precipitation'] = 'inch'
        result = self.bundle()
        self.assertEqual(result['hourly_status'], 'unavailable')
        self.assertEqual(result['hourly_next_24'], [])

    def test_duplicate_hours(self):
        self.data['hourly']['time'][1] = self.data['hourly']['time'][0]
        self.assertEqual(self.bundle()['hourly_status'], 'unavailable')

    def test_no_confirm_no_network(self):
        with patch('weather_gateway.httpx.get') as get:
            self.assertEqual(w.WeatherGateway().get('a', {**self.loc, 'confirmed': False})['status'], 'location_confirmation_required')
            get.assert_not_called()

    def test_cache_isolation_and_clear(self):
        gateway = w.WeatherGateway(fresh_minutes=0)
        with patch('weather_gateway.fetch_weather_bundle', side_effect=[self.bundle()] + [{'status': 'weather_unavailable'}]*4):
            self.assertEqual(gateway.get('a', self.loc)['status'], 'success')
            saved = gateway.get('a', self.loc)
            self.assertEqual(saved['status'], 'cached_weather')
            self.assertIsNone(w.weather_facts(saved))
            self.assertEqual(gateway.get('b', self.loc)['status'], 'weather_unavailable')
            self.assertEqual(gateway.get('a', {**self.loc, 'latitude': 13})['status'], 'weather_unavailable')
            gateway.clear_owner('a')
            self.assertEqual(gateway.get('a', self.loc)['status'], 'weather_unavailable')

    def test_expired_cache(self):
        gateway = w.WeatherGateway()
        snapshot = self.bundle()
        snapshot['retrieved_at'] = (self.now - timedelta(hours=2)).isoformat()
        with patch('weather_gateway.fetch_weather_bundle', side_effect=[snapshot, {'status':'weather_unavailable'}]):
            gateway.get('a', self.loc)
            self.assertEqual(gateway.get('a', self.loc)['status'], 'weather_unavailable')

    def test_facts_voice_and_zero(self):
        result = self.bundle()
        result.update(delivery_mode='live_retrieval', latitude=12.2958, label='untrusted')
        facts = w.weather_facts(result)
        self.assertNotIn('latitude', facts)
        self.assertNotIn('label', facts)
        self.assertIn('0 percent', w.tomorrow_voice(facts, 'en'))
        self.assertIn('சதவீதம்', w.tomorrow_voice(facts, 'ta'))
        self.assertIn('ಶೇಕಡಾ', w.tomorrow_voice(facts, 'kn'))
        self.assertIsNone(w.weather_facts(result, self.now + timedelta(hours=1)))

    def test_candidates_never_auto_confirm(self):
        city = {'id': 1, 'name': 'Mysuru', 'country_code': 'IN', 'feature_code': 'PPL', 'latitude': 12.3, 'longitude': 76.6}
        with patch('weather_gateway.httpx.get', return_value=response({'results': [city, {**city, 'id': 2, 'feature_code': 'AIRP'}]})):
            result = w.search_locations('Mysore')
        self.assertEqual(result['status'], 'confirmation_required')
        self.assertEqual(len(result['candidates']), 1)
        self.assertIs(result['candidates'][0]['confirmed'], False)

    def test_network_error(self):
        with patch('weather_gateway.httpx.get', side_effect=httpx.ConnectError('synthetic')):
            self.assertEqual(w.fetch_weather_bundle(12, 76)['status'], 'weather_unavailable')
            self.assertEqual(w.search_locations('Mysuru')['status'], 'location_search_unavailable')


if __name__ == '__main__':
    unittest.main(verbosity=2)
