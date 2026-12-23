"""Household weather location settings. Forecast data is ambient on Home."""
from flask import Blueprint, jsonify, request

from common import adult_required, login_required
from weather_client import save_weather_location, weather_glance, weather_location

weather_bp = Blueprint('weather', __name__)


@weather_bp.route('/api/weather', methods=['GET'])
@login_required
def get_weather():
    return jsonify(weather_glance())


@weather_bp.route('/api/settings/weather', methods=['GET'])
@login_required
def get_weather_settings():
    location = weather_location()
    return jsonify({
        'latitude': location['latitude'],
        'longitude': location['longitude'],
        'label': location['label'],
        'timezone': location['timezone'],
    })


@weather_bp.route('/api/settings/weather', methods=['PUT'])
@adult_required
def update_weather_settings():
    data = request.get_json(silent=True) or {}
    cleaned, error = save_weather_location(
        data.get('latitude'),
        data.get('longitude'),
        label=data.get('label'),
        timezone_name=data.get('timezone'),
    )
    if error:
        return jsonify({'error': error}), 400
    return jsonify({
        'latitude': cleaned['latitude'],
        'longitude': cleaned['longitude'],
        'label': cleaned['label'],
        'timezone': cleaned['timezone'],
    })
