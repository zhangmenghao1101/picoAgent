"""Show Pico layered-memory and retrieval evidence from a saved session."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from pico.memory import LayeredMemory, file_freshness


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--session",
        type=Path,
        default=Path(
            r"D:\AI\goat\.pico\sessions\20261019-140241-12288c.json"
        ),
    )
    parser.add_argument("--workspace", type=Path, default=Path(r"D:\AI\goat"))
    parser.add_argument("--query", default="MCPServer catalog mcp")
    parser.add_argument("--limit", type=int, default=3)
    args = parser.parse_args()

    session = json.loads(args.session.read_text(encoding="utf-8"))
    memory = LayeredMemory(session.get("memory", {}), workspace_root=args.workspace)
    state = memory.to_dict()
    candidates = memory.retrieval_candidates(args.query, limit=args.limit)

    file_summary_evidence = []
    for path, summary in state.get("file_summaries", {}).items():
        current = file_freshness(path, args.workspace)
        file_summary_evidence.append(
            {
                "path": path,
                "summary": summary.get("summary", ""),
                "stored_freshness": summary.get("freshness"),
                "current_freshness": current,
                "fresh": bool(current and current == summary.get("freshness")),
            }
        )

    read_calls = [
        item
        for item in session.get("history", [])
        if item.get("role") == "tool" and item.get("name") == "read_file"
    ]
    unique_read_paths = sorted(
        {
            str(item.get("args", {}).get("path", "")).strip()
            for item in read_calls
            if str(item.get("args", {}).get("path", "")).strip()
        }
    )
    evidence = {
        "session": session.get("id"),
        "external_model_called": False,
        "task_summary": state["working"]["task_summary"],
        "recent_files": state["working"]["recent_files"],
        "episodic_note_count": len(state["episodic_notes"]),
        "durable_topics": state.get("durable_topics", []),
        "read_file_calls_in_history": len(read_calls),
        "unique_read_paths": unique_read_paths,
        "file_summaries": file_summary_evidence,
        "retrieval_query": args.query,
        "retrieved_notes": candidates,
        "compact_memory_view": memory.render_memory_text(),
    }
    print(json.dumps(evidence, ensure_ascii=False, indent=2))

    if not state["working"]["task_summary"]:
        print("ERROR: task summary is empty", file=sys.stderr)
        return 2
    if not state["working"]["recent_files"]:
        print("ERROR: recent file set is empty", file=sys.stderr)
        return 3
    if not file_summary_evidence or not all(item["fresh"] for item in file_summary_evidence):
        print("ERROR: a file summary is missing or stale", file=sys.stderr)
        return 4
    if not candidates:
        print("ERROR: the query did not retrieve any relevant memory", file=sys.stderr)
        return 5
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
