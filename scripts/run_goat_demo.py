"""Run a repeatable two-phase Pico -> GOAT repository + Catalog MCP demo."""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime
from pathlib import Path

from pico.cli import build_agent, build_arg_parser
from pico.goat_mcp import create_goat_mcp_client


PHASE_ONE_PROMPT = """
你正在只读分析 GOAT WebGIS 仓库。请完成第一阶段调查：
1. 使用 list_files、search、read_file 查找 Catalog MCP、Processes API、地图前端和空间分析的关键入口；
2. 必须调用 describe_catalog，然后调用 search_catalog，查询“城市治理”；
3. 对照源码和 MCP 返回，解释“仓库代码事实”与“运行时目录数据”有什么区别；
4. 不修改文件，不运行写命令；最后给出关键文件、实现链路和第一阶段结论。
""".strip()

PHASE_TWO_PROMPT = """
请从上一阶段 checkpoint 恢复，而不是重新从头扫描。完成第二阶段验证：
1. 调用 suggest_terms 检查英文元数据词干“Beij”；
2. 调用 get_catalog_record 获取 beijing-urban-governance-events 完整记录；
3. 结合上一阶段读过的源码，说明 JWT -> MCP会话 -> 工具参数校验 -> Catalog Store -> STAC结果的调用链；
4. 输出一段3分钟面试演示话术，并明确哪些是实操、哪些只是源码梳理。
不要修改GOAT仓库。
""".strip()


