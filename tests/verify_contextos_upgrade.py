from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.parse import urlencode

from http_bridge import ContextOS, exchange
from contextos import timestamp, launch, UserError
from activity import suggested_application, native_match
from desktop_capture import APP_PREFIX

BASE = 'http://127.0.0.1:8765'
EXT = 'chrome-extension://' + 'a' * 32


with TemporaryDirectory() as directory:
    with patch.dict('os.environ', {'ProgramFiles': directory, 'ProgramFiles(x86)': directory, 'LOCALAPPDATA': directory}):
        caption = 'Private page - Google Chrome'
        assert suggested_application(caption) is None
        executable = Path(directory) / 'Google/Chrome/Application/chrome.exe'
        executable.parent.mkdir(parents=True)
        executable.touch()
        assert suggested_application(caption) == {'app': 'Google Chrome', 'path': str(executable), 'suggested': True, 'count': 1}
        assert suggested_application('Google Chrome - another app') is None
        assert suggested_application(str(executable)) is None
        edge = Path(directory) / 'Microsoft/Edge/Application/msedge.exe'
        edge.parent.mkdir(parents=True)
        edge.touch()
        assert suggested_application('Page - Microsoft\u200b Edge')['path'] == str(edge)
    path = Path(directory) / 'workspaces.json'
    app = ContextOS(path, BASE)

    def request(route, data=None, status=200, origin=BASE, headers=None):
        payload = b'' if data is None else json.dumps(data).encode()
        actual_status, response_headers, result = exchange(app, 'GET' if data is None else 'POST', route, {
            'Host': '127.0.0.1:8765', 'Origin': origin, 'Content-Type': 'application/json',
            'Content-Length': len(payload), **(headers or {}),
        }, payload)
        assert actual_status == status, (route, result)
        return response_headers, result

    def post(route, data, **kwargs):
        return json.loads(request(f'/api/{route}', {'workspace': workspace['id'], **data}, **kwargs)[1])

    workspace = app.projects[0]
    other = app.projects[1]
    tab = workspace['resources'][1]
    pdf = next(item for item in workspace['resources'] if item['kind'] == 'pdf')
    before = workspace['snapshots'][0]['at']
    saved = post('snapshot', {'at': before})
    assert saved['snapshot']['resources'][-1]['id'] == pdf['id'] and saved['visits'] > 0
    args = urlencode({'workspace': workspace['id'], 'at': before, 'id': pdf['id']})
    headers, content = request('/api/pdf-preview?' + args)
    assert headers['Content-Type'] == 'application/pdf' and content.startswith(b'%PDF')
    assert "frame-ancestors 'self'" in headers['Content-Security-Policy']
    html = request('/demo/dashboard?theme=dark')[1]
    assert b'data-theme="dark"' in html and b'Service health' in html
    assert b'{{' not in html

    post('settings', {'minutes': 1, 'track': True, 'auto': True, 'model': 'local-test:1'})
    key = post('pairing', {})['key']
    request('/api/browser-focus', {'url': tab['target']}, headers={'X-ContextOS-Key': 'wrong'}, origin=EXT, status=403)
    request('/api/browser-focus', {'url': tab['target']}, headers={'X-ContextOS-Key': key}, origin='https://elsewhere.example', status=403)
    with patch('contextos.time.monotonic', return_value=1000):
        reply = request('/api/browser-focus', {'url': tab['target']}, headers={'X-ContextOS-Key': key}, origin=EXT)
        assert reply[0]['Access-Control-Allow-Origin'] == EXT
    with patch('contextos.time.monotonic', return_value=1032):
        request('/api/browser-focus', {'url': 'https://example.com/unsaved'}, headers={'X-ContextOS-Key': key}, origin=EXT)
    summary = post('activity', {})
    assert [(item['id'], item['seconds']) for item in summary['totals']] == [(tab['id'], 32)]
    assert not other.get('activity') and 'unsaved' not in str(summary)

    with patch.object(app.desktop, 'open_windows', return_value=[{'app': 'Notepad', 'title': 'Research', 'path': r'C:\Windows\notepad.exe'}]):
        assert post('windows', {})['windows'][0]['app'] == 'Notepad'
    packages = {'Test.WhatsApp_123456789abcd!App': 'WhatsApp', 'Test.Beta_123456789abcd!App': 'WhatsApp Beta',
                'OpenAI.Codex_123456789abcd!App': 'ChatGPT'}
    with patch('desktop_capture.installed_apps', return_value=packages), patch('contextos.os.startfile') as start:
        beta = suggested_application('(4) WhatsApp Beta', packages)
        codex = suggested_application('Private title - ChatGPT', packages)
        assert beta['path'] == APP_PREFIX + 'Test.Beta_123456789abcd!App'
        assert codex['app'] == 'ChatGPT (Codex)' and 'Private' not in str(codex)
        assert suggested_application('WhatsApp - Browser', packages) is None
        assert suggested_application('ChatGPT', {**packages, 'Another': 'ChatGPT'}) is None
        rows = [{'kind': 'application', 'priority': 60, 'name': hit['app'], 'target': hit['path']}
                for hit in (beta, codex)]
        post('import-resources', {'resources': rows + rows})
        assert len([r for r in workspace['resources'] if r['target'].startswith(APP_PREFIX)]) == 2
        for row, match in zip(rows, (beta, codex)):
            assert native_match(workspace['resources'], match)['target'] == row['target']
            launch(row)
            start.assert_called_with(row['target'])
        for invalid in (APP_PREFIX + 'Missing_123456789abcd!App', beta['path'] + ' /extra', APP_PREFIX + '../bad.exe'):
            bad = dict(rows[0], target=invalid)
            post('add', bad, status=400)
            try:
                launch(bad)
            except UserError:
                pass
            else:
                raise AssertionError('Unexpected app activation')
        assert start.call_count == 2
        post('undo', {})
    post('add', {'name': 'Research', 'kind': 'application', 'priority': 62, 'target': r'C:\Windows\notepad.exe'})
    workspace['dirty_since'] = timestamp(datetime.now(timezone.utc) - timedelta(minutes=2))
    with patch('activity.ollama_scores', side_effect=lambda _, rows: [80] * len(rows)) as model, \
            patch.object(app.desktop, 'foreground', return_value=None):
        app.background_tick()
        app.queue.join()
        assert model.call_count == 1
        metrics = model.call_args.args[1]
        assert set(metrics[0]) == {'kind', 'manual', 'seconds', 'visits'}
    auto = workspace['snapshots'][-1]
    assert auto['source'] == 'Automatic' and auto['ranking'] == 'Local LLM' and not workspace.get('dirty_since')
    assert any(item['base_priority'] != item['priority'] for item in auto['resources'])
    original = len(workspace['snapshots'])
    app.background_tick()
    app.queue.join()
    assert len(workspace['snapshots']) == original

    with patch('activity.ollama_scores', side_effect=ConnectionError):
        job = post('save', {'name': 'Fallback rank', 'smart': True})
        app.queue.join()
        assert app.jobs[job['id']]['status'] == 'Saved'
    assert workspace['snapshots'][-1]['ranking'] == 'Activity rules (model unavailable)'
    checkpoint = datetime.fromisoformat(workspace['snapshots'][-1]['at'])
    workspace['activity'].append({'resource': tab['id'], 'name': tab['name'], 'kind': 'tab', 'source': 'Browser',
                                  'start': timestamp(checkpoint), 'last': timestamp(checkpoint + timedelta(seconds=65)), 'seconds': 65})
    earlier = app.auto_attempts[workspace['id']]
    with patch('activity.ollama_scores', side_effect=ConnectionError):
        app.check_automatic_save(workspace, workspace['settings'], checkpoint + timedelta(seconds=65), earlier + 65)
        app.queue.join()
    assert workspace['snapshots'][-1]['source'] == 'Automatic'
    reloaded = ContextOS(path, BASE)
    assert reloaded.projects[0]['activity'][0]['seconds'] == 32
    assert reloaded.pairing_key() == key
    print('Saved-resource preview, live demo HTML, browser pairing and scope, open-window import, automatic queue, validated local-model scoring, fallback, and persistence passed.')
