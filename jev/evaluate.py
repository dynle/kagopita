"""python -m jev.evaluate validate|run ... ; validation never calls an API."""

import argparse
import json
import os
from pathlib import Path

from dotenv import load_dotenv

from jev.client import JevClient
from jev.evaluation import execute_evaluation, prepare_evaluation


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Evaluate Kagopita basket recognition")
    parser.add_argument("command", choices=["validate", "run"])
    parser.add_argument("manifest", type=Path, help="Evaluation JSON with manually verified ground truth")
    parser.add_argument("--data-dir", type=Path, default=Path("database/data"))
    parser.add_argument("--output", type=Path, help="New output directory for this run")
    parser.add_argument("--live", action="store_true", help="Send photos to Jev and incur API charges")
    parser.add_argument("--max-calls", type=int, default=10, help="Maximum calls (default 10). Abort before sending if the dataset exceeds this limit.")
    args = parser.parse_args(argv)
    try:
        prepared = prepare_evaluation(args.manifest, args.data_dir)
        if args.command == "validate":
            print(json.dumps({"valid": True, "cases": len(prepared.dataset.cases),
                              "products": len(prepared.products), "api_calls": 0}, ensure_ascii=False))
            return 0
        if not args.live or args.output is None:
            raise ValueError("For live calls, specify --live and --output with a new output directory.")
        if args.max_calls < 1 or len(prepared.dataset.cases) > args.max_calls:
            raise ValueError("The dataset exceeds --max-calls. Check the total number of cases.")
        load_dotenv(Path.cwd() / ".env", override=False)
        key = os.getenv("TYPESAFE_API_KEY", "").strip()
        if not key:
            raise ValueError("Set TYPESAFE_API_KEY in your local .env file or environment.")
        provider = JevClient(key, os.getenv("JEV_MODEL", "jev-1.14.0"))
        report = execute_evaluation(prepared, provider, args.output, source="live_api")
        print(json.dumps(report["summary"], ensure_ascii=False, indent=2))
        return 1 if report["summary"]["errors"] else 0
    except (ValueError, OSError) as exc:
        parser.exit(2, f"Evaluation failed: {exc}\n")


if __name__ == "__main__":
    raise SystemExit(main())
