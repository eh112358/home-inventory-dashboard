"""Home Assistant REST client for the one-way shopping push.

Talks only to Home Assistant (todo entities). Never calls AnyList or any
other shopping-cloud API. Secrets stay in env (HA_URL / HA_TOKEN).
"""
from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from urllib.parse import urlparse

from config import Config

HA_TIMEOUT_SECONDS = 8
TODO_ENTITY_RE = re.compile(r'^todo\.[a-z0-9_]+$')


class HaError(Exception):
    """Home Assistant request failed or returned an unusable response."""

    def __init__(self, message, status=None):
        super().__init__(message)
        self.status = status


def _env_or_config(name):
    live = os.environ.get(name)
    if live is not None:
        return live
    return getattr(Config, name, '') or ''


def ha_settings():
    """Return (url, token, entity) from env, stripped. Values are never logged."""
    url = _env_or_config('HA_URL').strip().rstrip('/')
    token = _env_or_config('HA_TOKEN').strip()
    entity = _env_or_config('HA_TODO_ENTITY').strip()
    return url, token, entity


def validate_ha_url(url):
    if not url:
        return 'HA_URL is empty'
    parsed = urlparse(url)
    if parsed.scheme not in ('http', 'https') or not parsed.netloc:
        return 'HA_URL must be an http or https URL'
    if parsed.username or parsed.password:
        return 'HA_URL must not include credentials'
    return None


def validate_todo_entity(entity):
    if not entity:
        return 'HA_TODO_ENTITY is empty'
    if not TODO_ENTITY_RE.match(entity):
        return 'HA_TODO_ENTITY must look like todo.groceries'
    return None


def ha_config_status():
    """Public HA bridge status. Never includes the token."""
    url, token, entity = ha_settings()
    missing = []
    if not url:
        missing.append('HA_URL')
    if not token:
        missing.append('HA_TOKEN')
    if not entity:
        missing.append('HA_TODO_ENTITY')

    if missing:
        if len(missing) == 3:
            message = (
                'Home Assistant is not configured. Shopping still lists '
                'Need-to-Buy items. Set HA_URL, HA_TOKEN, and HA_TODO_ENTITY '
                'to push them to AnyList through Home Assistant.'
            )
        else:
            message = (
                'Home Assistant is only partly configured. Set '
                + ', '.join(missing)
                + ' so Need-to-Buy can push to AnyList.'
            )
        return {
            'configured': False,
            'todo_entity': entity or None,
            'message': message,
        }

    url_err = validate_ha_url(url)
    entity_err = validate_todo_entity(entity)
    if url_err or entity_err:
        return {
            'configured': False,
            'todo_entity': entity or None,
            'message': url_err or entity_err,
        }

    return {
        'configured': True,
        'todo_entity': entity,
        'message': (
            f'Need-to-Buy will push one-way to Home Assistant entity {entity}. '
            'Home Assistant writes those items to the mapped AnyList shopping list.'
        ),
    }


def _network_allowed():
    """Skip live Home Assistant pings during tests unless a test re-enables them."""
    try:
        from flask import current_app, has_app_context
        if has_app_context() and current_app.config.get('TESTING'):
            return False
    except Exception:
        return True
    return True


def ha_connection_status():
    """Settings-facing HA status. Reports connected vs configured; never the token."""
    status = ha_config_status()
    payload = {
        'configured': bool(status.get('configured')),
        'connected': False,
        'todo_entity': status.get('todo_entity'),
        'message': status.get('message') or 'Home Assistant is not configured.',
    }
    if not payload['configured']:
        return payload

    if not _network_allowed():
        payload['message'] = (
            'Home Assistant is configured. Connection is checked outside tests.'
        )
        return payload

    try:
        _status, body = _request('GET', '/api/')
        reachable = isinstance(body, dict) or body is None
        payload['connected'] = reachable
        if reachable:
            entity = payload['todo_entity']
            payload['message'] = (
                f'Connected to Home Assistant. Need-to-Buy can push to {entity}.'
            )
        else:
            payload['message'] = 'Home Assistant is configured but did not answer the status check.'
    except HaError as exc:
        payload['connected'] = False
        payload['message'] = (
            f'Home Assistant is configured but not reachable. {exc}'
        )
    return payload


def _request(method, path, payload=None, query=''):
    url, token, _entity = ha_settings()
    target = f'{url}{path}{query}'
    data = None if payload is None else json.dumps(payload).encode('utf-8')
    request = urllib.request.Request(
        target,
        data=data,
        method=method,
        headers={
            'Authorization': f'Bearer {token}',
            'Content-Type': 'application/json',
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=HA_TIMEOUT_SECONDS) as response:
            body = response.read()
            parsed = json.loads(body.decode('utf-8')) if body else None
            return response.status, parsed
    except urllib.error.HTTPError as exc:
        detail = ''
        try:
            detail = exc.read().decode('utf-8', errors='replace')[:200]
        except Exception:
            detail = ''
        if exc.code in (401, 403):
            raise HaError('Home Assistant rejected the access token', status=exc.code) from exc
        if exc.code == 404:
            raise HaError(
                'Home Assistant could not find that to-do entity. '
                'Check HA_TODO_ENTITY.',
                status=exc.code,
            ) from exc
        raise HaError(
            f'Home Assistant returned HTTP {exc.code}'
            + (f': {detail}' if detail else ''),
            status=exc.code,
        ) from exc
    except urllib.error.URLError as exc:
        raise HaError('Could not reach Home Assistant') from exc
    except TimeoutError as exc:
        raise HaError('Home Assistant request timed out') from exc
    except json.JSONDecodeError as exc:
        raise HaError('Home Assistant returned a response that was not JSON') from exc


def incomplete_item_names(entity=None):
    """Return lowercase names of incomplete items on the HA todo entity."""
    _url, _token, configured_entity = ha_settings()
    entity_id = entity or configured_entity
    _status, payload = _request(
        'POST',
        '/api/services/todo/get_items',
        payload={'entity_id': entity_id, 'status': 'needs_action'},
        query='?return_response',
    )
    items = []
    if isinstance(payload, dict):
        service_response = payload.get('service_response') or payload
        bucket = None
        if isinstance(service_response, dict):
            bucket = service_response.get(entity_id)
            if bucket is None and len(service_response) == 1:
                bucket = next(iter(service_response.values()))
        if isinstance(bucket, dict):
            items = bucket.get('items') or []
        elif isinstance(bucket, list):
            items = bucket
    names = set()
    for item in items:
        if not isinstance(item, dict):
            continue
        summary = (item.get('summary') or item.get('item') or '').strip()
        status = (item.get('status') or 'needs_action').strip().lower()
        if summary and status != 'completed':
            names.add(summary.lower())
    return names


def add_todo_item(name, entity=None):
    _url, _token, configured_entity = ha_settings()
    entity_id = entity or configured_entity
    _request(
        'POST',
        '/api/services/todo/add_item',
        payload={'entity_id': entity_id, 'item': name},
    )
