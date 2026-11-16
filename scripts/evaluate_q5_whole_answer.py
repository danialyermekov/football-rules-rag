"""Prepare the Q5 selection; paid execution is not implemented yet.

Run from the repository root with ``uv run --no-sync python
scripts/evaluate_q5_whole_answer.py --prepare-only``. The Q1 source artifacts
must be restored before this command can verify or publish a selection.
"""

import argparse
import hashlib
import json
from pathlib import Path

SEED = "q5-seed-20261101:"
EXCLUDED = {"FR005", "FR009", "FR019", "FR065", "FR094", "FR095"}
PROTOCOL = Path("docs/evaluation-q5-protocol.md")
SCRIPT = Path("scripts/evaluate_q5_whole_answer.py")


def rank(value):
    return hashlib.sha256((SEED + value).encode("utf-8")).hexdigest()


def select(rows):
    by_scenario = {}
    for row in rows:
        scenario = row["scenario_id"]
        if scenario not in EXCLUDED:
            by_scenario.setdefault(scenario, []).append(row)
    scenarios = sorted(by_scenario, key=lambda value: (rank(value), value))[:8]
    if len(scenarios) != 8:
        raise ValueError("Q1 selection has fewer than eight eligible scenarios")
    return [
        min(
            by_scenario[scenario],
            key=lambda row: (rank(row["fingerprint"]), row["fingerprint"]),
        )
        for scenario in scenarios
    ]


def prepare():
    # Reuse Q4's verification of every source hash, audit artifact, occurrence,
    # frozen answer, and original content fingerprint before displaying selection.
    import evaluate_q4_integrity as q4
    import mlflow

    from football_rules.tracking import configure_tracking

    q4.FOLDER.mkdir(parents=True, exist_ok=True)
    configure_tracking()
    paths, snapshots, _, _ = q4.frozen_source(mlflow.MlflowClient())
    review = q4.read(q4.Q1_REVIEW)
    chosen = select(review["selection"]["records"])
    for row in chosen:
        snapshot = snapshots.get(row["fingerprint"])
        q4.require(
            snapshot is not None
            and snapshot["audit_id"] == row["audit_id"]
            and snapshot["scenario_id"] == row["scenario_id"],
            "Selected Q1 snapshot does not match verified source",
        )
    paths.update({"protocol": PROTOCOL, "script": SCRIPT})
    hashes = {name: q4.sha(path) for name, path in paths.items()}
    selection = [
        {key: row[key] for key in ("audit_id", "scenario_id", "fingerprint")}
        for row in chosen
    ]
    manifest = {
        "source_run": q4.SOURCE,
        "seed": SEED,
        "selection": selection,
        "source_and_code_sha256": hashes,
    }
    manifest["fingerprint"] = q4.digest(manifest)
    print(json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--prepare-only", action="store_true")
    modes.add_argument("--smoke", action="store_true")
    modes.add_argument("--full", action="store_true")
    args = parser.parse_args()
    if not args.prepare_only:
        parser.error(
            "Paid evaluation is not implemented; judge integration and safety checks are pending"
        )
    prepare()


if __name__ == "__main__":
    main()
