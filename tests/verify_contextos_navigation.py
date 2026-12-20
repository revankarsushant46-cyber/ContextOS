import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from unittest.mock import patch
from urllib.parse import urlencode
from zipfile import ZipFile

from http_bridge import ContextOS, exchange
from activity import NVIDIA_DEFAULT_MODEL, NvidiaError

origin = 'http://127.0.0.1:8765'
with TemporaryDirectory() as folder:
    app = ContextOS(Path(folder) / 'state.json', origin)
    workspace = app.projects[0]

    def call(route, data=None, expected=200, source=origin, key=None):
        payload = b'' if data is None else json.dumps({'workspace': workspace['id'], **data}).encode()
        headers = {'Host': '127.0.0.1:8765', 'Origin': source, 'Content-Type': 'application/json', 'Content-Length': len(payload)}
        if key:
            headers['X-ContextOS-Key'] = key
        status, _, response = exchange(app, 'GET' if data is None else 'POST', '/api/' + route, headers, payload)
        assert status == expected, (route, response)
        return json.loads(response)

    token = call('pairing', {})['key']
    extension = 'chrome-extension://' + 'b' * 32
    call('browser-focus', {'client': 'a' * 32, 'label': 'Browser A', 'tabs': [
        {'target': 'https://example.com/products?token=avoid#avoid', 'group': 2},
        {'target': 'https://example.com/sign-in', 'group': 2},
        {'target': 'https://mail.example.com/', 'group': 3}]}, source=extension, key=token)
    call('browser-focus', {'client': 'b' * 32, 'label': 'Browser B', 'tabs': [
        {'target': 'https://web.whatsapp.com/', 'group': 1},
    ]}, source='moz-extension://' + '1' * 36, key=token)
    imported = call('capture-tabs', {})['groups']
    assert imported[0]['items'] == [{'kind': 'tab', 'target': 'https://example.com/products', 'name': 'example.com/products', 'group': 2}]
    assert imported[1]['items'][0]['target'] == 'https://web.whatsapp.com/'
    call('import-resources', {'resources': [{**imported[1]['items'][0], 'priority': 65}]})
    call('settings', {'provider': 'rules', 'minutes': 5, 'track': True, 'live': True})
    call('browser-focus', {'client': 'b' * 32, 'label': 'Browser B', 'url': 'https://web.whatsapp.com/?private=avoid'}, source=extension, key=token)
    current = call('activity', {})
    assert current['visits'][0]['name'] == 'web.whatsapp.com' and 'private' not in str(current)
    assert any(item['name'] == 'web.whatsapp.com' for item in current['resources'])

    file = Path(folder) / 'research.docx'
    with ZipFile(file, 'w') as document:
        document.writestr('word/document.xml', '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:p><w:r><w:t>Example notes</w:t></w:r></w:p></w:document>')
    viewer = Path(folder) / 'Sample Viewer.exe'
    viewer.touch()
    with patch('contextos.pick_document', return_value=str(file)), patch.object(app.desktop, 'open_windows', return_value=[
        {'path': str(viewer), 'app': 'Sample Viewer', 'title': 'research - Sample Viewer', 'window': 21},
    ]):
        picked = call('pick-document', {})
    assert picked['viewers'][0]['open']
    call('add', {'kind': 'document', 'name': 'Research', 'target': str(file), 'priority': 30, 'viewer': str(viewer), 'prefer_existing': True})
    item = next(item for item in workspace['resources'] if item['kind'] == 'document')
    assert item['prefer_existing']
    word_location = urlencode({'workspace': workspace['id'], 'id': item['id']})
    assert call('word-preview?' + word_location)['text'] == 'Example notes'

    call('editor-focus', {'client': 'c' * 32, 'label': 'Vigilant', 'tabs': [{'target': str(file), 'group': 3}]}, source='', key=token)
    assert call('capture-editor', {})['groups'][0]['items'][0]['group'] == 3

    accepted = 'nvapi-verified-test-key'
    rejected = 'nvapi-rejected-test-key'

    def key_change(value):
        app.credentials.key = value

    with patch('contextos.nvidia_scores', return_value=[80]), patch.object(app.credentials, 'replace', side_effect=key_change):
        result = call('replace-nvidia', {'key': accepted})
        assert result['status']['source'] == 'Windows-protected' and result['status']['state'] == 'connected'
    with patch('contextos.nvidia_scores', side_effect=NvidiaError('Rejected')), patch.object(app.credentials, 'replace') as replace:
        call('replace-nvidia', {'key': rejected}, expected=400)
        replace.assert_not_called()
    assert app.credentials.key == accepted and accepted not in app.data_path.read_text()
    call('settings', {'provider': 'nvidia', 'model': NVIDIA_DEFAULT_MODEL, 'minutes': 5, 'track': True, 'live': True})

    with patch('activity.nvidia_scores', side_effect=lambda model, rows, key: [90] * len(rows)):
        assert call('refresh-priorities', {})['queued']
        end = monotonic() + 3
        while (reply := call('priority-status', {}))['queued'] and monotonic() < end:
            sleep(.03)
        assert reply['priorities']['method'] == 'NVIDIA API' and reply['provider']['state'] == 'connected'
        assert item['priority'] == 30 and reply['priorities']['scores'][item['id']] == 55

    exact = workspace['snapshots'][0]['at']
    with patch('contextos.launch'):
        jump = call('teleport', {'at': exact})
        assert jump['at'] == exact and len(workspace['resources']) == 5
        end = monotonic() + 4
        while app.restores[jump['run']['id']]['status'] == 'Running' and monotonic() < end:
            sleep(.04)
        assert app.restores[jump['run']['id']]['status'] == 'Complete'
        latest = call('teleport', {'at': 'latest'})
        assert latest['at'] == workspace['snapshots'][-1]['at'] and len(workspace['resources']) == 6
        end = monotonic() + 4
        while app.restores[latest['run']['id']]['status'] == 'Running' and monotonic() < end:
            sleep(.04)
        assert app.restores[latest['run']['id']]['status'] == 'Complete'

print('Multi-profile redaction, resource activity, file picker metadata, DOCX preview, VS Code tabs, safe key replacement, live scoring, exact and latest Teleport passed.')
