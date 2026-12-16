from flask import Blueprint, jsonify, request, session

from config import Config

auth_bp = Blueprint('auth', __name__)


@auth_bp.route('/api/auth/login', methods=['POST'])
def login():
    data = request.get_json() or {}
    if data.get('password') == Config.APP_PASSWORD:
        session['authenticated'] = True
        return jsonify({'success': True})
    return jsonify({'error': 'Invalid password'}), 401


@auth_bp.route('/api/auth/logout', methods=['POST'])
def logout():
    session.pop('authenticated', None)
    return jsonify({'success': True})


@auth_bp.route('/api/auth/check', methods=['GET'])
def check_auth():
    return jsonify({'authenticated': session.get('authenticated', False)})


@auth_bp.route('/api/environment', methods=['GET'])
def get_environment():
    return jsonify({'environment': Config.APP_ENVIRONMENT})
