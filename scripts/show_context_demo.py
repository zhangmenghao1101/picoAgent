"""Show Pico context-governance evidence from a completed run report."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def latest_report(runs_root: Path) -> Path:
    reports = sorted(
        runs_root.glob("run_*/report.json"),
        key=lambda path: path.stat().st_mtime,
        reverse=True,
    )
    for path in reports:
        payload = json.loads(path.read_text(encoding="utf-8"))
        if payload.get("prompt_metadata", {}).get("history"):
            return path
    raise FileNotFoundError(f"No completed Pico report found under {runs_root}")


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs-root", type=Path, default=Path(r"D:\AI\goat\.pico\runs"))
    parser.add_argument("--report", type=Path, default=None)
    args = parser.parse_args()

    report_path = args.report or latest_report(args.runs_root)
    report = json.loads(report_path.read_text(encoding="utf-8"))
    metadata = report["prompt_metadata"]
    history = metadata["history"]
    raw_chars = int(history["raw_chars"])
    rendered_chars = int(history["rendered_chars"])
    reduction = 0.0 if not raw_chars else 100 * (1 - rendered_chars / raw_chars)
    budget = int(metadata["prompt_budget_chars"])
    prompt_chars = int(metadata["prompt_chars"])

    evidence = {
        "report": str(report_path),
        "prompt_budget_chars": budget,
        "final_prompt_chars": prompt_chars,
        "prompt_usage_percent": round(100 * prompt_chars / budget, 2),
        "prompt_over_budget": bool(metadata["prompt_over_budget"]),
        "history_raw_chars": raw_chars,
        "history_rendered_chars": rendered_chars,
        "history_reduction_percent": round(reduction, 2),
        "collapsed_duplicate_reads": int(history["collapsed_duplicate_reads"]),
        "summarized_tool_results": int(history["summarized_tool_count"]),
        "reused_file_summaries": int(history["reused_file_summary_count"]),
        "section_budgets": metadata["section_budgets"],
        "reduction_order": metadata["reduction_order"],
        "current_request_preserved": (
            metadata["current_request"]["raw_chars"]
            == metadata["current_request"]["rendered_chars"]
        ),
    }
    print(json.dumps(evidence, ensure_ascii=False, indent=2))

    if metadata["prompt_over_budget"]:
        print("ERROR: final prompt exceeded its configured budget", file=sys.stderr)
        return 2
    if rendered_chars > raw_chars:
        print("ERROR: rendered history is larger than raw history", file=sys.stderr)
        return 3
    if not evidence["current_request_preserved"]:
        print("ERROR: current request was unexpectedly clipped", file=sys.stderr)
        return 4
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
