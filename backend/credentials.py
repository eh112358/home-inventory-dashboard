"""Household member credential helpers (PIN or password hashes)."""
from werkzeug.security import check_password_hash, generate_password_hash

PIN_MIN = 4
PIN_MAX = 8
PASSWORD_MIN = 8


def classify_credential(value):
    """Return ('pin'|'password', None) or (None, error)."""
    if value is None or not isinstance(value, str) or not value:
        return None, 'PIN or password is required'
    if value.isdigit() and PIN_MIN <= len(value) <= PIN_MAX:
        return 'pin', None
    if len(value) >= PASSWORD_MIN:
        return 'password', None
    return None, (
        f'Use a {PIN_MIN}–{PIN_MAX} digit PIN or a password of at least '
        f'{PASSWORD_MIN} characters'
    )


def hash_credential(value):
    kind, err = classify_credential(value)
    if err:
        return None, None, err
    return kind, generate_password_hash(value), None


def member_has_credential(row):
    if not row:
        return False
    return bool(row['password_hash'] or row['pin_hash'])


def verify_member_credential(row, credential):
    """Return True if credential matches the member's PIN or password hash."""
    if not row or not isinstance(credential, str) or not credential:
        return False
    password_hash = row['password_hash']
    pin_hash = row['pin_hash']
    if password_hash and check_password_hash(password_hash, credential):
        return True
    if pin_hash and check_password_hash(pin_hash, credential):
        return True
    return False


def apply_credential(cursor, member_id, credential):
    """Store a new PIN or password hash. Clears the other credential type."""
    kind, hashed, err = hash_credential(credential)
    if err:
        return err
    if kind == 'pin':
        cursor.execute(
            'UPDATE members SET pin_hash = ?, password_hash = NULL WHERE id = ?',
            (hashed, member_id),
        )
    else:
        cursor.execute(
            'UPDATE members SET password_hash = ?, pin_hash = NULL WHERE id = ?',
            (hashed, member_id),
        )
    return None
