import json
from http.client import HTTPConnection
from pathlib import Path


class OfficialApiError(RuntimeError):
    pass


class OfficialClient:
    def __init__(self, secret_file='/opt/xysky/data/server/admin_bridge.json', host='127.0.0.1', port=18080):
        self.secret_file = Path(secret_file)
        self.host = host
        self.port = port

    def call(self, action, payload=None, timeout=8):
        try:
            secret = json.loads(self.secret_file.read_text(encoding='utf-8'))['secret']
            body = json.dumps(payload or {}, ensure_ascii=False).encode('utf-8')
            connection = HTTPConnection(self.host, self.port, timeout=timeout)
            connection.request('POST', f'/plugin/admin-bridge/{action}', body=body, headers={
                'Content-Type': 'application/json',
                'Content-Length': str(len(body)),
                'X-Admin-Bridge-Secret': secret,
            })
            response = connection.getresponse()
            result = json.loads(response.read().decode('utf-8'))
            connection.close()
        except (OSError, KeyError, TypeError, ValueError, json.JSONDecodeError) as error:
            raise OfficialApiError(f'官方接口不可用：{error}') from error
        if response.status >= 400 or not result.get('ok'):
            raise OfficialApiError(result.get('error', f'官方接口 HTTP {response.status}'))
        return result.get('data')
