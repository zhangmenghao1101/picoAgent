"""Demonstrate Pico checkpoint/resume validation without an external model."""

from __future__ import annotations

import argparse
import copy
import json
import sys
import tempfile
from datetime import datetime
from pathlib import Path

from pico import FakeModelClient, MiniAgent, SessionStore, WorkspaceContext
from pico.run_store import RunStore


def build_resumed(
    workspace_root: Path,
    store: SessionStore,
    session_id: str,
    run_store: RunStore,
) -> MiniAgent:
    return MiniAgent.from_session(
        model_client=FakeModelClient(["<final>Resumed.</final>"]),
        workspace=WorkspaceContext.build(
            workspace_root,
            repo_root_override=workspace_root,
        ),
        session_store=store,
        session_id=session_id,
        run_store=run_store,
        approval_policy="never",
        max_steps=4,
        max_new_tokens=128,
        read_only=True,
    )


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    project_root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--artifact-root",
        type=Path,
        default=project_root / "demo_outputs" / "resume-demo",
    )
    args = parser.parse_args()

    demo_root = args.artifact_root / f"demo-{datetime.now():%Y%m%d-%H%M%S}"
    temporary_workspaces = tempfile.TemporaryDirectory(
        prefix="pico-resume-demo-"
    )
    workspace_parent = Path(temporary_workspaces.name)
    workspace_a = workspace_parent / "workspace-a"
    workspace_b = workspace_parent / "workspace-b"
    workspace_a.mkdir(parents=True)
    workspace_b.mkdir(parents=True)
    source_text = "def catalog_entry():\n    return 'goat-mcp'\n"
    (workspace_a / "sample.py").write_text(source_text, encoding="utf-8")
    (workspace_b / "sample.py").write_text(source_text, encoding="utf-8")

    store = SessionStore(demo_root / "sessions")
    run_store = RunStore(demo_root / "runs")
    original = MiniAgent(
        model_client=FakeModelClient(
            [
                '<tool>{"name":"read_file","args":{"path":"sample.py","start":1,"end":20}}</tool>',
                "<final>Read sample.py and captured the catalog entry.</final>",
            ]
        ),
        workspace=WorkspaceContext.build(
            workspace_a,
            repo_root_override=workspace_a,
        ),
        session_store=store,
        run_store=run_store,
        approval_policy="never",
        max_steps=4,
        max_new_tokens=128,
        read_only=True,
    )
    original.ask("Read sample.py and remember the catalog entry")
    session_id = original.session["id"]
    original_checkpoint = dict(original.current_checkpoint() or {})

    full_valid = build_resumed(workspace_a, store, session_id, run_store)
    full_valid_state = dict(full_valid.resume_state)

    (workspace_a / "sample.py").write_text(
        "def catalog_entry():\n    return 'changed-after-checkpoint'\n",
        encoding="utf-8",
    )
    partial_stale = build_resumed(workspace_a, store, session_id, run_store)
    partial_stale_state = dict(partial_stale.resume_state)

    workspace_mismatch = build_resumed(workspace_b, store, session_id, run_store)
    workspace_mismatch_state = dict(workspace_mismatch.resume_state)

    schema_session = copy.deepcopy(store.load(session_id))
    schema_session_id = session_id + "-schema"
    schema_session["id"] = schema_session_id
    current_id = schema_session["checkpoints"]["current_id"]
    schema_session["checkpoints"]["items"][current_id]["schema_version"] = "legacy-v0"
    store.save(schema_session)
    schema_mismatch = build_resumed(
        workspace_b,
        store,
        schema_session_id,
        run_store,
    )

    evidence = {
        "external_model_called": False,
        "artifact_root": str(demo_root),
        "session_id": session_id,
        "checkpoint": {
            "checkpoint_id": original_checkpoint.get("checkpoint_id"),
            "parent_checkpoint_id": original_checkpoint.get("parent_checkpoint_id"),
            "schema_version": original_checkpoint.get("schema_version"),
            "current_goal": original_checkpoint.get("current_goal"),
            "completed": original_checkpoint.get("completed"),
            "current_blocker": original_checkpoint.get("current_blocker"),
            "next_step": original_checkpoint.get("next_step"),
            "key_files": original_checkpoint.get("key_files"),
        },
        "scenarios": {
            "same_workspace_and_runtime": full_valid_state,
            "key_file_changed": partial_stale_state,
            "different_workspace": workspace_mismatch_state,
            "checkpoint_schema_changed": dict(schema_mismatch.resume_state),
        },
    }
    report_path = demo_root / "resume-evidence.json"
    report_path.write_text(
        json.dumps(evidence, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(evidence, ensure_ascii=False, indent=2))
    print(f"REPORT: {report_path}")

    expected = {
        "same_workspace_and_runtime": "full-valid",
        "key_file_changed": "partial-stale",
        "different_workspace": "workspace-mismatch",
        "checkpoint_schema_changed": "schema-mismatch",
    }
    for scenario, status in expected.items():
        actual = evidence["scenarios"][scenario]["status"]
        if actual != status:
            print(
                f"ERROR: {scenario} expected {status}, got {actual}",
                file=sys.stderr,
            )
            temporary_workspaces.cleanup()
            return 2
    temporary_workspaces.cleanup()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
