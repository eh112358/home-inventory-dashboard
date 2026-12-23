"""Family Home Dashboard — Flask application shell.

Registers modular blueprints (auth, inventory, home, modules, chores, pets,
shopping, weather) and serves the SPA. Inventory / purchase / usage APIs stay under
/api/* unchanged.
"""
import os

from flask import Flask, abort, send_from_directory
from flask_cors import CORS

from blueprints.auth import auth_bp
from blueprints.chores import chores_bp
from blueprints.home import home_bp
from blueprints.inventory import inventory_bp
from blueprints.modules import modules_bp
from blueprints.pets import pets_bp
from blueprints.shopping import shopping_bp
from blueprints.weather import weather_bp
from config import Config
from database import init_db

FRONTEND_DIR = os.path.abspath(
    os.path.join(os.path.dirname(__file__), '..', 'frontend')
)

# SPA module paths — deep links serve index.html so the frontend can route
SPA_MODULE_PATHS = {
    'home',
    'inventory',
    'shopping',
    'chores',
    'pets',
}


def create_app():
    # static_folder=None so Flask does not register a catch-all static route
    # that would 404 module deep links like /inventory before our SPA handler.
    application = Flask(__name__, static_folder=None)
    application.config.from_object(Config)
    CORS(application, supports_credentials=True)

    Config.validate()
    init_db()

    application.register_blueprint(auth_bp)
    application.register_blueprint(inventory_bp)
    application.register_blueprint(home_bp)
    application.register_blueprint(modules_bp)
    application.register_blueprint(chores_bp)
    application.register_blueprint(pets_bp)
    application.register_blueprint(shopping_bp)
    application.register_blueprint(weather_bp)

    @application.route('/')
    def serve_root():
        return send_from_directory(FRONTEND_DIR, 'index.html')

    @application.route('/<path:path>')
    def serve_static_or_spa(path):
        # Prefer real frontend files (css/, js/, etc.)
        candidate = os.path.normpath(os.path.join(FRONTEND_DIR, path))
        if not candidate.startswith(FRONTEND_DIR + os.sep) and candidate != FRONTEND_DIR:
            abort(404)
        if os.path.isfile(candidate):
            return send_from_directory(FRONTEND_DIR, path)

        # Module deep links → SPA shell
        first = path.split('/', 1)[0]
        if first in SPA_MODULE_PATHS:
            return send_from_directory(FRONTEND_DIR, 'index.html')

        abort(404)

    return application


app = create_app()


if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000, debug=True)
