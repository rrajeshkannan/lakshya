"""Human-in-the-loop Purpose Staging review gate."""

from __future__ import annotations

import argparse
import shlex
from datetime import date
from pathlib import Path

from core.operator_output import display_path, outcome, run_cli
from core.hashing import sha256_file
from core.persistence import atomic_path
from lfs.purpose_staging.review_surface import APPROVED_REVIEW_FILENAME, refresh_review_surface, write_review_delta
from lfs.purpose_staging.staging import (
    DATA_DIR, EPSILON, _directory, _read_csv, _state, _validate_review_sources,
    commit_staging, initialize_staging, run_turn,
)
from lfs.purpose_staging.staging_history import (
    PENDING_INPUT, load_snapshot, restore_missing_review_files, snapshot_current_staging,
    snapshot_path, validate_working_snapshot, write_turn_template,
)


def _publish_review(as_of: str, data_dir: Path, *, show_summary: bool = True) -> None:
    directory = _directory(data_dir, as_of)
    state = _state(directory)
    if state.get("status") != "STAGING":
        raise ValueError("Staging workspace is already committed.")
    turn = int(state["turn"])
    snapshot = snapshot_path(directory, turn)
    latest = directory / "purpose_review_latest.csv"
    delta = directory / "purpose_review_delta_latest.csv"
    template = directory / "simulation_input_latest.csv"
    pending = directory / PENDING_INPUT

    if not snapshot.exists():
        previous = None
        if turn:
            if not snapshot_path(directory, turn - 1).is_file():
                raise ValueError("Previous review snapshot is missing; cannot reconstruct a turn comparison.")
            previous = load_snapshot(directory, turn - 1)["tables"]["purpose_review"]["rows"]
            if not pending.is_file() or sha256_file(pending) != state.get("last_turn_input_sha256"):
                raise ValueError("Completed turn input is missing or differs from its recorded hash.")
        # The review is a projection: do not round or rewrite staged balances.
        refresh_review_surface(as_of, data_dir=data_dir, normalize_staged=False)
        write_review_delta(latest, delta, previous=previous)
        write_turn_template(directory)
        # The snapshot is the review completion boundary. Keep captured input
        # until publication succeeds, so review can retry without replaying turn.
        snapshot_current_staging(directory, turn_input=pending if turn else None)
    else:
        history = load_snapshot(directory, turn)
        validate_working_snapshot(directory, history, state)
        restore_missing_review_files(directory, history)
        if not template.is_file():
            write_turn_template(directory)

    if turn and pending.is_file() and sha256_file(pending) == state.get("last_turn_input_sha256"):
        pending.unlink()  # Exact input is now part of the immutable JSON.

    if not show_summary:
        return

    root = data_dir.parent
    print(f"Working revision: {turn}")
    print(f"Capital pool: {float(state['pool_capital']):.2f}")
    print(f"Monthly SIP pool: {float(state['pool_monthly_sip']):.2f}")
    print(f"Additional lump-sum commitment: {float(state['additional_capital']):.2f}")
    print(f"Additional monthly SIP commitment: {float(state['additional_monthly_sip']):.2f}")
    review_rows = load_snapshot(directory, turn)["tables"]["purpose_review"]["rows"]
    attention = _review_attention(review_rows, "achievability_status")
    balances_remain = any(abs(float(state[key])) > EPSILON for key in ("pool_capital", "pool_monthly_sip"))
    unfunded = any(row["achievability_status"] == "unfunded" for row in review_rows)
    if balances_remain:
        attention.append("Common pools must be fully allocated before committing.")
    if unfunded:
        attention.append("Fund every positive finite target before committing.")
    next_input = display_path(template, root)
    next_step = (f"Edit the next-turn input, then run:\n  python -m lfs.review_runner turn "
                 f"--as-of {as_of} --input {shlex.quote(next_input)}")
    if not balances_remain and not unfunded:
        next_step += (f"\n  Or, if the family approves this review, run:\n  python -m lfs.review_runner commit "
                      f"--as-of {as_of}")
    outcome(f"Purpose review revision {turn} ready at {as_of}; no funding changes committed.",
            attention=attention, inspect=[f"Review: {display_path(latest, root)}",
                f"Change since previous turn: {display_path(delta, root)}",
                f"Next turn input: {next_input}", f"Immutable snapshot: {display_path(snapshot, root)}"],
            next_step=next_step)


def _review_attention(rows, status_field):
    return [f"{row['purpose']}: {row[status_field]}" for row in rows
            if row[status_field] in {"unfunded", "beyond_observed_terrain", "insufficient_evidence"}]


def main(argv: list[str] | None = None, *, data_dir: Path = DATA_DIR) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    init = sub.add_parser("init")
    init.add_argument("--as-of", required=True)
    turn = sub.add_parser("turn")
    turn.add_argument("--as-of", required=True)
    turn.add_argument("--input", required=True, type=Path)
    turn.add_argument("--additional-capital", help="Revised total additional lump sum; omit to retain, 0 to revoke from released pool.")
    turn.add_argument("--additional-monthly-sip", help="Revised total additional monthly SIP; omit to retain, 0 to revoke from released pool.")
    review = sub.add_parser("review", help="Inspect or recover the completed review without applying another turn.")
    review.add_argument("--as-of", required=True)
    commit = sub.add_parser("commit")
    commit.add_argument("--as-of", required=True)
    args = parser.parse_args(argv)
    date.fromisoformat(args.as_of)
    directory = _directory(data_dir, args.as_of)
    if args.command == "init":
        if directory.exists():
            raise FileExistsError(f"Review workspace already exists: {directory}; use review to resume, not init.")
        initialize_staging(args.as_of, data_dir=data_dir)
        _publish_review(args.as_of, data_dir)
    elif args.command == "turn":
        state = _state(directory)
        if state.get("status") != "STAGING":
            raise ValueError("Staging workspace is already committed.")
        current_turn = int(state["turn"])
        if not snapshot_path(directory, current_turn).is_file():
            raise ValueError("Complete the previous review using review before applying another turn.")
        validate_working_snapshot(directory, load_snapshot(directory, current_turn), state)
        captured = directory / PENDING_INPUT
        with atomic_path(captured) as temporary:
            temporary.write_bytes(args.input.read_bytes())
        run_turn(args.as_of, captured, data_dir=data_dir,
                 additional_capital=args.additional_capital,
                 additional_monthly_sip=args.additional_monthly_sip)
        _publish_review(args.as_of, data_dir)
    elif args.command == "review":
        _validate_review_sources(data_dir, _state(directory), args.as_of)
        _publish_review(args.as_of, data_dir)
    else:
        _publish_review(args.as_of, data_dir, show_summary=False)
        intent = commit_staging(args.as_of, data_dir=data_dir)
        report = data_dir / "lfs" / APPROVED_REVIEW_FILENAME
        outcome(f"Purpose Staging committed for {args.as_of}.",
                attention=_review_attention(_read_csv(report), "achievability_approved"),
                inspect=[display_path(report, data_dir.parent) + " — approved before/after review",
                         display_path(intent, data_dir.parent) + " — approved Purpose intent",
                         display_path(data_dir / "lfs" / "reviewed_capital.json", data_dir.parent) + " — exact TARGET"],
                next_step=f"Generate proposals (not trades):\n  python -m lts.runner --as-of {args.as_of}")


if __name__ == "__main__":
    run_cli(main, root=DATA_DIR.parent, runner="purpose_staging",
            next_step="Resolve the issue using Steps 4–5 or the interruption guidance; no LTS until committed.")
