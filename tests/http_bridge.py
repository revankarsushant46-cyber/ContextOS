from io import BytesIO
from pathlib import Path
import sys
from types import SimpleNamespace


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from contextos import ContextOS, Handler


class InMemorySocket:
    def __init__(self, request):
        self.request = request
        self.response = BytesIO()

    def makefile(self, *_):
        return BytesIO(self.request)

    def sendall(self, data):
        self.response.write(data)


def exchange(app, method, route, headers, payload=b''):
    rendered = '\r\n'.join(f'{key}: {value}' for key, value in headers.items())
    request = f'{method} {route} HTTP/1.0\r\n{rendered}\r\n\r\n'.encode() + payload
    connection = InMemorySocket(request)
    Handler(connection, ('127.0.0.1', 1), SimpleNamespace(app=app))
    preamble, body = connection.response.getvalue().split(b'\r\n\r\n', 1)
    status, *result_headers = preamble.decode('latin-1').split('\r\n')
    return int(status.split(' ')[1]), dict(line.split(': ', 1) for line in result_headers), body
