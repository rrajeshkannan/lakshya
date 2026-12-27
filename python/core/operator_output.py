"""Consistent, human-readable completion messages for annual CLI operations."""
from pathlib import Path
import sys
import traceback

from core.persistence import write_text_atomic


def display_path(path: Path, root: Path) -> str:
    path = path.resolve()
    return str(path.relative_to(root.resolve())) if path.is_relative_to(root.resolve()) else str(path)


def outcome(accomplished: str, *, attention: list[str], inspect: list[str],
            next_step: str, file=None) -> None:
    print(f"\nAccomplished: {accomplished}", file=file)
    print("Attention:", file=file)
    for item in attention or ["No outstanding checks reported by this operation."]:
        print(f"  {item}", file=file)
    print("Inspect:", file=file)
    for item in inspect:
        print(f"  {item}", file=file)
    print(f"Next: {next_step}", file=file)


def run_cli(entry, *, root: Path, runner: str, next_step: str) -> None:
    """Report expected input/state errors without hiding unexpected bugs."""
    try:
        entry()
    except (ValueError, FileNotFoundError, FileExistsError) as exc:
        diagnostic = root / "output" / ".runtime" / f"{runner}_error.log"
        write_text_atomic(diagnostic, traceback.format_exc())
        outcome("Stopped; operation did not complete.", attention=[str(exc)],
                inspect=[display_path(diagnostic, root) + " — diagnostic details"],
                next_step=next_step, file=sys.stderr)
        raise SystemExit(1) from None
