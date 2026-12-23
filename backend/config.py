import os

class Config:
    SECRET_KEY = os.environ.get('SECRET_KEY')
    # Optional bootstrap: hashed onto the Admin adult if they have no credential yet.
    # Sign-in itself is per named household member, not this shared value.
    APP_PASSWORD = os.environ.get('APP_PASSWORD')

    # Use platform-appropriate default path
    # In Docker: /app/data/inventory.db (set via DATABASE_PATH env var)
    # Elsewhere: ../data/inventory.db (relative to backend folder)
    _default_db = os.path.join(os.path.dirname(__file__), '..', 'data', 'inventory.db')

    DATABASE_PATH = os.environ.get('DATABASE_PATH', _default_db)
    APP_ENVIRONMENT = os.environ.get('APP_ENVIRONMENT', 'production')
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = 'Lax'

    # Optional Home Assistant bridge for Need-to-Buy → AnyList.
    # Token stays in env; never store it in SQLite or return it to the UI.
    HA_URL = os.environ.get('HA_URL', '')
    HA_TOKEN = os.environ.get('HA_TOKEN', '')
    HA_TODO_ENTITY = os.environ.get('HA_TODO_ENTITY', '')

    @classmethod
    def validate(cls):
        """Validate required configuration. Raises ValueError if invalid."""
        errors = []
        if not cls.SECRET_KEY:
            errors.append("SECRET_KEY environment variable is required")
        if cls.APP_PASSWORD and len(cls.APP_PASSWORD) < 8:
            errors.append("APP_PASSWORD must be at least 8 characters")

        if errors:
            raise ValueError("Configuration error(s): " + "; ".join(errors))
