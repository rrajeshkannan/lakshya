"""The annual journal mirrors CLI outcomes without affecting runner results."""
import io
import re

import pytest

from core.operator_output import outcome, run_cli


def _summary(message="Completed.", file=None):
    outcome(message, attention=["Review this."], inspect=["data/example.csv"],
            next_step="Continue.\n  python -m example", file=file)


def _run(root, entry, runner="lfs"):
    run_cli(entry, root=root, runner=runner, next_step="Resolve the issue before retrying.")


def test_journal_appends_exact_summaries_including_stderr(tmp_path, capsys):
    log = tmp_path / "output/annual_run.log"
    _run(tmp_path, lambda: _summary("Formation complete."))
    shown = capsys.readouterr().out.strip()
    first = log.read_text()
    assert shown in first
    assert "Runner: lfs" in first
    assert re.search(r"Recorded: \d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}[+-]\d{2}:\d{2}", first)

    # The isolated purchase-check CLI writes machine JSON to stdout and its
    # human-facing four-section summary to stderr, with a nonzero exit on review.
    def check():
        print('{"status": "UNKNOWN_RULE"}')
        import sys
        _summary("Purchase needs review.", file=sys.stderr)
        raise SystemExit(1)

    with pytest.raises(SystemExit) as caught:
        _run(tmp_path, check, runner="lts")
    assert caught.value.code == 1
    printed = capsys.readouterr()
    assert printed.out == '{"status": "UNKNOWN_RULE"}\n'
    journal = log.read_text()
    assert journal.startswith(first)
    assert printed.err.strip() in journal
    assert journal.count("Accomplished:") == 2
    assert "Runner: lts" in journal
    assert '{"status":' not in journal
    assert not (tmp_path / "data").exists()


def test_expected_failure_is_recorded_and_keeps_diagnostic(tmp_path, capsys):
    def invalid():
        raise ValueError("Missing inputs.")

    with pytest.raises(SystemExit) as caught:
        _run(tmp_path, invalid, runner="purpose_staging")
    assert caught.value.code == 1
    shown = capsys.readouterr().err
    journal = (tmp_path / "output/annual_run.log").read_text()
    assert shown.strip() in journal
    assert "Missing inputs." in journal
    assert "Traceback" not in journal
    assert "output/.runtime/purpose_staging_error.log" in journal
    assert "ValueError: Missing inputs." in (
        tmp_path / "output/.runtime/purpose_staging_error.log").read_text()


def test_nonzero_exit_without_outcome_is_recorded_but_help_is_not(tmp_path, capsys):
    def exit_with(code):
        def entry():
            raise SystemExit(code)
        return entry

    log = tmp_path / "output/annual_run.log"
    with pytest.raises(SystemExit) as caught:
        _run(tmp_path, exit_with(0))
    assert caught.value.code == 0
    assert not log.exists()
    with pytest.raises(SystemExit) as caught:
        _run(tmp_path, exit_with(2), runner="cas_import")
    assert caught.value.code == 2
    assert "Command exited with status 2." in log.read_text()
    assert "Runner: cas_import" in log.read_text()


def test_unexpected_exception_and_interrupt_retain_original_behavior(tmp_path):
    def crash():
        raise RuntimeError("Unexpected fault.")

    def interrupt():
        raise KeyboardInterrupt()

    with pytest.raises(RuntimeError, match="Unexpected fault"):
        _run(tmp_path, crash)
    log = tmp_path / "output/annual_run.log"
    before = log.read_text()
    assert "RuntimeError: Unexpected fault." in before
    assert "Traceback" not in before
    assert "RuntimeError: Unexpected fault." in (
        tmp_path / "output/.runtime/lfs_error.log").read_text()
    with pytest.raises(KeyboardInterrupt):
        _run(tmp_path, interrupt)
    assert log.read_text().startswith(before)
    assert "Interrupted; operation did not report completion." in log.read_text()


def test_failed_journal_write_warns_without_changing_outcome(tmp_path, capsys):
    # A file at the parent path makes log creation impossible.
    (tmp_path / "output").write_text("not a directory")
    _run(tmp_path, _summary)
    captured = capsys.readouterr()
    assert "Accomplished: Completed." in captured.out
    assert "WARNING: Could not append" in captured.err
    assert "annual_run.log" in captured.err


def test_programmatic_outcome_does_not_write_or_reuse_previous_cli_context(tmp_path):
    _run(tmp_path, _summary)
    log = tmp_path / "output/annual_run.log"
    original = log.read_bytes()
    stream = io.StringIO()
    _summary("Programmatic call.", file=stream)
    assert "Programmatic call." in stream.getvalue()
    assert log.read_bytes() == original
