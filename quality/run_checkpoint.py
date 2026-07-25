"""Builds and runs a Great Expectations checkpoint against the raw and
mart layers. Exits non-zero only if a CRITICAL-severity expectation
failed — warning-severity failures (currently just the freshness check)
are recorded but don't fail the run. See quality/suites.py for what's
checked, and why each check is critical or warning.

Writes a summary to quality/results/latest_checkpoint_result.json on
every run (pass or fail) — quality_report.py reads this to report a
validation failure count.

Usage:
    python -m quality.run_checkpoint
"""

import json
import os
import sys
from datetime import datetime, timezone

import great_expectations as gx

from quality.connection import get_connection_string
from quality.suites import add_marts_suites, add_raw_vehicle_events_suites

RESULT_PATH = os.path.join(os.path.dirname(__file__), "results", "latest_checkpoint_result.json")


def _severity_str(expectation_config):
    severity = expectation_config.severity
    return getattr(severity, "value", str(severity)).lower()


def run():
    context = gx.get_context(mode="ephemeral")
    data_source = context.data_sources.add_postgres("warehouse", connection_string=get_connection_string())

    suites_and_batches = []
    suites_and_batches += add_raw_vehicle_events_suites(context, data_source)
    suites_and_batches += add_marts_suites(context, data_source)

    validation_definitions = []
    for suite, batch_def in suites_and_batches:
        vd = context.validation_definitions.add(
            gx.ValidationDefinition(name=f"{suite.name}_validation", data=batch_def, suite=suite)
        )
        validation_definitions.append(vd)

    checkpoint = context.checkpoints.add(
        gx.Checkpoint(name="transitpulse_checkpoint", validation_definitions=validation_definitions)
    )
    result = checkpoint.run()

    critical_failures = []
    warning_failures = []
    total_expectations = 0
    total_failed = 0

    for validation_result in result.run_results.values():
        suite_name = validation_result.suite_name
        for r in validation_result.results:
            total_expectations += 1
            if r.success:
                continue
            total_failed += 1
            entry = {
                "suite": suite_name,
                "expectation_type": r.expectation_config.type,
                "kwargs": {k: v for k, v in r.expectation_config.kwargs.items() if k != "batch_id"},
                "unexpected_percent": r.result.get("unexpected_percent"),
                "unexpected_count": r.result.get("unexpected_count"),
            }
            if _severity_str(r.expectation_config) == "critical":
                critical_failures.append(entry)
            else:
                warning_failures.append(entry)

    summary = {
        "run_at": datetime.now(timezone.utc).isoformat(),
        "success": len(critical_failures) == 0,
        "total_expectations": total_expectations,
        "total_failed": total_failed,
        "critical_failures": critical_failures,
        "warning_failures": warning_failures,
    }

    os.makedirs(os.path.dirname(RESULT_PATH), exist_ok=True)
    with open(RESULT_PATH, "w") as f:
        json.dump(summary, f, indent=2, default=str)

    print(json.dumps(summary, indent=2, default=str))
    return summary


def main():
    summary = run()
    sys.exit(0 if summary["success"] else 1)


if __name__ == "__main__":
    main()
