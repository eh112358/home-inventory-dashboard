"""Weather location and Open-Meteo cache.

Household lat/lon live in app_settings. The default point is south of
Lebanon, Tennessee. Cached forecast JSON keeps Home useful if Open-Meteo
is briefly unreachable.
"""

VERSION = 4
NAME = 'weather_location'

DEFAULTS = {
    'weather_latitude': '36.16',
    'weather_longitude': '-86.29',
    'weather_location_label': 'South of Lebanon, TN',
    'weather_timezone': 'America/Chicago',
}


def upgrade(cursor):
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS weather_cache (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            latitude REAL NOT NULL,
            longitude REAL NOT NULL,
            payload TEXT NOT NULL,
            fetched_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    for key, value in DEFAULTS.items():
        cursor.execute(
            '''
            INSERT OR IGNORE INTO app_settings (key, value, updated_at)
            VALUES (?, ?, CURRENT_TIMESTAMP)
            ''',
            (key, value),
        )
