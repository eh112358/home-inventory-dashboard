"""Open-Meteo forecast client for ambient home weather.

No API key. Latitude and longitude come from household settings.
Failures never raise into the home composition path.
"""
from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

from database import get_db

OPEN_METEO_URL = 'https://api.open-meteo.com/v1/forecast'
WEATHER_TIMEOUT_SECONDS = 5
CACHE_TTL = timedelta(minutes=30)
STALE_TTL = timedelta(hours=12)

DEFAULT_LATITUDE = 36.16
DEFAULT_LONGITUDE = -86.29
DEFAULT_LABEL = 'South of Lebanon, TN'
DEFAULT_TIMEZONE = 'America/Chicago'

SETTING_LATITUDE = 'weather_latitude'
SETTING_LONGITUDE = 'weather_longitude'
SETTING_LABEL = 'weather_location_label'
SETTING_TIMEZONE = 'weather_timezone'

# WMO weather interpretation codes used by Open-Meteo.
CONDITION_BY_CODE = {
    0: 'Clear',
    1: 'Mostly clear',
    2: 'Partly cloudy',
    3: 'Overcast',
    45: 'Fog',
    48: 'Fog',
    51: 'Light drizzle',
    53: 'Drizzle',
    55: 'Heavy drizzle',
    56: 'Freezing drizzle',
    57: 'Freezing drizzle',
    61: 'Light rain',
    63: 'Rain',
    65: 'Heavy rain',
    66: 'Freezing rain',
    67: 'Freezing rain',
    71: 'Light snow',
    73: 'Snow',
    75: 'Heavy snow',
    77: 'Snow grains',
    80: 'Light showers',
    81: 'Showers',
    82: 'Heavy showers',
    85: 'Snow showers',
    86: 'Snow showers',
    95: 'Thunderstorm',
    96: 'Thunderstorm',
    99: 'Thunderstorm',
}


class WeatherError(Exception):
    """Open-Meteo request failed or returned an unusable response."""


def condition_label(code):
    try:
        numeric = int(code)
    except (TypeError, ValueError):
        return 'Unknown'
    return CONDITION_BY_CODE.get(numeric, 'Unknown')


def _round_temp(value):
    if value is None:
        return None
    try:
        return int(round(float(value)))
    except (TypeError, ValueError):
        return None


def _setting(cursor, key, default=''):
    cursor.execute('SELECT value FROM app_settings WHERE key = ?', (key,))
    row = cursor.fetchone()
    if not row or row['value'] is None:
        return default
    return str(row['value'])


def _set_setting(cursor, key, value):
    cursor.execute(
        '''
        INSERT INTO app_settings (key, value, updated_at)
        VALUES (?, ?, CURRENT_TIMESTAMP)
        ON CONFLICT(key) DO UPDATE SET
            value = excluded.value,
            updated_at = CURRENT_TIMESTAMP
        ''',
        (key, str(value)),
    )


def weather_location(cursor=None):
    """Return household weather location from settings, with Lebanon defaults."""
    own_conn = cursor is None
    conn = None
    if own_conn:
        conn = get_db()
        cursor = conn.cursor()
    try:
        raw_lat = _setting(cursor, SETTING_LATITUDE, str(DEFAULT_LATITUDE))
        raw_lon = _setting(cursor, SETTING_LONGITUDE, str(DEFAULT_LONGITUDE))
        label = _setting(cursor, SETTING_LABEL, DEFAULT_LABEL).strip() or DEFAULT_LABEL
        tz_name = _setting(cursor, SETTING_TIMEZONE, DEFAULT_TIMEZONE).strip() or DEFAULT_TIMEZONE
        try:
            latitude = float(raw_lat)
            longitude = float(raw_lon)
        except (TypeError, ValueError):
            latitude = DEFAULT_LATITUDE
            longitude = DEFAULT_LONGITUDE
        return {
            'latitude': latitude,
            'longitude': longitude,
            'label': label,
            'timezone': tz_name,
        }
    finally:
        if own_conn and conn is not None:
            conn.close()


