"""Runner output should summarize progress and decisions, not mirror artifacts."""
from test_annual_lifecycle import AS_OF, HEADER, cli, formation, payload, rows, seed


def assert_outcome(output):
    for marker in ("Accomplished:", "Attention:", "Inspect:", "Next:"):
        assert marker in output


def test_annual_terminal_output_retains_operator_signals(tmp_path):
    root = tmp_path / "operator_output"
    seed(root)
    log = root / "output/annual_run.log"
    initial = log.read_text()
    assert "Runner: lps" in initial
    assert "LPS observation completed" in initial

    output = formation(root)
    assert_outcome(output)
    assert "Whole-family FINAL published" in output
    for marker in ("Fund scope:", "Inputs ready:", "[TEAM]", "[COMPOSITION]",
                   "[GLOBAL]", "[MISSION]", "MISSION evidence complete",
                   "FINAL Education: winner=", "FINAL Retirement: winner=",
                   "data/lfs/purpose_summaries.csv", "data/lfs/manifest.json"):
        assert marker in output
    assert "NAV 1/2:" not in output
    assert "wrote output/" not in output
    assert "final_Education_axes.csv" not in output
    assert "RESUME DONE" not in output
    assert "[TRAJECTORY]" not in output
    detail = (root / "output/.runtime/formation_pipeline.log").read_text()
    assert "NAV_READY isin=X" in detail
    assert "CHECKPOINT_WRITTEN path=output/stages/" in detail
    assert (root / "output/goals/Education/final_Education_axes.csv").is_file()

    output = cli(root, "lfs.review_runner", "init", "--as-of", AS_OF)
    assert_outcome(output)
    assert "Working revision: 0" in output
    assert "Capital pool:" in output
    assert "Monthly SIP pool:" in output
    assert "Next turn input:" in output

    turn = root / "turn.csv"
    turn.write_text(HEADER + "Education,8000,50,,\n")
    output = cli(root, "lfs.review_runner", "turn", "--as-of", AS_OF, "--input", turn)
    assert "Capital pool: 2000.0" in output
    assert_outcome(output)
    assert "Common pools must be fully allocated" in output
    failed = cli(root, "lfs.review_runner", "commit", "--as-of", AS_OF,
                 error="common-pool balances remain")
    assert_outcome(failed)
    assert "Traceback" not in failed
    assert "Traceback" in (root / "output/.runtime/purpose_staging_error.log").read_text()
    turn.write_text(HEADER + "Retirement,,,100,100\n")
    cli(root, "lfs.review_runner", "turn", "--as-of", AS_OF, "--input", turn,
        "--additional-capital", "2000", "--additional-monthly-sip", "100")
    output = cli(root, "lfs.review_runner", "commit", "--as-of", AS_OF)
    assert_outcome(output)
    assert "approved_purpose_review.csv" in output
    assert f"Purpose Staging committed for {AS_OF}" in output
    assert "reviewed_capital.json" in output
    assert "Next turn input:" not in output
    assert payload(root / "data/lfs/reviewed_capital.json")["status"] == "COMMITTED"

    output = cli(root, "lts.runner", "--as-of", AS_OF)
    assert_outcome(output)
    for marker in ("Current portfolio:", "Retain:", "Gross redemption:", "Additional lump sum:",
                   "Total monthly SIP:", "Approved target capital:"):
        assert marker in output
    playbook = rows(root / "data/lts/execution_playbook.csv")
    assert len(playbook) > 1
    assert output.count("HOLDING Appanna | Y1 | Y |") == 1
    assert "100.000 units | 100.000000% of the folio" in output
    assert f"Redemption orders: {len(playbook)}" in output
    assert "ORD-001 |" not in output
    assert "LTS runner topology" not in output
    assert "STCG and ELSS tax-lock inspection" not in output
    for marker in ("Lot locks applied: True", "Purchase preflight:",
                   "Proposals are not execution approvals",
                   "execution_playbook.csv", "tax_preflight_report.txt",
                   "TOTAL CONDITIONAL EQUITY TAX ESTIMATE", "LTS review manifest SHA-256:"):
        assert marker in output
    assert (root / "data/lts/tax_preflight_report.txt").is_file()

    journal = log.read_text()
    assert journal.startswith(initial)
    outcomes = [
        "Whole-family FINAL published",
        "Purpose review revision 0 ready",
        "Purpose review revision 1 ready",
        "Stopped; operation did not complete.",
        "Purpose review revision 2 ready",
        f"Purpose Staging committed for {AS_OF}",
        "Transition proposal generated",
    ]
    offsets = [journal.index(marker) for marker in outcomes]
    assert offsets == sorted(offsets)
    assert "Common pools must be fully allocated" in journal
    assert "common-pool balances remain" in journal
    assert "output/.runtime/purpose_staging_error.log" in journal
    assert output[output.index("Accomplished:"):].strip() in journal
    assert journal.count("Runner: purpose_staging") == 5
    assert "[TEAM]" not in journal
    assert "TOTAL CONDITIONAL EQUITY TAX ESTIMATE" not in journal
    assert "Traceback" not in journal
    assert not (root / "data/annual_run.log").exists()


def test_empty_redemption_summary_is_explicit():
    from lts.execution_playbook import format_redemption_summary

    assert format_redemption_summary([]) == (
        "No unit-based redemption orders.\nRedemption orders: 0"
    )

