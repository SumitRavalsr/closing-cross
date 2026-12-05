import asyncio
import json

import httpx
import pytest
from mcp.server.fastmcp.exceptions import ToolError

from angel_one_mcp.server import create_server
from angel_one_mcp.smartapi.client import HISTORY, LOGIN, SEARCH
from angel_one_mcp.smartapi.reads import Read


def test_mcp_fixed_reads_and_session_recovery(tmp_path, monkeypatch):
    credentials = tmp_path / 'angel.json'
    credentials.write_text(json.dumps({
        'api_key': 'mock-api-key', 'client_code': 'mock-client', 'pin': '0123',
        'totp_secret': 'JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP',
    }), encoding='utf-8')
    credentials.chmod(0o600)
    monkeypatch.setenv('ANGEL_CREDENTIALS_FILE', str(credentials))
    clock = iter(range(100, 1000, 30))
    monkeypatch.setattr('angel_one_mcp.smartapi.reads.monotonic', lambda: next(clock))
    requests = []
    candle = ['2026-11-18T09:15:00+05:30', 100_000_000_001, 100_000_000_004,
              100_000_000_000, 100_000_000_003, 100_000_000_000]
    candles = [candle] * 5_500
    assert len(json.dumps(candles)) > 500_000
    historical_request = {
        'exchange': 'NSE', 'symboltoken': '2885', 'interval': 'FIVE_MINUTE',
        'fromdate': '2026-08-12 09:15', 'todate': '2026-11-19 15:30',
    }
    margin_request = {'positions': [
        {'exchange': 'NFO', 'token': '67308', 'qty': 50, 'price': 0,
         'productType': 'INTRADAY', 'tradeType': 'SELL', 'orderType': 'MARKET'},
    ]}
    gtt_request = {'status': ['NEW', 'ACTIVE'], 'page': 1, 'count': 125}

    def upstream(request):
        assert request.url.host == 'apiconnect.angelone.in'
        path = request.url.path
        requests.append(path)
        if path == LOGIN:
            assert 'authorization' not in request.headers
            assert request.headers['X-PrivateKey'] == 'mock-api-key'
            assert json.loads(request.content)['password'] == '0123'
            return httpx.Response(200, json={'status': True, 'data': {'jwtToken': 'mock-jwt'}})
        assert request.headers['Authorization'] == 'Bearer mock-jwt'
        if path == SEARCH:
            assert request.method == 'POST'
            assert json.loads(request.content) == {'exchange': 'NSE', 'searchscrip': 'reliance'}
            if requests.count(SEARCH) == 1:
                return httpx.Response(200, json={'status': False, 'errorCode': 'AG8002', 'message': 'upstream text'})
            return httpx.Response(200, json={'status': True, 'data': [{
                'symboltoken': '2885', 'jwtToken': 'mock-jwt', 'private_key': 'mock-api-key',
            }]})
        if path == HISTORY:
            assert request.method == 'POST'
            assert json.loads(request.content) == historical_request
            return httpx.Response(200, json={'status': True, 'data': candles})
        if path == Read.MARGIN.value:
            assert json.loads(request.content) == margin_request
            return httpx.Response(200, json={'status': True, 'data': {}})
        if path == Read.GTT_LIST.value:
            assert json.loads(request.content) == gtt_request
            return httpx.Response(200, json={'status': True, 'data': []})
        assert path.endswith('/getHolding') and request.method == 'GET'
        return httpx.Response(302, headers={'Location': 'https://other.invalid/'})

    async def exercise(server):
        tools = {tool.name: tool for tool in await server.list_tools()}
        assert 'saved_report' not in tools
        for name in ('search_instruments', 'historical_data', 'account_snapshot', 'order_details', 'server_status'):
            assert tools[name].annotations.readOnlyHint
        with pytest.raises(ToolError):
            await server.call_tool('order_details', {'unique_order_id': '../../placeOrder'})
        _, result = await server.call_tool('server_status', {})
        assert result['status'] == 'ok'
        assert result['broker_access'] == 'trading_enabled'
        assert not requests
        _, result = await server.call_tool('search_instruments', {'exchange': 'NSE', 'searchscrip': 'reliance'})
        assert result == {'data': [{'symboltoken': '2885'}]}
        assert set(tools['historical_data'].inputSchema['properties']) == {*historical_request, 'kind'}
        _, historical = await server.call_tool('historical_data', historical_request)
        assert historical == {'data': candles}
        await server.call_tool('estimate_margin', margin_request)
        await server.call_tool('gtt_rules', gtt_request)
        with pytest.raises(ToolError, match='302'):
            await server.call_tool('account_snapshot', {'view': 'holdings'})
        assert requests[:-1] == [LOGIN, SEARCH, LOGIN, SEARCH, HISTORY, Read.MARGIN.value, Read.GTT_LIST.value]
        assert len(requests) == 8

    with httpx.Client(transport=httpx.MockTransport(upstream), follow_redirects=True) as http:
        asyncio.run(exercise(create_server(http)))
