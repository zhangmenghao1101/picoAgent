"""Configuration and tool metadata for GOAT Catalog MCP."""

from __future__ import annotations

import os

from .mcp_client import OAuthPasswordTokenProvider, StreamableHttpMcpClient


GOAT_MCP_ENV_NAMES = (
    "PICO_GOAT_MCP_URL",
    "PICO_GOAT_MCP_HOST_HEADER",
    "PICO_GOAT_ACCESS_TOKEN",
    "PICO_GOAT_OIDC_TOKEN_URL",
    "PICO_GOAT_CLIENT_ID",
    "PICO_GOAT_CLIENT_SECRET",
    "PICO_GOAT_USERNAME",
    "PICO_GOAT_PASSWORD",
)

GOAT_MCP_TOOL_SPECS = {
    "describe_catalog": {
        "schema": {"max_values": "int=40"},
        "risky": False,
        "description": "Call GOAT Catalog MCP to list real filters and vocabulary.",
    },
    "search_catalog": {
        "schema": {
            "q": "str=None",
            "bbox": "str=None",
            "bbox_boost": "str=None",
            "themes": "str=None",
            "language": "str=None",
            "year": "int=None",
            "license": "str=None",
            "publisher": "str=None",
            "type": "str=None",
            "geographical_code": "str=None",
            "geometry_type": "str=None",
            "datetime": "str=None",
            "sortby": "str=None",
            "limit": "int=10",
            "offset": "int=0",
        },
        "risky": False,
        "description": "Call GOAT Catalog MCP to search datasets and facets.",
    },
    "suggest_terms": {
        "schema": {"prefix": "str", "limit": "int=10"},
        "risky": False,
        "description": "Call GOAT Catalog MCP to test catalog vocabulary prefixes.",
    },
    "get_catalog_record": {
        "schema": {"item_id": "str"},
        "risky": False,
        "description": "Call GOAT Catalog MCP to retrieve one full STAC record.",
    },
}


def goat_mcp_is_configured() -> bool:
    return bool(os.environ.get("PICO_GOAT_MCP_URL", "").strip())


def create_goat_mcp_client() -> StreamableHttpMcpClient:
    url = os.environ.get("PICO_GOAT_MCP_URL", "").strip()
    if not url:
        raise RuntimeError("PICO_GOAT_MCP_URL is not configured")

    access_token = os.environ.get("PICO_GOAT_ACCESS_TOKEN", "").strip()
    token_url = os.environ.get("PICO_GOAT_OIDC_TOKEN_URL", "").strip()
    token_provider = None
    if not access_token and token_url:
        required = {
            "PICO_GOAT_CLIENT_ID": os.environ.get("PICO_GOAT_CLIENT_ID", ""),
            "PICO_GOAT_USERNAME": os.environ.get("PICO_GOAT_USERNAME", ""),
            "PICO_GOAT_PASSWORD": os.environ.get("PICO_GOAT_PASSWORD", ""),
        }
        missing = [name for name, value in required.items() if not value]
        if missing:
            raise RuntimeError("Missing GOAT OAuth settings: " + ", ".join(missing))
        token_provider = OAuthPasswordTokenProvider(
            token_url=token_url,
            client_id=required["PICO_GOAT_CLIENT_ID"],
            client_secret=os.environ.get("PICO_GOAT_CLIENT_SECRET", ""),
            username=required["PICO_GOAT_USERNAME"],
            password=required["PICO_GOAT_PASSWORD"],
        )
    if not access_token and token_provider is None:
        raise RuntimeError(
            "Configure PICO_GOAT_ACCESS_TOKEN or the PICO_GOAT_OIDC_* OAuth settings"
        )

    return StreamableHttpMcpClient(
        url=url,
        access_token=access_token,
        token_provider=token_provider,
        host_header=os.environ.get("PICO_GOAT_MCP_HOST_HEADER", "").strip(),
        client_name="pico-goat-demo",
    )

