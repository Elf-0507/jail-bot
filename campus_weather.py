"""Fixed-school KMA weather; credentials and upstream responses stay on the server."""
import datetime as dt
import math
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import unquote
from zoneinfo import ZoneInfo

import requests

KST = ZoneInfo('Asia/Seoul')
# Masan Jeil High School, 함마대로 2610. Public campus coordinates:
# https://ko.wikipedia.org/wiki/마산제일고등학교
LAT, LON = 35.2615368, 128.5052569
ENDPOINT = 'https://apis.data.go.kr/1360000/VilageFcstInfoService_2.0/'


def school_grid():
    """KMA Lambert conformal conic conversion, 5 km grid."""
    rad = math.pi / 180
    re = 6371.00877 / 5
    sl1, sl2, olon, olat = [v * rad for v in (30, 60, 126, 38)]
    sn = math.log(math.cos(sl1) / math.cos(sl2)) / math.log(
        math.tan(math.pi / 4 + sl2 / 2) / math.tan(math.pi / 4 + sl1 / 2))
    sf = math.tan(math.pi / 4 + sl1 / 2) ** sn * math.cos(sl1) / sn
    ro = re * sf / math.tan(math.pi / 4 + olat / 2) ** sn
    ra = re * sf / math.tan(math.pi / 4 + LAT * rad / 2) ** sn
    theta = (LON * rad - olon) * sn
    return math.floor(ra * math.sin(theta) + 43 + .5), math.floor(ro - ra * math.cos(theta) + 136 + .5)


NX, NY = school_grid()


def solar_minutes(date):
    """Approximate sunrise/sunset at the fixed campus (NOAA solar equations)."""
    gamma = 2 * math.pi / 365 * (date.timetuple().tm_yday - 1)
    eq = 229.18 * (.000075 + .001868 * math.cos(gamma) - .032077 * math.sin(gamma)
                   - .014615 * math.cos(2 * gamma) - .040849 * math.sin(2 * gamma))
    dec = (.006918 - .399912 * math.cos(gamma) + .070257 * math.sin(gamma)
           - .006758 * math.cos(2 * gamma) + .000907 * math.sin(2 * gamma)
           - .002697 * math.cos(3 * gamma) + .00148 * math.sin(3 * gamma))
    lat = math.radians(LAT)
    cos_h = (math.cos(math.radians(90.833)) / (math.cos(lat) * math.cos(dec))
             - math.tan(lat) * math.tan(dec))
    h = math.degrees(math.acos(max(-1, min(1, cos_h))))
    noon = 720 - 4 * LON - eq + 540
    return round(noon - 4 * h), round(noon + 4 * h)


def season_for(month):
    return 'spring' if 3 <= month <= 5 else 'summer' if 6 <= month <= 8 else 'autumn' if 9 <= month <= 11 else 'winter'


def phase_for(now):
    rise, setting = solar_minutes(now.date())
    minutes = now.hour * 60 + now.minute
    if minutes < rise - 40 or minutes >= setting + 45:
        return 'night'
    if minutes < 11 * 60:
        return 'morning'
    if minutes < setting - 60:
        return 'day'
    return 'evening'


class WeatherUnavailable(Exception):
    pass


