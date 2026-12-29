import subprocess
import sys
from pathlib import Path

RUN = Path(__file__).resolve().parents[2] / "eval" / "run.py"


def run(folder):
    return subprocess.run(
        [sys.executable, str(RUN), "--data", str(folder)],
        capture_output=True, text=True, timeout=30,
    )


def test_no_data_is_not_an_error_and_claims_nothing(tmp_path):
    result = run(tmp_path / "missing")
    assert result.returncode == 0
    assert "No evaluation data yet" in result.stdout


def test_data_without_an_evaluation_fails_instead_of_passing_silently(tmp_path):
    (tmp_path / "held_out").mkdir()
    (tmp_path / "held_out" / "secret-name.jsonl").write_text("{}", encoding="utf-8")
    result = run(tmp_path)
    assert result.returncode == 1
    assert "secret-name" not in result.stdout + result.stderr
