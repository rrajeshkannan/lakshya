"""Human-in-the-loop Purpose Staging review gate."""

from __future__ import annotations

import argparse
import json
from datetime import date
from pathlib import Path

from core.hashing import sha256_file
from lfs.purpose_staging.review_surface import refresh_review_surface, write_review_delta
from lfs.purpose_staging.staging import DATA_DIR, _validate_review_sources, commit_staging, initialize_staging, run_turn
from lfs.purpose_staging.staging_history import snapshot_current_staging, write_turn_template


def _directory(data_dir: Path, as_of: str) -> Path:
    date.fromisoformat(as_of)
    return data_dir.parent / "output" / "purpose_staging" / as_of


def _state(directory: Path) -> dict:
    return json.loads((directory / "staging_state.json").read_text(encoding="utf-8"))


def _snapshot_path(directory: Path, turn: int) -> Path:
    return directory / "simulations" / f"turn_{turn:03d}"


def _input_path(directory: Path, turn: int) -> Path:
    return directory / "turn_inputs" / f"turn_{turn:03d}.csv"


def _publish_review(as_of: str, data_dir: Path) -> None:
    directory = _directory(data_dir, as_of)
    state = _state(directory)
    if state.get("status") != "STAGING":
        raise ValueError("Staging workspace is already committed.")
    turn = int(state["turn"])
    snapshot = _snapshot_path(directory, turn)
    latest = directory / "purpose_review_latest.csv"
    delta = directory / "purpose_review_delta_latest.csv"
    template = directory / "simulation_input_latest.csv"

    if not snapshot.exists():
        previous = _snapshot_path(directory, turn - 1) / "purpose_review.csv" if turn else None
        if previous is not None and not previous.is_file():
            raise ValueError("Previous review snapshot is missing; cannot reconstruct a turn comparison.")
        captured = _input_path(directory, turn) if turn else None
        if captured is not None and (
            not captured.is_file() or sha256_file(captured) != state.get("last_turn_input_sha256")
        ):
            raise ValueError("Completed turn input is missing or differs from its recorded hash.")
        # The review is a projection: do not round or rewrite staged balances.
        refresh_review_surface(as_of, data_dir=data_dir, normalize_staged=False)
        write_review_delta(latest, delta, previous=previous)
        write_turn_template(directory)
        # Publish the immutable snapshot last. A failed presentation can be
        # retried with review, without replaying the financial turn.
        snapshot_current_staging(directory, turn_input=captured)
    else:
        # Recover deleted presentation files from immutable history. Never
        # overwrite a reviewer's edited next-turn template on a review retry.
        for destination, source in (
            (latest, snapshot / "purpose_review.csv"),
            (delta, snapshot / "purpose_review_delta.csv"),
        ):
            if not destination.is_file():
                destination.write_bytes(source.read_bytes())
        if not template.is_file():
            write_turn_template(directory)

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
        if not _snapshot_path(directory, int(state["turn"])).is_dir():
            raise ValueError("Complete the previous review using review before applying another turn.")
        captured = _input_path(directory, int(state["turn"]) + 1)
        captured.parent.mkdir(parents=True, exist_ok=True)
        captured.write_bytes(args.input.read_bytes())
        run_turn(args.as_of, captured, data_dir=data_dir,
                 additional_capital=args.additional_capital,
                 additional_monthly_sip=args.additional_monthly_sip)
        _publish_review(args.as_of, data_dir)
    elif args.command == "review":
        _validate_review_sources(data_dir, _state(directory), args.as_of)
        _publish_review(args.as_of, data_dir)
    else:
        _publish_review(args.as_of, data_dir)
        print(commit_staging(args.as_of, data_dir=data_dir))


if __name__ == "__main__":
    main()
