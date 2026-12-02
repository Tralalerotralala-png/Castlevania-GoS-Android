"""Maintainer CLI; the portable release uses the desktop entry point."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from .controller import SetupController, SetupError


def main() -> int:
    parser = argparse.ArgumentParser(description="Local original-image setup; game content is not included.")
    parser.add_argument("--app-root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--data-root", type=Path)
    actions = parser.add_subparsers(dest="action", required=True)
    actions.add_parser("capabilities")
    inspect = actions.add_parser("inspect")
    inspect.add_argument("image", type=Path)
    build = actions.add_parser("build")
    build.add_argument("image", type=Path)
    build.add_argument("--output", type=Path, required=True)
    build.add_argument("--provider", type=Path)
    install = actions.add_parser("install")
    install.add_argument("receipt", type=Path)
    install.add_argument("--device", required=True)
    args = parser.parse_args()
    controller = SetupController(args.app_root, args.data_root)
    try:
        if args.action == "capabilities":
            result = controller.capabilities()
        elif args.action == "inspect":
            result = controller.inspect(args.image)
        elif args.action == "build":
            result = controller.build(args.image, args.output, args.provider)
        else:
            result = controller.install(args.receipt, args.device)
        print(json.dumps(result, indent=2, default=str))
        return 0
    except SetupError as exc:
        print(json.dumps({"status": "blocked", "reason": str(exc)}))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