class CampusWeather:
    def __init__(self):
        self._snapshot = None
        self._saved_at = 0
        self._retry_after = 0
        self._lock = threading.Lock()

    def _query(self, operation, base, key):
        try:
            response = requests.get(ENDPOINT + operation, params={
                'serviceKey': key, 'dataType': 'JSON', 'numOfRows': 1000, 'pageNo': 1,
                'base_date': base.strftime('%Y%m%d'), 'base_time': base.strftime('%H%M'),
                'nx': NX, 'ny': NY,
            }, timeout=(3, 5))
            if response.status_code != 200:
                raise WeatherUnavailable()
            data = response.json()['response']
            if str(data['header']['resultCode']) != '00':
                raise WeatherUnavailable()
            items = data['body']['items']['item']
            if not isinstance(items, list) or not items:
                raise WeatherUnavailable()
            return items
        except (requests.RequestException, KeyError, TypeError, ValueError):
            # Never log request URLs/exceptions: KMA query strings include the key.
            raise WeatherUnavailable() from None

    def _fetch(self, now):
        key = unquote(os.getenv('KMA_API_KEY', '').strip())
        if not key:
            raise WeatherUnavailable()
        obs_base = (now - dt.timedelta(minutes=45)).replace(minute=0, second=0, microsecond=0)
        fc_base = (now - dt.timedelta(minutes=45)).replace(minute=30, second=0, microsecond=0)
        with ThreadPoolExecutor(max_workers=2) as executor:
            obs_call = executor.submit(self._query, 'getUltraSrtNcst', obs_base, key)
            fc_call = executor.submit(self._query, 'getUltraSrtFcst', fc_base, key)
            obs, forecast = obs_call.result(), fc_call.result()
        current = {v['category']: v['obsrValue'] for v in obs}
        forecast_times = sorted({str(v['fcstDate']) + str(v['fcstTime']).zfill(4) for v in forecast})
        selected = next((t for t in forecast_times if t >= now.strftime('%Y%m%d%H00')), forecast_times[-1])
        values = {v['category']: v['fcstValue'] for v in forecast
                  if str(v['fcstDate']) + str(v['fcstTime']).zfill(4) == selected}
        pty, sky = int(current['PTY']), int(values['SKY'])
        temperature = float(current['T1H'])
        if not math.isfinite(temperature) or not -60 <= temperature <= 60 or pty not in range(8) or sky not in (1, 3, 4):
            raise WeatherUnavailable()
        condition = 'snow' if pty in (3, 7) else 'sleet' if pty in (2, 6) else 'rain' if pty in (1, 4, 5) else 'cloudy' if sky >= 3 else 'clear'
        return {'condition': condition, 'temperature': temperature, 'sky': sky,
                'observed_at': obs_base.isoformat(), 'fetched_at': now.isoformat()}

    def scene(self, now=None):
        now = (now or dt.datetime.now(KST)).astimezone(KST)
        tick = time.monotonic()
        if tick - self._saved_at >= 900 and tick >= self._retry_after:
            # Other page loads use the last snapshot instead of queueing behind KMA.
            if self._lock.acquire(blocking=False):
                try:
                    try:
                        self._snapshot = self._fetch(now)
                        self._saved_at = time.monotonic()
                    except (WeatherUnavailable, KeyError, TypeError, ValueError, OverflowError):
                        self._retry_after = time.monotonic() + 60
                finally:
                    self._lock.release()
        age = max(0, time.monotonic() - self._saved_at)
        weather = self._snapshot if self._snapshot and age <= 7200 else None
        season, phase = season_for(now.month), phase_for(now)
        condition = weather['condition'] if weather else 'unknown'
        background_weather = 'rain' if condition in ('rain', 'sleet') else 'cloudy' if condition in ('cloudy', 'snow') else 'clear'
        umbrella = condition in ('rain', 'sleet', 'snow')
        variant = 'umbrella' if umbrella else 'normal'
        rise, setting = solar_minutes(now.date())
        return {
            'school': '마산제일고등학교', 'timezone': 'Asia/Seoul', 'server_time': now.isoformat(),
            'season': season, 'phase': phase, 'condition': condition,
            'temperature': weather['temperature'] if weather else None,
            'weather_status': 'cached' if weather and age > 900 else 'current' if weather else 'unavailable',
            'observed_at': weather['observed_at'] if weather else None,
            'fetched_at': weather['fetched_at'] if weather else None,
            'sunrise': f'{rise // 60:02}:{rise % 60:02}', 'sunset': f'{setting // 60:02}:{setting % 60:02}',
            'background': f'/assets/scenes/{season}-{phase}-{background_weather}.webp',
            'mascots': {name: f'/assets/mascots/{name}-{season}-{variant}.webp' for name in ('jekongi', 'jeilkong')},
            'precipitation': 'snow' if condition == 'snow' else 'rain' if condition in ('rain', 'sleet') else 'none',
            'umbrella': umbrella, 'refresh_after': 300,
            'source': {'name': '기상청', 'url': 'https://www.data.go.kr/data/15084084/openapi.do',
                       'note': '학교 인근 5km 격자 관측·예보 · 출처: 기상청 (공공누리 제1유형)'},
        }
