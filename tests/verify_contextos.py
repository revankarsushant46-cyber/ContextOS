import heapq
import json
from pathlib import Path
import random
from tempfile import TemporaryDirectory
import sys
from contextlib import nullcontext
from unittest.mock import patch

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
from http_bridge import ContextOS, exchange
from contextos import launch, resource
from structures import MaxHeap, SnapshotIndex


def verify_structures():
    numbers = list(range(250))
    rng = random.Random(408)
    rng.shuffle(numbers)
    index = SnapshotIndex()
    for number in numbers:
        index.insert(f'{number:03d}', number)

    def balanced(node):
        if not node:
            return 0
        left, right = balanced(node.left), balanced(node.right)
        assert abs(left - right) <= 1 and node.height == max(left, right) + 1
        return node.height

    balanced(index.root)
    assert list(index.newest_first()) == sorted(numbers, reverse=True)
    for number in numbers:
        path = []
        value, visits = index.find(f'{number:03d}', path)
        assert len(path) == visits and path[-1] == f'{number:03d}'
        assert value == number and visits <= index.root.height
    values = [{'priority': rng.randrange(5), 'id': number} for number in numbers]
    heap = MaxHeap(values)
    for expected in heapq.nsmallest(len(values), values, key=lambda item: -item['priority']):
        visible = heap.visible_positions()
        assert len(visible) == min(7, heap.remaining())
        assert values[visible[0]] == expected == heap.pop()
    print('AVL balance, timestamp lookup, max-heap ordering, and stable ties passed.')


def verify_api(directory):
    def request(route, data=None, *, origin=None, expected=200):
        payload = b'' if data is None else json.dumps(data).encode()
        headers = {'Host': '127.0.0.1:8765', 'Origin': origin or base,
                   'Content-Type': 'application/json', 'Content-Length': len(payload)}
        status, _, result = exchange(app, 'GET' if data is None else 'POST', route, headers, payload)
        assert status == expected, result
        return json.loads(result)

    path = Path(directory) / 'api-state.json'
    base = 'http://127.0.0.1:8765'
    app = ContextOS(path, base)
    with nullcontext():
        with nullcontext():
            state = request('/api/state')
            vigilant, lab = state['projects']
            workspace = vigilant['id']
            newer, older = vigilant['snapshots']
            trace = request('/api/restore-trace', {'workspace': workspace, 'at': newer['at']})
            assert trace['path'][-1] == newer['at']
            assert [trace['resources'][frame[0]]['priority'] for frame in trace['frames']] == [100, 90, 65, 55, 45, 30]
            assert not app.restores
            request('/api/restore-trace', {'workspace': lab['id'], 'at': newer['at']}, expected=400)
            comparison = request('/api/compare', {'workspace': workspace, 'before': older['at'], 'after': newer['at']})
            assert [item['name'] for item in comparison['added']] == ['Release notes']
            assert comparison['unchanged'] == 5 and not comparison['removed'] and not comparison['changed']
            assert Path(comparison['before']['resources'][-1]['target']).read_bytes().startswith(b'%PDF-1.4')
            request('/api/load', {'workspace': workspace, 'at': older['at']})
            first = request('/api/save', {'workspace': workspace, 'name': 'Test baseline'})
            resource = {'workspace': workspace, 'kind': 'tab', 'name': 'Release notes',
                        'target': f'{base}/demo/releases', 'priority': 55}
            request('/api/add', resource)
            request('/api/add', resource, expected=400)
            request('/api/add', resource, origin='https://example.com', expected=403)
            request('/api/undo', {'workspace': workspace})
            request('/api/redo', {'workspace': workspace})
            second = request('/api/save', {'workspace': workspace, 'name': 'Test updated'})
            app.queue.join()
            left = request(f'/api/jobs/{first["id"]}')
            right = request(f'/api/jobs/{second["id"]}')
            assert left['at'] < right['at'] and left['status'] == right['status'] == 'Saved'
            changes = request('/api/compare', {'workspace': workspace, 'before': left['at'], 'after': right['at']})
            assert [item['name'] for item in changes['added']] == ['Release notes']
            queued = {'workspace': workspace, 'tabs': [{'url': 'https://EXAMPLE.com:443'}, {'url': 'https://example.com/'}]}
            imported = request('/api/import-tabs', queued)['projects'][0]
            tabs = imported['tree']['children'][1]['children']
            assert [tab['name'] for tab in tabs].count('example.com') == 1
            request('/api/undo', {'workspace': workspace})
            request('/api/redo', {'workspace': workspace})
            with patch('contextos.launch') as native_launch:
                native_launch.side_effect = [None, OSError('Test launch failure'), None, None, None]
                run = request('/api/restore', {'workspace': workspace, 'at': left['at'], 'preview': False})
                import time
                for _ in range(80):
                    run = request(f'/api/restores/{run["id"]}')
                    if run['status'] == 'Complete':
                        break
                    time.sleep(0.05)
                assert run['status'] == 'Complete'
                assert [step['resource']['priority'] for step in run['steps']] == [100, 90, 65, 45, 30]
                assert run['steps'][1]['outcome'] == 'Failed' and run['steps'][-1]['outcome'] == 'Launch requested'
                assert native_launch.call_count == 5
            assert request('/api/state')['projects'][1] == lab
    restarted = ContextOS(path, base).view()['projects'][0]
    assert restarted['snapshots'][0]['name'] == 'Test updated'
    assert any(item['name'] == 'example.com' for item in restarted['tree']['children'][1]['children'])
    print('HTTP save, FIFO timestamps, restart, import, duplicates, undo/redo, comparison, restore ordering, launch failure, and workspace isolation passed.')


def verify_native_dispatch():
    demo = root / 'demo'
    repo = demo / 'vigilant'
    backend = repo / 'backend'
    pdf = demo / 'vigilant-brief.pdf'
    with patch('contextos.shutil.which', side_effect=lambda name: name), \
            patch('contextos.subprocess.Popen') as popen, patch('contextos.os.startfile') as startfile, \
            patch('contextos.webbrowser.open', return_value=True) as browser:
        launch(resource('editor', 'VS Code', str(repo), 100))
        args, options = popen.call_args
        assert Path(args[0][0]).name == 'Code.exe' and args[0][1:] == ['--new-window', str(repo)]
        assert options['cwd'] == repo
        launch(resource('terminal', 'Backend terminal', str(backend), 80))
        args, options = popen.call_args
        assert Path(args[0][0]).name.lower() == 'wt.exe' and args[0][1:] == ['-d', str(backend)]
        assert options['cwd'] == backend
        launch(resource('pdf', 'Notes', str(pdf), 30))
        startfile.assert_called_once_with(pdf)
        launch(resource('tab', 'Dashboard', 'http://127.0.0.1:8765/demo/dashboard', 55))
        browser.assert_called_once_with('http://127.0.0.1:8765/demo/dashboard', new=2)
    print('Native dispatch validated VS Code, Windows Terminal working directory, default PDF app, and browser arguments.')


with TemporaryDirectory() as directory:
    verify_structures()
    verify_api(directory)
    verify_native_dispatch()
