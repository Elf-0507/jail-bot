import datetime as dt
import unittest
from unittest.mock import patch

from campus_weather import CampusWeather, KST, NX, NY, WeatherUnavailable, phase_for, solar_minutes
import app as bot


class CampusWeatherTests(unittest.TestCase):
    def setUp(self):
        self.now = dt.datetime(2026, 12, 8, 12, 50, tzinfo=KST)
        self.service = CampusWeather()

    def snapshot(self, condition='rain'):
        return {'condition': condition, 'temperature': 8.2, 'observed_at': self.now.isoformat(), 'fetched_at': self.now.isoformat()}

    def test_school_grid_and_solar_day(self):
        self.assertTrue(85 <= NX <= 90 and 75 <= NY <= 80)
        rise, setting = solar_minutes(self.now.date())
        self.assertTrue(400 < rise < 480 and 990 < setting < 1060)
        for hour, expected in [(3,'night'),(8,'morning'),(12,'day'),(17,'evening'),(21,'night')]:
            self.assertEqual(phase_for(self.now.replace(hour=hour)), expected)

    def test_rain_assets_and_15_minute_cache(self):
        with patch.object(self.service, '_fetch', return_value=self.snapshot()) as fetch:
            result = self.service.scene(self.now)
            self.service.scene(self.now)
        self.assertEqual(fetch.call_count, 1)
        self.assertEqual(result['background'], '/assets/scenes/winter-day-rain.webp')
        self.assertEqual(result['precipitation'], 'rain')
        self.assertTrue(result['mascots']['jeilkong'].endswith('winter-umbrella.webp'))
        self.assertNotIn('key', str(result).lower())

    def test_failure_keeps_recent_weather_then_expires(self):
        self.service._snapshot = self.snapshot()
        with patch('campus_weather.time.monotonic', return_value=5000):
            self.service._saved_at = 3000
            with patch.object(self.service, '_fetch', side_effect=WeatherUnavailable()):
                result = self.service.scene(self.now)
            self.assertEqual(result['weather_status'], 'cached')
        with patch('campus_weather.time.monotonic', return_value=12000), patch.object(self.service, '_fetch', side_effect=WeatherUnavailable()):
            result = self.service.scene(self.now)
        self.assertEqual(result['condition'], 'unknown')
        self.assertEqual(result['precipitation'], 'none')

    def test_missing_weather_never_blocks_scene(self):
        with patch.object(self.service, '_fetch', side_effect=WeatherUnavailable()) as fetch:
            result = self.service.scene(self.now)
            self.service.scene(self.now)
        self.assertEqual(fetch.call_count, 1)
        self.assertEqual(result['weather_status'], 'unavailable')
        self.assertIsNone(result['temperature'])

    def test_request_release_times_and_decoded_key(self):
        obs = [{'category': k, 'obsrValue': v} for k,v in [('PTY','0'),('T1H','12')]]
        forecast = [{'category':'SKY','fcstValue':'4','fcstDate':'20261208','fcstTime':'1300'}]
        calls = []
        def query(operation, base, key):
            calls.append((operation, base, key))
            return obs if operation=='getUltraSrtNcst' else forecast
        with patch.dict('os.environ', {'KMA_API_KEY':'private%2Bvalue'}), patch.object(self.service, '_query', side_effect=query):
            result = self.service._fetch(self.now.replace(minute=20))
        self.assertEqual(result['condition'], 'cloudy')
        for operation, base, key in calls:
            self.assertEqual(key, 'private+value')
            self.assertEqual(base.hour, 11)
            self.assertEqual(base.minute, 0 if operation=='getUltraSrtNcst' else 30)

    def test_snow_is_never_drawn_as_rain(self):
        with patch.object(self.service, '_fetch', return_value=self.snapshot('snow')):
            result = self.service.scene(self.now)
        self.assertEqual(result['precipitation'], 'snow')
        self.assertIn('-cloudy.webp', result['background'])

    def test_public_endpoint_does_not_accept_user_location(self):
        with patch.object(bot.campus_weather, 'scene', return_value={'school':'마산제일고등학교'}) as scene:
            response = bot.app.test_client().get('/api/campus-scene?lat=1&lon=2')
        scene.assert_called_once_with()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers['Cache-Control'], 'no-store')


if __name__ == '__main__':
    unittest.main()
