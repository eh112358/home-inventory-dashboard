"""Shared cadence / due helpers for chores and pet care routines."""
from datetime import datetime, timedelta, timezone

CADENCES = ('daily', 'weekly', 'as_needed')


def parse_timestamp(value):
    """Parse SQLite CURRENT_TIMESTAMP-style values into naive UTC datetime."""
    if value is None:
        return None
    if isinstance(value, datetime):
        return value
    text = str(value).strip().replace('T', ' ')
    if not text:
        return None
    text = text.split('.')[0]
    for fmt, width in (('%Y-%m-%d %H:%M:%S', 19), ('%Y-%m-%d', 10)):
        try:
            return datetime.strptime(text[:width], fmt)
        except ValueError:
            continue
    return None


def is_due(cadence, last_completed_at, now=None):
    """Return whether a recurring task needs attention.

    - daily: due when never done, or last completion was before today (UTC date)
    - weekly: due when never done, or last completion older than 7 days
    - as_needed: never auto-due (still completable on the board)
    """
    if cadence == 'as_needed':
        return False
    now = now or datetime.now(timezone.utc).replace(tzinfo=None)
    last = parse_timestamp(last_completed_at)
    if last is None:
        return True
    if cadence == 'daily':
        return last.date() < now.date()
    if cadence == 'weekly':
        return last < (now - timedelta(days=7))
    return False


def validate_cadence(value, default='as_needed'):
    if value is None or (isinstance(value, str) and not value.strip()):
        return default, None
    if not isinstance(value, str):
        return None, 'cadence must be a string'
    cadence = value.strip().lower()
    if cadence not in CADENCES:
        return None, f"cadence must be one of: {', '.join(CADENCES)}"
    return cadence, None
