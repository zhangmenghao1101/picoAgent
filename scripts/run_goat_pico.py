"""Start Pico's interactive REPL with the GOAT workspace and Catalog MCP."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from pico.cli import main as pico_main
from run_goat_demo import configure_environment


def _has_option(arguments: list[str], name: str) -> bool:
    return name in arguments or any(item.startswith(name + "=") for item in arguments)


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8")

    project_root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(
        description="Run interactive Pico against GOAT; unknown arguments pass through to Pico.",
        add_help=False,
    )
    parser.add_argument("--goat-root", type=Path, default=Path(r"D:\AI\goat"))
    parser.add_argument(
        "--goat-env",
        type=Path,
        default=Path(r"D:\AI\goat\deploy\compose\.env"),
    )
    parser.add_argument("--pico-env", type=Path, default=project_root / ".env")
    wrapper_args, pico_args = parser.parse_known_args()

    configure_environment(wrapper_args.pico_env, wrapper_args.goat_env)

    forwarded: list[str] = []
    if not _has_option(pico_args, "--cwd"):
        forwarded.extend(["--cwd", str(wrapper_args.goat_root)])
    if not _has_option(pico_args, "--provider"):
        forwarded.extend(["--provider", "deepseek"])
    if not _has_option(pico_args, "--approval"):
        forwarded.extend(["--approval", "ask"])
    forwarded.extend(pico_args)

    print("Pico × GOAT interactive launcher")
    print(f"workspace: {wrapper_args.goat_root.resolve()}")
    print("catalog MCP: configured (credentials remain in the transport layer)")
    print("privacy: an external provider receives prompt-selected source excerpts")
    return int(pico_main(forwarded) or 0)


if __name__ == "__main__":
    raise SystemExit(main())
