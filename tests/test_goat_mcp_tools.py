import json

from pico.models import FakeModelClient
from pico.runtime import Pico, SessionStore
from pico.workspace import WorkspaceContext


def make_agent(tmp_path):
    return Pico(
        model_client=FakeModelClient([]),
        workspace=WorkspaceContext.build(tmp_path),
        session_store=SessionStore(tmp_path / ".pico" / "sessions"),
        approval_policy="never",
    )


def test_goat_tools_are_registered_as_safe_when_configured(tmp_path, monkeypatch):
    monkeypatch.setenv("PICO_GOAT_MCP_URL", "http://localhost:8088/catalog/mcp/")
    agent = make_agent(tmp_path)
    for name in (
        "describe_catalog",
        "search_catalog",
        "suggest_terms",
        "get_catalog_record",
    ):
        assert name in agent.tools
        assert agent.tools[name]["risky"] is False


def test_goat_tool_result_flows_through_normal_tool_runner(tmp_path, monkeypatch):
    monkeypatch.setenv("PICO_GOAT_MCP_URL", "http://localhost:8088/catalog/mcp/")

    class FakeMcp:
        def call_tool(self, name, args):
            return {"name": name, "args": args, "numberMatched": 1}

    monkeypatch.setattr("pico.tools.create_goat_mcp_client", lambda: FakeMcp())
    agent = make_agent(tmp_path)
    content = agent.tools["search_catalog"]["run"]({"q": "城市治理", "limit": 3})
    result = json.loads(content)
    assert result["name"] == "search_catalog"
    assert result["numberMatched"] == 1

