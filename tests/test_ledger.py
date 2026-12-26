import json
from pathlib import Path

import pytest

from tradeverdict import DataRegister, RunLog
from tradeverdict.cli import main

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"


# ---------------------------------------------------------------- register

def test_first_open_is_within_a_limit_of_one(tmp_path):
    reg = DataRegister(tmp_path / "reg.jsonl")
    reg.declare("oos-2024", max_opens=1)
    st = reg.record_open("oos-2024", note="first look")
    assert st.opens == 1 and not st.over_limit
    assert "opened once" in st.describe()


def test_second_open_goes_over_the_limit(tmp_path):
    reg = DataRegister(tmp_path / "reg.jsonl")
    reg.declare("oos-2024", max_opens=1)
    reg.record_open("oos-2024")
    st = reg.record_open("oos-2024")
    assert st.opens == 2 and st.over_limit
    assert "OVER LIMIT" in st.describe()


def test_undeclared_slice_is_counted_without_a_limit(tmp_path):
    reg = DataRegister(tmp_path / "reg.jsonl")
    for _ in range(3):
        st = reg.record_open("adhoc")
    assert st.opens == 3 and st.max_opens is None and not st.over_limit


def test_limit_cannot_be_raised_by_declaring_again(tmp_path):
    reg = DataRegister(tmp_path / "reg.jsonl")
    reg.declare("oos", max_opens=1)
    with pytest.raises(ValueError):
        reg.declare("oos", max_opens=10)


def test_changed_file_is_flagged(tmp_path):
    data = tmp_path / "slice.csv"
    data.write_text("a,b\n1,2\n")
    reg = DataRegister(tmp_path / "reg.jsonl")
    reg.record_open("s", file=data)
    data.write_text("a,b\n1,3\n")
    st = reg.record_open("s", file=data)
    assert st.data_changed
    assert "changed" in st.describe()


def test_register_is_append_only_text(tmp_path):
    path = tmp_path / "reg.jsonl"
    reg = DataRegister(path)
    reg.declare("s", max_opens=2)
    reg.record_open("s")
    lines = path.read_text().splitlines()
    assert [json.loads(x)["event"] for x in lines] == ["declare", "open"]


def test_bad_declare_inputs(tmp_path):
    reg = DataRegister(tmp_path / "reg.jsonl")
    with pytest.raises(ValueError):
        reg.declare(" ")
    with pytest.raises(ValueError):
        reg.declare("x", max_opens=0)


# ---------------------------------------------------------------- run log

def test_runs_are_numbered_and_chained(tmp_path):
    log = RunLog(tmp_path / "runs")
    a = log.append("FAIL", {"pf": 0.9}, label="variant 1")
    b = log.append("PASS", {"pf": 1.3}, label="variant 2")
    assert (a.seq, b.seq) == (1, 2)
    assert b.prev_hash == a.hash
    assert log.verify() == []
    assert log.summary() == {"FAIL": 1, "PASS": 1}


def test_deleted_failure_is_detected(tmp_path):
    log = RunLog(tmp_path / "runs")
    first = log.append("FAIL", {})
    log.append("FAIL", {})
    log.append("PASS", {})
    first.path.unlink()
    problems = log.verify()
    assert any("missing" in p for p in problems)
    assert any("does not follow" in p for p in problems)


def test_deleting_a_middle_run_is_detected(tmp_path):
    log = RunLog(tmp_path / "runs")
    log.append("FAIL", {})
    middle = log.append("FAIL", {})
    log.append("PASS", {})
    middle.path.unlink()
    assert log.verify()


def test_edited_verdict_is_detected(tmp_path):
    log = RunLog(tmp_path / "runs")
    rec = log.append("FAIL", {"pf": 0.9})
    raw = json.loads(rec.path.read_text())
    raw["verdict"] = "PASS"
    rec.path.write_text(json.dumps(raw))
    assert any("changed" in p for p in log.verify())


def test_existing_record_is_never_overwritten(tmp_path, monkeypatch):
    log = RunLog(tmp_path / "runs")
    first = log.append("FAIL", {})
    second = log.append("FAIL", {})
    before = second.path.read_text()
    # Simulate a second process that has not seen run 2 yet.
    monkeypatch.setattr(log, "_files", lambda: [first.path])
    with pytest.raises(FileExistsError):
        log.append("PASS", {})
    assert second.path.read_text() == before


def test_empty_verdict_rejected(tmp_path):
    with pytest.raises(ValueError):
        RunLog(tmp_path / "runs").append("", {})


# ---------------------------------------------------------------- CLI

def _costs_args(tmp_path, *extra):
    return ["costs", str(EXAMPLES / "demo_trades.csv"), "--spec", str(EXAMPLES / "demo_spec.yaml"),
            "--register", str(tmp_path / "reg.jsonl"), *extra]


def test_cli_logs_a_failed_run_and_the_holdout_open(tmp_path, capsys):
    runs = tmp_path / "runs"
    code = main(_costs_args(tmp_path, "--min-pf", "1.2", "--holdout", "demo-oos",
                            "--log-runs", str(runs), "--label", "demo"))
    assert code == 1
    out = capsys.readouterr().out
    assert "demo-oos: opened once" in out
    assert "run 1 logged" in out
    rec = RunLog(runs).records()[0]
    assert rec.verdict == "FAIL" and rec.label == "demo"
    assert rec.data["results"][0]["cost_multiplier"] == 1.0
    assert len(rec.data["trades_sha256"]) == 64


def test_cli_second_holdout_open_warns(tmp_path, capsys):
    assert main(["data", "--register", str(tmp_path / "reg.jsonl"), "declare", "demo-oos"]) == 0
    main(_costs_args(tmp_path, "--holdout", "demo-oos"))
    capsys.readouterr()
    main(_costs_args(tmp_path, "--holdout", "demo-oos"))
    out = capsys.readouterr().out
    assert "opened 2 times" in out and "OVER LIMIT" in out
    assert "cannot count as out-of-sample" in out


def test_cli_data_status_and_runs_commands(tmp_path, capsys):
    reg = str(tmp_path / "reg.jsonl")
    assert main(["data", "--register", reg, "status"]) == 0
    assert main(["data", "--register", reg, "declare", "s", "--max-opens", "2"]) == 0
    assert main(["data", "--register", reg, "open", "s"]) == 0
    assert main(["data", "--register", reg, "open", "s"]) == 0
    assert main(["data", "--register", reg, "open", "s"]) == 1
    assert main(["data", "--register", reg, "status"]) == 1

    runs = tmp_path / "runs"
    main(_costs_args(tmp_path, "--log-runs", str(runs)))
    main(_costs_args(tmp_path, "--log-runs", str(runs), "--min-pf", "1.0"))
    capsys.readouterr()
    assert main(["runs", "list", str(runs)]) == 0
    assert "total 2" in capsys.readouterr().out
    assert main(["runs", "verify", str(runs)]) == 0
    (runs / "000001.json").unlink()
    assert main(["runs", "verify", str(runs)]) == 1
