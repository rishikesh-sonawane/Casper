"""Enforce the device-health contract from last-plan.md §4 (`make budget`).

Exit codes: 0 within budget, 1 breach, 2 unusable measurement.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.l9_infrastructure import resources


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Measure Casper against the device budget.")
    parser.add_argument(
        "--during",
        choices=resources.Profiles,
        default="idle",
        help="which profile's ceilings apply (default: idle)",
    )
    parser.add_argument("--save-baseline", action="store_true", help="record the current state as the baseline")
    parser.add_argument("--show-baseline", action="store_true", help="print the recorded baseline and exit")
    parser.add_argument("--json", action="store_true", help="machine-readable output")
    parser.add_argument("--self-test", action="store_true", help="prove the gate can fail, then exit")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    if args.self_test:
        ok, message = resources.self_test()
        print(message)
        return 0 if ok else 1

    config = resources.BudgetConfig.from_settings(REPO_ROOT)

    if args.show_baseline:
        baseline = resources.load_baseline(config.baseline_file)
        if baseline is None:
            print(f"no baseline at {config.baseline_file}", file=sys.stderr)
            return 2
        print(json.dumps(baseline, indent=2, sort_keys=True))
        return 0

    if args.save_baseline:
        payload = resources.capture_baseline(REPO_ROOT)
        resources.save_baseline(config.baseline_file, payload)
        print(f"baseline written to {config.baseline_file}")
        print(json.dumps(payload, indent=2, sort_keys=True))
        return 0

    baseline = resources.load_baseline(config.baseline_file)
    rows = resources.collect(config, REPO_ROOT, profile=args.during, baseline=baseline)
    failed = resources.breaches(rows)

    if args.json:
        print(
            json.dumps(
                [
                    {
                        "metric": row.name,
                        "value": row.value,
                        "unit": row.unit,
                        "ceiling": row.ceiling,
                        "minimum": row.minimum,
                        "ok": not row.breached,
                        "note": row.note,
                    }
                    for row in rows
                ],
                indent=2,
            )
        )
    else:
        print(resources.format_table(rows, args.during))

    if baseline is None:
        print(
            f"\nNo baseline at {config.baseline_file} — run `make budget-baseline` "
            "with the daemon running.",
            file=sys.stderr,
        )

    if failed:
        print("\nBudget breached:", file=sys.stderr)
        for row in failed:
            print(f"  - {row.name}: {row.value:g} {row.unit} ({row.note})", file=sys.stderr)
        return 1

    print("\nWithin budget.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
