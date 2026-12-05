import hashlib
import hmac
import re
from pathlib import Path


class RequireBearerToken:
    def __init__(self, app, token_dir: Path):
        self.app = app
        self.token_dir = token_dir

    def _authorized(self, headers) -> bool:
        values = [value for name, value in headers if name == b'authorization']
        if len(values) != 1:
            return False
        scheme, _, token = values[0].partition(b' ')
        if scheme.lower() != b'bearer' or not re.fullmatch(rb'[a-f0-9]{64}', token):
            return False

        digest = hashlib.sha256(token).hexdigest().encode()
        try:
            for path in self.token_dir.glob('*.sha256'):
                try:
                    with path.open('rb') as source:
                        expected = source.read(66).removesuffix(b'\n')
                except OSError:
                    continue
                if hmac.compare_digest(expected, digest):
                    return True
        except OSError:
            pass
        return False

    async def __call__(self, scope, receive, send):
        if scope['type'] == 'http' and not self._authorized(scope['headers']):
            await send({'type': 'http.response.start', 'status': 401, 'headers': [
                (b'www-authenticate', b'Bearer realm="angel-one-mcp"'),
                (b'cache-control', b'no-store'),
                (b'content-length', b'0'),
            ]})
            await send({'type': 'http.response.body', 'body': b''})
            return
        await self.app(scope, receive, send)
