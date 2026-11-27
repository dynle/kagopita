"""python -m jev.evaluate validate|run ... ; validation never calls an API."""

import argparse
import json
from pathlib import Path

from dotenv import load_dotenv

from jev.openjev import openjev_from_env
from jev.evaluation import execute_evaluation, prepare_evaluation


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Evaluate Kagopita basket recognition")
    parser.add_argument("command", choices=["validate", "run"])
    parser.add_argument("manifest", type=Path, help="Evaluation JSON with manually verified ground truth")
    parser.add_argument("--data-dir", type=Path, default=Path("database/data"))
    parser.add_argument("--output", type=Path, help="New output directory for this run")
    parser.add_argument("--live", action="store_true", help="Send photos to the local OpenJev server")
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
        provider = openjev_from_env()
        if not provider.configured:
            raise ValueError(provider.configuration_error)
        if len(prepared.products) > provider.max_products:
            raise ValueError(f"OpenJev supports up to {provider.max_products} reference products.")
        report = execute_evaluation(prepared, provider, args.output, source="live_api")
        print(json.dumps(report["summary"], ensure_ascii=False, indent=2))
        return 1 if report["summary"]["errors"] else 0
    except (ValueError, OSError) as exc:
        parser.exit(2, f"Evaluation failed: {exc}\n")


if __name__ == "__main__":
    raise SystemExit(main())
