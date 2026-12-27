import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.error import HTTPError

import os
from http_bridge import ContextOS, exchange
import activity
from activity import NVIDIA_DEFAULT_MODEL, NVIDIA_MODEL_URL, NvidiaError, nvidia_scores


key = 'test-key-placeholder'
metrics = [{'kind': 'editor', 'manual': 75, 'seconds': 120, 'visits': 2}]

with patch.dict('os.environ', {'CONTEXTOS_NVIDIA_API_KEY': key}), patch('activity.build_opener') as opener:
    response = {'choices': [{'message': {'content': '```json\n{"scores":[79]}\n```'}}]}
    opener.return_value.open.return_value = io.BytesIO(json.dumps(response).encode())
    assert nvidia_scores(NVIDIA_DEFAULT_MODEL, metrics) == [79]
    req = opener.return_value.open.call_args.args[0]
    assert req.full_url == NVIDIA_MODEL_URL and req.get_header('Authorization') == 'Bearer ' + key
    payload = json.loads(req.data)
    assert payload['model'] == NVIDIA_DEFAULT_MODEL and payload['stream'] is False
    assert key not in str(payload)
    opener.return_value.open.side_effect = HTTPError(NVIDIA_MODEL_URL, 401, 'Unauthorized', None, None)
    try:
        nvidia_scores(NVIDIA_DEFAULT_MODEL, metrics)
    except NvidiaError as error:
        assert 'rejected the API key' in str(error) and key not in str(error)
    else:
        raise AssertionError('Expected the 401 to produce an actionable message')

origin = 'http://127.0.0.1:8765'
with TemporaryDirectory() as directory, patch.dict('os.environ', {'CONTEXTOS_NVIDIA_API_KEY': key}):
    app = ContextOS(Path(directory) / 'workspaces.json', origin)
    workspace = app.projects[0]

    def request(route, data, expected=200):
        body = json.dumps({'workspace': workspace['id'], **data}).encode()
        status, _, raw = exchange(app, 'POST', '/api/' + route, {
            'Host': '127.0.0.1:8765', 'Origin': origin, 'Content-Type': 'application/json', 'Content-Length': len(body),
        }, body)
        assert status == expected, raw
        assert key.encode() not in raw
        return json.loads(raw)

    assert request('provider-status', {})['nvidia_key_available']
    request('settings', {'provider': 'nvidia', 'model': 'nvapi-example', 'minutes': 5}, expected=400)
    state = request('settings', {'provider': 'nvidia', 'model': '', 'minutes': 5})
    assert state['projects'][0]['settings']['model'] == NVIDIA_DEFAULT_MODEL
    with patch('contextos.nvidia_scores', return_value=[79]) as test_scorer:
        assert request('test-nvidia', {})['model'] == NVIDIA_DEFAULT_MODEL
        assert test_scorer.call_args.args[1] == metrics
    with patch('activity.nvidia_scores', side_effect=lambda model, rows: [80] * len(rows)) as scorer:
        request('save', {'name': 'Cloud ranking', 'smart': True})
        app.queue.join()
        assert workspace['snapshots'][-1]['ranking'] == 'NVIDIA API'
        assert {'kind', 'manual', 'seconds', 'visits'} == set(scorer.call_args.args[1][0])
    with patch('activity.nvidia_scores', side_effect=NvidiaError('Test quota failure')):
        request('save', {'name': 'Offline ranking', 'smart': True})
        app.queue.join()
        assert workspace['snapshots'][-1]['ranking'] == 'Activity rules (model unavailable)'
    assert key not in app.data_path.read_text()
    request('settings', {'provider': 'ollama', 'model': 'nvapi-example', 'minutes': 5}, expected=400)
    with patch('contextos.MAC', False):
        app.credentials.key = key
        request('forget-nvidia', {}, expected=400)
        request('forget-nvidia', {'confirm': True})
        assert not app.credentials.key
    with patch.object(activity, '_helper_key', ''), patch.dict(os.environ, NVIDIA_API_KEY=key):
        activity.isolate_provider_key()
        assert activity.nvidia_key() == key
        assert 'CONTEXTOS_NVIDIA_API_KEY' not in os.environ and 'NVIDIA_API_KEY' not in os.environ

print('NVIDIA payload, key handling, connection testing, rejection message, priority scoring, and offline fallback passed.')