def validate_location(latitude, longitude, label=None, timezone_name=None):
    """Return (cleaned dict, error message)."""
    try:
        lat = float(latitude)
        lon = float(longitude)
    except (TypeError, ValueError):
        return None, 'Latitude and longitude must be numbers'
    if lat < -90 or lat > 90:
        return None, 'Latitude must be between -90 and 90'
    if lon < -180 or lon > 180:
        return None, 'Longitude must be between -180 and 180'

    cleaned_label = DEFAULT_LABEL
    if label is not None:
        if not isinstance(label, str):
            return None, 'Location label must be text'
        cleaned_label = label.strip() or DEFAULT_LABEL
        if len(cleaned_label) > 80:
            return None, 'Location label must be at most 80 characters'

    cleaned_tz = DEFAULT_TIMEZONE
    if timezone_name is not None:
        if not isinstance(timezone_name, str):
            return None, 'Timezone must be text'
        cleaned_tz = timezone_name.strip() or DEFAULT_TIMEZONE
        if len(cleaned_tz) > 64:
            return None, 'Timezone must be at most 64 characters'

    return {
        'latitude': lat,
        'longitude': lon,
        'label': cleaned_label,
        'timezone': cleaned_tz,
    }, None


def save_weather_location(latitude, longitude, label=None, timezone_name=None):
    current = weather_location()
    if label is None:
        label = current['label']
    if timezone_name is None:
        timezone_name = current['timezone']
    cleaned, error = validate_location(latitude, longitude, label, timezone_name)
    if error:
        return None, error
    conn = get_db()
    try:
        cursor = conn.cursor()
        _set_setting(cursor, SETTING_LATITUDE, f"{cleaned['latitude']:.5f}")
        _set_setting(cursor, SETTING_LONGITUDE, f"{cleaned['longitude']:.5f}")
        _set_setting(cursor, SETTING_LABEL, cleaned['label'])
        _set_setting(cursor, SETTING_TIMEZONE, cleaned['timezone'])
        cursor.execute('DELETE FROM weather_cache')
        conn.commit()
    finally:
        conn.close()
    return cleaned, None


def unavailable_weather(location=None, message='Weather unavailable'):
    location = location or {
        'label': DEFAULT_LABEL,
        'latitude': DEFAULT_LATITUDE,
        'longitude': DEFAULT_LONGITUDE,
        'timezone': DEFAULT_TIMEZONE,
    }
    return {
        'available': False,
        'stale': False,
        'location': location.get('label') or DEFAULT_LABEL,
        'temperature_f': None,
        'high_f': None,
        'low_f': None,
        'condition': None,
        'line': message,
        'message': message,
    }


def _parse_fetched_at(value):
    if not value:
        return None
    text = str(value).replace('T', ' ').split('.')[0]
    for fmt in ('%Y-%m-%d %H:%M:%S', '%Y-%m-%d %H:%M'):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    return None


def _read_cache(cursor, location):
    cursor.execute(
        '''
        SELECT latitude, longitude, payload, fetched_at
        FROM weather_cache WHERE id = 1
        '''
    )
    row = cursor.fetchone()
    if not row:
        return None
    if abs(float(row['latitude']) - location['latitude']) > 0.0001:
        return None
    if abs(float(row['longitude']) - location['longitude']) > 0.0001:
        return None
    try:
        payload = json.loads(row['payload'])
    except (TypeError, json.JSONDecodeError):
        return None
    fetched_at = _parse_fetched_at(row['fetched_at'])
    return payload, fetched_at


def _write_cache(cursor, location, payload):
    cursor.execute(
        '''
        INSERT INTO weather_cache (id, latitude, longitude, payload, fetched_at)
        VALUES (1, ?, ?, ?, CURRENT_TIMESTAMP)
        ON CONFLICT(id) DO UPDATE SET
            latitude = excluded.latitude,
            longitude = excluded.longitude,
            payload = excluded.payload,
            fetched_at = CURRENT_TIMESTAMP
        ''',
        (location['latitude'], location['longitude'], json.dumps(payload)),
    )


def _network_allowed():
    """Skip live Open-Meteo calls during tests unless a test re-enables them."""
    try:
        from flask import current_app, has_app_context
        if has_app_context() and current_app.config.get('TESTING'):
            return False
    except Exception:
        return True
    return True


