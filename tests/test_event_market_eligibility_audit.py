from scripts.audit_event_market_eligibility import build_report, main
from predictivewinning.independent_event_model import write_model_artifact


def test_audit_separates_model_gate_from_live_selection_qualification():
    report = build_report({
        "version": "test-v1",
        "competitions": {"AAA_1_league": {}, "BBB_1_league": {}},
        "market_gates": {
            "AAA_1_league": {
                "first_half_goals_over_0_5": {
                    "passed": True, "test_matches": 60, "calibration_matches": 40,
                    "brier": 0.18, "baseline_brier": 0.19,
                    "log_loss": 0.52, "baseline_log_loss": 0.53,
                    "ece": 0.03, "data_age_days": 10,
                    "latest_label_date": "2026-11-27", "reasons": [],
                }
            },
            "BBB_1_league": {
                "corners_over_9_5": {
                    "passed": False, "reasons": ["insufficient sample"]
                }
            }
        }
    })
    assert report["competitions_with_at_least_one_passing_market"] == ["AAA_1_league"]
    assert report["market_gate_counts"]["first_half_goals_over_0_5"] == {
        "evaluated": 1, "passed": 1
    }
    assert report["selection_status"] == "research_gate_pass_only_live_odds_required"
    assert report["booking_code"] is None
    assert report["wager_placed"] is False


def test_audit_reports_the_unchanged_2_80_to_3_60_odds_band():
    report = build_report({"version": "test-v1", "competitions": {}, "market_gates": {}})
    requirements = report["selection_requirements"]
    assert "2.80 and 3.60 inclusive" in requirements[1]
    assert "5.00" not in requirements[1]


def test_cli_audit_reads_the_compact_gzip_base64_model_artifact(tmp_path, monkeypatch):
    model = {
        "version": "compact-test-v1",
        "competitions": {"AAA_1_league": {}},
        "market_gates": {},
    }
    model_path = tmp_path / "independent-event-model.json.gz.b64"
    output_path = tmp_path / "eligibility-audit.json"
    write_model_artifact(model_path, model)
    monkeypatch.setattr("sys.argv", [
        "audit_event_market_eligibility",
        "--input", str(model_path),
        "--output", str(output_path),
    ])
    main()
    import json
    report = json.loads(output_path.read_text(encoding="utf-8"))
    assert report["model_version"] == "compact-test-v1"
    assert report["competition_count_in_model"] == 1
