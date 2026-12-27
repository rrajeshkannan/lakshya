"""Consistent completion messages and a transient annual CLI outcome journal."""
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
import sys
import traceback

from core.persistence import write_text_atomic


@dataclass
class _CliSession:
    root: Path
    runner: str
    reported: bool = False


# Only CLI invocations journal outcomes. Programmatic callers retain the
# existing print/exception behavior, and each invocation has its own context.
_session: ContextVar[_CliSession | None] = ContextVar("operator_cli_session", default=None)


def display_path(path: Path, root: Path) -> str:
    path = path.resolve()
    return str(path.relative_to(root.resolve())) if path.is_relative_to(root.resolve()) else str(path)


def _append_outcome(session: _CliSession, message: str) -> None:
    path = session.root / "output" / "annual_run.log"
    timestamp = datetime.now().astimezone().isoformat(sep=" ", timespec="seconds")
    separator = "=" * 68
    # Write the complete summary together; the runbook requires one operator.
    # Never log raw command arguments, passwords, or the verbose terminal stream.
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8", errors="backslashreplace") as handle:
            handle.write(f"{separator}\nRunner: {session.runner}\nRecorded: {timestamp}\n"
                         f"{separator}\n{message}\n\n")
    except OSError as exc:
        # An informational log must not turn an already-completed financial
        # operation into a failed one, which could prompt an unsafe retry.
        print(f"WARNING: Could not append {path}: {exc}. Save the terminal outcome.",
              file=sys.stderr)


def outcome(accomplished: str, *, attention: list[str], inspect: list[str],
            next_step: str, file=None) -> None:
    lines = [f"Accomplished: {accomplished}", "Attention:"]
    lines.extend(f"  {item}" for item in attention or ["No outstanding checks reported by this operation."])
    lines.append("Inspect:")
    lines.extend(f"  {item}" for item in inspect)
    lines.append(f"Next: {next_step}")
    message = "\n".join(lines)
    print(f"\n{message}", file=file)
    session = _session.get()
    if session is not None:
        session.reported = True
        _append_outcome(session, message)


def _diagnostic(session: _CliSession) -> list[str]:
    """Retain exception details separately, without masking the original error."""
    path = session.root / "output" / ".runtime" / f"{session.runner}_error.log"
    try:
        write_text_atomic(path, traceback.format_exc())
    except OSError as exc:
        print(f"WARNING: Could not write diagnostic {path}: {exc}", file=sys.stderr)
        return ["Diagnostic unavailable; inspect the terminal error."]
    return [display_path(path, session.root) + " — diagnostic details"]


def run_cli(entry, *, root: Path, runner: str, next_step: str) -> None:
    """Journal completed CLI outcomes and controlled stops; preserve exit status."""
    session = _CliSession(root, runner)
    token = _session.set(session)
    try:
        entry()
    except (ValueError, FileNotFoundError, FileExistsError) as exc:
        outcome("Stopped; operation did not complete.", attention=[str(exc)],
                inspect=_diagnostic(session), next_step=next_step, file=sys.stderr)
        raise SystemExit(1) from None
    except SystemExit as exc:
        # --help is not an operation. An isolated investment check may already
        # have reported a non-compliant result before its intentional exit.
        if exc.code not in (None, 0) and not session.reported:
            detail = exc.code if isinstance(exc.code, str) else f"Command exited with status {exc.code}."
            outcome("Stopped before a normal outcome.", attention=[detail],
                    inspect=["Check the command syntax (--help) and the terminal error."],
                    next_step=next_step, file=sys.stderr)
        raise
    except KeyboardInterrupt:
        outcome("Interrupted; operation did not report completion.",
                attention=["Operator interruption; check persisted state before retrying."],
                inspect=["Annual runbook — recovery guidance."],
                next_step=next_step, file=sys.stderr)
        raise
    except Exception as exc:
        # Keep unexpected bugs visible, including their original traceback.
        outcome("Stopped; unexpected error.", attention=[f"{type(exc).__name__}: {exc}"],
                inspect=_diagnostic(session), next_step=next_step, file=sys.stderr)
        raise
    finally:
        _session.reset(token)