def parse_env(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, value = line.split("=", 1)
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
            value = value[1:-1]
        values[name.strip()] = value
    return values


def configure_environment(pico_env: Path, goat_env: Path) -> None:
    if pico_env.exists():
        for name, value in parse_env(pico_env).items():
            os.environ.setdefault(name, value)
    if not goat_env.exists():
        raise FileNotFoundError(f"GOAT compose env not found: {goat_env}")

    goat = parse_env(goat_env)
    public_url = goat.get("GOAT_PUBLIC_URL", "http://localhost:8088").rstrip("/")
    realm = goat.get("REALM_NAME", "goat")
    keycloak_url = goat.get("KEYCLOAK_PUBLIC_URL", f"{public_url}/keycloak").rstrip("/")
    # Connect through localhost, while preserving the host accepted by GOAT's
    # DNS-rebinding allowlist.  No secret is placed in a prompt or CLI argument.
    os.environ["PICO_GOAT_MCP_URL"] = "http://localhost:8088/catalog/mcp/"
    os.environ["PICO_GOAT_MCP_HOST_HEADER"] = goat.get("GOAT_HOSTNAME", "localhost")
    os.environ["PICO_GOAT_OIDC_TOKEN_URL"] = (
        f"{keycloak_url}/realms/{realm}/protocol/openid-connect/token"
    )
    os.environ["PICO_GOAT_CLIENT_ID"] = goat.get("KEYCLOAK_CLIENT_ID", "goat")
    os.environ["PICO_GOAT_CLIENT_SECRET"] = goat.get("KEYCLOAK_CLIENT_SECRET", "")
    os.environ["PICO_GOAT_USERNAME"] = goat.get("GOAT_ADMIN_EMAIL", "")
    os.environ["PICO_GOAT_PASSWORD"] = goat.get("GOAT_ADMIN_PASSWORD", "")


def preflight() -> dict:
    client = create_goat_mcp_client()
    tool_names = sorted(tool["name"] for tool in client.list_tools())
    described = client.call_tool("describe_catalog", {"max_values": 10})
    searched = client.call_tool("search_catalog", {"q": "城市治理", "limit": 3})
    suggested = client.call_tool("suggest_terms", {"prefix": "Beij", "limit": 5})
    record = client.call_tool(
        "get_catalog_record", {"item_id": "beijing-urban-governance-events"}
    )
    return {
        "tools": tool_names,
        "catalog_items": described.get("items"),
        "catalog_collections": described.get("collections"),
        "search_matches": searched.get("numberMatched"),
        "search_ids": [item.get("id") for item in searched.get("results", [])],
        "suggestions": suggested.get("matches", []),
        "record_id": record.get("id"),
        "record_title": record.get("title"),
    }


def pico_namespace(args, resume: str | None = None):
    command = [
        "--cwd",
        str(args.goat_root),
        "--provider",
        args.provider,
        "--approval",
        "never",
        "--max-steps",
        str(args.max_steps),
        "--max-new-tokens",
        str(args.max_new_tokens),
    ]
    if args.model:
        command.extend(["--model", args.model])
    if resume:
        command.extend(["--resume", resume])
    return build_arg_parser().parse_args(command)


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8")
    project_root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--goat-root", type=Path, default=Path(r"D:\AI\goat"))
    parser.add_argument(
        "--goat-env",
        type=Path,
        default=Path(r"D:\AI\goat\deploy\compose\.env"),
    )
    parser.add_argument("--pico-env", type=Path, default=project_root / ".env")
    parser.add_argument(
        "--provider",
        choices=("ollama", "openai", "anthropic", "deepseek"),
        default="deepseek",
    )
    parser.add_argument("--model", default=None)
    parser.add_argument("--max-steps", type=int, default=12)
    parser.add_argument("--max-new-tokens", type=int, default=900)
    parser.add_argument("--preflight-only", action="store_true")
    args = parser.parse_args()

    configure_environment(args.pico_env, args.goat_env)
    evidence = preflight()
    print("MCP PREFLIGHT")
    print(json.dumps(evidence, ensure_ascii=False, indent=2))
    if args.preflight_only:
        return 0

    first = build_agent(pico_namespace(args))
    print("\nPHASE 1 - repository inspection + catalog discovery")
    phase_one = first.ask(PHASE_ONE_PROMPT)
    print(phase_one)
    session_id = first.session["id"]
    first_run = str(first.current_run_dir or "")

    resumed = build_agent(pico_namespace(args, resume=session_id))
    print(f"\nRESUME STATUS: {resumed.resume_state.get('status')}")
    print("\nPHASE 2 - checkpoint resume + catalog record verification")
    phase_two = resumed.ask(PHASE_TWO_PROMPT)
    print(phase_two)

    used_tools = [
        item.get("name")
        for item in resumed.session.get("history", [])
        if item.get("role") == "tool"
    ]
    required_tools = {
        "describe_catalog",
        "search_catalog",
        "suggest_terms",
        "get_catalog_record",
    }
    missing_tools = sorted(required_tools - set(used_tools))
    output_dir = project_root / "demo_outputs"
    output_dir.mkdir(parents=True, exist_ok=True)
    output_path = output_dir / f"goat-pico-demo-{datetime.now():%Y%m%d-%H%M%S}.md"
    output_path.write_text(
        "\n".join(
            [
                "# Pico × GOAT 演示报告",
                "",
                "## MCP预检证据",
                "",
                "```json",
                json.dumps(evidence, ensure_ascii=False, indent=2),
                "```",
                "",
                f"- Session: `{session_id}`",
                f"- Resume status: `{resumed.resume_state.get('status')}`",
                f"- First run: `{first_run}`",
                f"- Second run: `{resumed.current_run_dir or ''}`",
                f"- MCP tools observed in Pico trace: `{', '.join(sorted(set(used_tools) & required_tools))}`",
                f"- Missing MCP tools: `{', '.join(missing_tools) or 'none'}`",
                "",
                "## 第一阶段输出",
                "",
                phase_one,
                "",
                "## 第二阶段输出",
                "",
                phase_two,
                "",
            ]
        ),
        encoding="utf-8",
    )
    print(f"\nSESSION: {session_id}")
    print(f"REPORT: {output_path}")
    if missing_tools:
        print("WARNING: model did not call all required MCP tools: " + ", ".join(missing_tools))
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