def fetch_forecast(location):
    query = urllib.parse.urlencode({
        'latitude': f"{location['latitude']:.4f}",
        'longitude': f"{location['longitude']:.4f}",
        'current': 'temperature_2m,weather_code',
        'daily': 'weather_code,temperature_2m_max,temperature_2m_min',
        'temperature_unit': 'fahrenheit',
        'timezone': location.get('timezone') or DEFAULT_TIMEZONE,
        'forecast_days': 1,
    })
    request = urllib.request.Request(
        f'{OPEN_METEO_URL}?{query}',
        method='GET',
        headers={'Accept': 'application/json'},
    )
    try:
        with urllib.request.urlopen(request, timeout=WEATHER_TIMEOUT_SECONDS) as response:
            body = response.read()
            parsed = json.loads(body.decode('utf-8')) if body else None
    except urllib.error.HTTPError as exc:
        raise WeatherError(f'Open-Meteo returned HTTP {exc.code}') from exc
    except urllib.error.URLError as exc:
        raise WeatherError('Could not reach Open-Meteo') from exc
    except TimeoutError as exc:
        raise WeatherError('Open-Meteo request timed out') from exc
    except json.JSONDecodeError as exc:
        raise WeatherError('Open-Meteo returned a response that was not JSON') from exc

    if not isinstance(parsed, dict):
        raise WeatherError('Open-Meteo returned an unusable response')
    return summarize_forecast(parsed, location)


def summarize_forecast(parsed, location):
    current = parsed.get('current') if isinstance(parsed.get('current'), dict) else {}
    daily = parsed.get('daily') if isinstance(parsed.get('daily'), dict) else {}
    temperature = _round_temp(current.get('temperature_2m'))
    condition = condition_label(current.get('weather_code'))
    highs = daily.get('temperature_2m_max') if isinstance(daily.get('temperature_2m_max'), list) else []
    lows = daily.get('temperature_2m_min') if isinstance(daily.get('temperature_2m_min'), list) else []
    high = _round_temp(highs[0] if highs else None)
    low = _round_temp(lows[0] if lows else None)
    if temperature is None and high is None and low is None:
        raise WeatherError('Open-Meteo response had no temperatures')

    bits = []
    if temperature is not None:
        bits.append(f'{temperature}°')
    if condition and condition != 'Unknown':
        bits.append(condition)
    if high is not None and low is not None:
        bits.append(f'High {high}° / Low {low}°')
    elif high is not None:
        bits.append(f'High {high}°')
    elif low is not None:
        bits.append(f'Low {low}°')
    line = ' · '.join(bits) if bits else 'Weather unavailable'

    return {
        'available': True,
        'stale': False,
        'location': location.get('label') or DEFAULT_LABEL,
        'temperature_f': temperature,
        'high_f': high,
        'low_f': low,
        'condition': None if condition == 'Unknown' else condition,
        'line': line,
        'message': None,
    }


def weather_glance():
    """Ambient weather for Home. Always returns a dict; never raises."""
    try:
        location = weather_location()
    except Exception:
        return unavailable_weather()

    now = datetime.now(timezone.utc).replace(tzinfo=None)
    cached = None
    try:
        conn = get_db()
        try:
            cursor = conn.cursor()
            cached = _read_cache(cursor, location)
            if cached:
                payload, fetched_at = cached
                if fetched_at and now - fetched_at <= CACHE_TTL and payload.get('available'):
                    fresh = dict(payload)
                    fresh['stale'] = False
                    fresh['location'] = location['label']
                    return fresh
        finally:
            conn.close()
    except Exception:
        cached = None

    if not _network_allowed():
        if cached and cached[0].get('available'):
            stale = dict(cached[0])
            stale['stale'] = True
            stale['location'] = location['label']
            return stale
        return unavailable_weather(location)

    try:
        summary = fetch_forecast(location)
    except Exception:
        if cached:
            payload, fetched_at = cached
            if (
                payload.get('available')
                and fetched_at
                and now - fetched_at <= STALE_TTL
            ):
                stale = dict(payload)
                stale['stale'] = True
                stale['location'] = location['label']
                stale['line'] = f"{payload.get('line') or 'Weather'} · last known"
                return stale
        return unavailable_weather(location)

    try:
        conn = get_db()
        try:
            cursor = conn.cursor()
            _write_cache(cursor, location, summary)
            conn.commit()
        finally:
            conn.close()
    except Exception:
        pass
    return summary
