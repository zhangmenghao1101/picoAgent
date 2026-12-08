import json

from pico.mcp_client import StreamableHttpMcpClient, _HttpResponse, _decode_mcp_body


def test_decode_mcp_sse_message():
    assert _decode_mcp_body('event: message\ndata: {"jsonrpc":"2.0","id":1,"result":{"ok":true}}\n') == {
        "jsonrpc": "2.0",
        "id": 1,
        "result": {"ok": True},
    }


def test_streamable_client_initializes_and_returns_structured_content():
    class FakeClient(StreamableHttpMcpClient):
        def __init__(self):
            super().__init__("http://example.test/mcp", access_token="secret")
            self.calls = []

        def _post(self, payload, *, include_session, retry_auth=True):
            self.calls.append((payload, include_session))
            method = payload["method"]
            if method == "initialize":
                return _HttpResponse(
                    200,
                    {"Mcp-Session-Id": "session-1"},
                    'data: {"jsonrpc":"2.0","id":1,"result":{"protocolVersion":"2025-06-18"}}',
                )
            if method == "notifications/initialized":
                return _HttpResponse(202, {}, "")
            if method == "tools/call":
                result = {
                    "jsonrpc": "2.0",
                    "id": payload["id"],
                    "result": {
                        "content": [],
                        "isError": False,
                        "structuredContent": {"numberMatched": 1},
                    },
                }
                return _HttpResponse(200, {}, "data: " + json.dumps(result))
            raise AssertionError(method)

    client = FakeClient()
    assert client.call_tool("search_catalog", {"q": "city"}) == {"numberMatched": 1}
    assert client.session_id == "session-1"
    assert [call[0]["method"] for call in client.calls] == [
        "initialize",
        "notifications/initialized",
        "tools/call",
    ]

