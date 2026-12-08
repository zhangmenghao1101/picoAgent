"""Deterministic Pico baseline: inspect GOAT without calling an external model."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

from pico import FakeModelClient, MiniAgent, SessionStore, WorkspaceContext
from pico.run_store import RunStore


MODEL_OUTPUTS = [
    '<tool>{"name":"list_files","args":{"path":"apps/catalog/src/catalog/routers"}}</tool>',
    '<tool>{"name":"search","args":{"pattern":"async def search_catalog","path":"apps/catalog/src/catalog"}}</tool>',
    '<tool>{"name":"read_file","args":{"path":"apps/catalog/src/catalog/routers/mcp.py","start":230,"end":390}}</tool>',
    (
        "<final>已通过受限本地工具定位并读取 GOAT Catalog MCP："
        "search_catalog 位于 apps/catalog/src/catalog/routers/mcp.py，"
        "同一模块还定义 describe_catalog。此结论来自真实工具结果；"
        "FakeModelClient 只用于提供确定性的工具调用序列，不代表真实模型推理能力。</final>"
    ),
]


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    project_root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--goat-root", type=Path, default=Path(r"D:\AI\goat"))
    parser.add_argument(
        "--artifact-root",
        type=Path,
        default=project_root / "demo_outputs" / "local-read-demo",
    )
    args = parser.parse_args()

    workspace = WorkspaceContext.build(args.goat_root)
    args.artifact_root.mkdir(parents=True, exist_ok=True)
    agent = MiniAgent(
        model_client=FakeModelClient(MODEL_OUTPUTS),
        workspace=workspace,
        session_store=SessionStore(args.artifact_root / "sessions"),
        run_store=RunStore(args.artifact_root / "runs"),
        approval_policy="never",
        max_steps=6,
        read_only=True,
    )

    answer = agent.ask("只读定位并读取 GOAT Catalog MCP 的 search_catalog 实现")
    tool_names = [
        item.get("name")
        for item in agent.session.get("history", [])
        if item.get("role") == "tool"
    ]
    boundary_result = agent.run_tool(
        "read_file",
        {"path": r"..\pico\pico\README.md", "start": 1, "end": 5},
    )
    memory = agent.memory.to_dict()
    checkpoint = agent.current_checkpoint() or {}
    report = {
        "mode": "deterministic-fake-model",
        "external_model_called": False,
        "workspace_root": str(workspace.repo_root),
        "answer": answer,
        "tools_observed": tool_names,
        "recent_files": memory.get("working", {}).get("recent_files", []),
        "file_summary_paths": sorted(memory.get("file_summaries", {})),
        "checkpoint_id": checkpoint.get("checkpoint_id", ""),
        "checkpoint_trigger": checkpoint.get("trigger", ""),
        "boundary_check_blocked": any(
            marker in boundary_result.lower()
            for marker in ("outside workspace", "escapes workspace")
        ),
        "boundary_check_result": boundary_result,
        "run_dir": str(agent.current_run_dir or ""),
        "session_id": agent.session["id"],
    }

    report_path = args.artifact_root / f"report-{datetime.now():%Y%m%d-%H%M%S}.json"
    report_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))
    print(f"REPORT: {report_path}")

    required = {"list_files", "search", "read_file"}
    if not required.issubset(tool_names):
        print("ERROR: local tool chain was incomplete", file=sys.stderr)
        return 2
    if not report["boundary_check_blocked"]:
        print("ERROR: workspace boundary check did not block traversal", file=sys.stderr)
        return 3
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
