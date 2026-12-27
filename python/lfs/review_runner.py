"""Human-in-the-loop Purpose Staging review gate."""

from __future__ import annotations

import argparse
from datetime import date
from pathlib import Path

from core.hashing import sha256_file
from core.persistence import atomic_path
from lfs.purpose_staging.review_surface import refresh_review_surface, write_review_delta
from lfs.purpose_staging.staging import (
    DATA_DIR, _directory, _state, _validate_review_sources,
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

    print(f"Working revision: {turn}")
    print(f"Capital pool: {state['pool_capital']}")
    print(f"Monthly SIP pool: {state['pool_monthly_sip']}")
    print(f"Additional lump-sum commitment: {state['additional_capital']}")
    print(f"Additional monthly SIP commitment: {state['additional_monthly_sip']}")
    print(f"Review: {latest}")
    print(f"Change since previous turn: {delta}")
    print(f"Next turn input: {template}")
    print(f"Immutable snapshot: {snapshot}")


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
        print(f"Purpose Staging committed for {args.as_of}.")
        print(f"Approved Purpose intent: {intent}")
        print(f"Reviewed TARGET: {data_dir / 'lfs' / 'reviewed_capital.json'}")


if __name__ == "__main__":
    main()
