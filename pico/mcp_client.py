"""Small Streamable HTTP MCP client used by Pico's read-only integrations.

The implementation intentionally uses only the Python standard library.  It
keeps authentication and transport state outside the model prompt: the model
sees a normal Pico tool, while this module owns OAuth tokens, MCP session ids,
JSON-RPC framing and SSE decoding.
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any, Callable


MCP_PROTOCOL_VERSION = "2025-06-18"


class McpClientError(RuntimeError):
    """Raised when the MCP transport or JSON-RPC response is invalid."""


def _decode_mcp_body(body: str) -> dict[str, Any]:
    """Decode either an application/json response or one SSE message."""

    body = body.strip()
    if not body:
        return {}
    if body.startswith("{"):
        value = json.loads(body)
        if not isinstance(value, dict):
            raise McpClientError("MCP response must be a JSON object")
        return value

    events = []
    for line in body.splitlines():
        line = line.strip()
        if not line.startswith("data:"):
            continue
        payload = line[len("data:") :].strip()
        if not payload:
            continue
        value = json.loads(payload)
        if isinstance(value, dict):
            events.append(value)
    if not events:
        raise McpClientError("MCP response contained neither JSON nor SSE data")
    return events[-1]


class OAuthPasswordTokenProvider:
    """Obtain and cache a local Keycloak access token.

    Passwords and client secrets remain inside this object and are never
    returned as tool output.  A token is refreshed shortly before expiration.
    """

    def __init__(
        self,
        token_url: str,
        client_id: str,
        username: str,
        password: str,
        client_secret: str = "",
        timeout: int = 30,
    ):
        self.token_url = token_url
        self.client_id = client_id
        self.client_secret = client_secret
        self.username = username
        self.password = password
        self.timeout = timeout
        self._token = ""
        self._expires_at = 0.0

    def __call__(self, force_refresh: bool = False) -> str:
        if not force_refresh and self._token and time.time() < self._expires_at - 30:
            return self._token

        form = {
            "grant_type": "password",
            "client_id": self.client_id,
            "username": self.username,
            "password": self.password,
        }
        if self.client_secret:
            form["client_secret"] = self.client_secret
        request = urllib.request.Request(
            self.token_url,
            data=urllib.parse.urlencode(form).encode("utf-8"),
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            raise McpClientError(
                f"GOAT OAuth token request failed with HTTP {exc.code}: {detail}"
            ) from exc
        except urllib.error.URLError as exc:
            raise McpClientError(f"Could not reach GOAT OAuth endpoint: {self.token_url}") from exc

        token = str(payload.get("access_token", "")).strip()
        if not token:
            raise McpClientError("GOAT OAuth response did not contain access_token")
        self._token = token
        self._expires_at = time.time() + int(payload.get("expires_in") or 300)
        return token


@dataclass
class _HttpResponse:
    status: int
    headers: Any
    body: str


class StreamableHttpMcpClient:
    """Minimal stateful MCP client for initialize/list/call operations."""

    def __init__(
        self,
        url: str,
        *,
        access_token: str = "",
        token_provider: Callable[[bool], str] | None = None,
        host_header: str = "",
        timeout: int = 30,
        client_name: str = "pico",
        client_version: str = "0.1",
    ):
        # A trailing slash is important for mounted ASGI MCP apps: following a
        # redirect can drop Authorization headers in several HTTP clients.
        self.url = url.rstrip("/") + "/"
        self.access_token = access_token
        self.token_provider = token_provider
        self.host_header = host_header
        self.timeout = timeout
        self.client_name = client_name
        self.client_version = client_version
        self.session_id = ""
        self._request_id = 0

    def _next_id(self) -> int:
        self._request_id += 1
        return self._request_id

    def _token(self, force_refresh: bool = False) -> str:
        if self.token_provider is not None:
            return self.token_provider(force_refresh)
        return self.access_token

    def _post(
        self,
        payload: dict[str, Any],
        *,
        include_session: bool,
        retry_auth: bool = True,
    ) -> _HttpResponse:
        headers = {
            "Accept": "application/json, text/event-stream",
            "Content-Type": "application/json",
        }
        token = self._token(False)
        if token:
            headers["Authorization"] = f"Bearer {token}"
        if self.host_header:
            headers["Host"] = self.host_header
        if include_session and self.session_id:
            headers["Mcp-Session-Id"] = self.session_id

        request = urllib.request.Request(
            self.url,
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                return _HttpResponse(
                    status=int(response.status),
                    headers=response.headers,
                    body=response.read().decode("utf-8"),
                )
        except urllib.error.HTTPError as exc:
            if exc.code == 401 and retry_auth and self.token_provider is not None:
                self.token_provider(True)
                return self._post(
                    payload,
                    include_session=include_session,
                    retry_auth=False,
                )
            detail = exc.read().decode("utf-8", errors="replace")
            raise McpClientError(
                f"MCP request failed with HTTP {exc.code}: {detail}"
            ) from exc
        except urllib.error.URLError as exc:
            raise McpClientError(f"Could not reach MCP server: {self.url}") from exc

    @staticmethod
    def _result(message: dict[str, Any]) -> dict[str, Any]:
        if "error" in message:
            error = message.get("error") or {}
            raise McpClientError(
                f"MCP JSON-RPC error {error.get('code')}: {error.get('message')}"
            )
        result = message.get("result")
        if not isinstance(result, dict):
            raise McpClientError("MCP JSON-RPC response did not contain an object result")
        return result

    def initialize(self) -> dict[str, Any]:
        response = self._post(
            {
                "jsonrpc": "2.0",
                "id": self._next_id(),
                "method": "initialize",
                "params": {
                    "protocolVersion": MCP_PROTOCOL_VERSION,
                    "capabilities": {},
                    "clientInfo": {
                        "name": self.client_name,
                        "version": self.client_version,
                    },
                },
            },
            include_session=False,
        )
        self.session_id = str(response.headers.get("Mcp-Session-Id", "")).strip()
        if not self.session_id:
            raise McpClientError("MCP initialize response did not return Mcp-Session-Id")
        result = self._result(_decode_mcp_body(response.body))
        self._post(
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            include_session=True,
        )
        return result

    def _ensure_session(self) -> None:
        if not self.session_id:
            self.initialize()

    def list_tools(self) -> list[dict[str, Any]]:
        self._ensure_session()
        response = self._post(
            {
                "jsonrpc": "2.0",
                "id": self._next_id(),
                "method": "tools/list",
                "params": {},
            },
            include_session=True,
        )
        result = self._result(_decode_mcp_body(response.body))
        tools = result.get("tools") or []
        if not isinstance(tools, list):
            raise McpClientError("MCP tools/list returned a non-list tools field")
        return tools

    def call_tool(self, name: str, arguments: dict[str, Any] | None = None) -> Any:
        self._ensure_session()
        response = self._post(
            {
                "jsonrpc": "2.0",
                "id": self._next_id(),
                "method": "tools/call",
                "params": {"name": name, "arguments": arguments or {}},
            },
            include_session=True,
        )
        result = self._result(_decode_mcp_body(response.body))
        if result.get("isError"):
            content = result.get("content") or []
            detail = content[0].get("text") if content and isinstance(content[0], dict) else result
            raise McpClientError(f"MCP tool {name} failed: {detail}")
        if isinstance(result.get("structuredContent"), dict):
            return result["structuredContent"]
        content = result.get("content") or []
        for item in content:
            if not isinstance(item, dict) or item.get("type") != "text":
                continue
            text = str(item.get("text", ""))
            try:
                return json.loads(text)
            except json.JSONDecodeError:
                return text
        return result

