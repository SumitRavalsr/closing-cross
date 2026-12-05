import hashlib
from ipaddress import IPv4Address

import httpx
from starlette.testclient import TestClient

from angel_one_mcp.http_transport import RequireBearerToken
from angel_one_mcp.server import create_server


def test_remote_mcp_requires_token_and_exposes_only_broker_reads(tmp_path):
    token = 'a' * 64
    digest_file = tmp_path / 'desktop.sha256'
    digest_file.write_bytes(hashlib.sha256(token.encode()).hexdigest().encode() + b'\n')
    ip = IPv4Address('192.0.2.10')
    auth = {'Authorization': f'Bearer {token}'}
    initialize = {
        'jsonrpc': '2.0', 'id': 1, 'method': 'initialize',
        'params': {'protocolVersion': '2025-11-25', 'capabilities': {},
                   'clientInfo': {'name': 'test', 'version': '1'}},
    }
    headers = {'Accept': 'application/json, text/event-stream'}

    def deny_broker_request(request):
        raise AssertionError(f'Unexpected broker request to {request.url.path}')

    with httpx.Client(transport=httpx.MockTransport(deny_broker_request)) as broker_http:
        server = create_server(broker_http, public_ip=ip)
        app = RequireBearerToken(server.streamable_http_app(), tmp_path)
        with TestClient(app, base_url=f'https://{ip}', headers=headers) as client:
            missing = client.post('/mcp', json=initialize)
            assert missing.status_code == 401
            assert missing.headers['www-authenticate'].startswith('Bearer')
            wrong = client.post('/mcp', json=initialize, headers={'Authorization': 'Bearer ' + 'b' * 64})
            assert wrong.status_code == 401
            duplicate = client.post('/mcp', json=initialize, headers=[
                ('Authorization', auth['Authorization']), ('Authorization', auth['Authorization']),
            ])
            assert duplicate.status_code == 401
            assert client.get('/mcp').status_code == 401
            assert client.delete('/mcp').status_code == 401

            response = client.post('/mcp', json=initialize, headers=auth)
            assert response.status_code == 200
            assert response.json()['result']['serverInfo']['name'] == 'Angel One Private'
            assert 'mcp-session-id' not in response.headers
            assert client.post('/mcp', json=initialize, headers={**auth, 'Origin': 'https://other.example'}).status_code == 403
            assert client.post('/mcp', json=initialize, headers={**auth, 'Host': 'other.example'}).status_code == 421

            tools = client.post('/mcp', headers=auth, json={'jsonrpc': '2.0', 'id': 2, 'method': 'tools/list'})
            listed = {tool['name']: tool for tool in tools.json()['result']['tools']}
            assert {'server_status', 'market_quote', 'account_snapshot'} <= listed.keys()
            assert all(tool['annotations']['readOnlyHint'] for tool in listed.values())
            status = client.post('/mcp', headers=auth, json={
                'jsonrpc': '2.0', 'id': 3, 'method': 'tools/call', 'params': {'name': 'server_status', 'arguments': {}},
            })
            assert status.json()['result']['structuredContent']['broker_access'] == 'read_only'
            action = client.post('/mcp', headers=auth, json={
                'jsonrpc': '2.0', 'id': 4, 'method': 'tools/call', 'params': {'name': 'place_order', 'arguments': {}},
            })
            assert action.json()['result']['isError']
            digest_file.unlink()
            assert client.post('/mcp', json=initialize, headers=auth).status_code == 401
