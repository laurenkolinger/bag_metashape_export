"""Module: test_shelve_run_times

Purpose: src/shelve_run.py stamps a shelved run in Atlantic Standard Time and
still counts the days since the run's start date.

Inputs: a throwaway run folder built under pytest's tmp_path.
Outputs: pass or fail; nothing is written outside tmp_path.
"""
import sys
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "src"))
import shelve_run  # noqa: E402


def test_shelved_run_is_stamped_in_ast(tmp_path, monkeypatch):
    monkeypatch.setenv("VICARIUS_ROOT", str(tmp_path / "no_platform"))
    monkeypatch.setattr(shelve_run, "log_to_vicarius", lambda *a, **k: True)
    run_dir = tmp_path / "module" / "inprocess" / "r1"
    run_dir.mkdir(parents=True)
    params = {"run": {"name": "r1", "module_name": "m", "status": "active"},
              "temporal": {"start_date": "2026-01-01"}, "shelving": {}}
    (run_dir / "analysis_params.yaml").write_text(yaml.dump(params))
    result = shelve_run.shelve_run("r1", tmp_path / "module", archive_params=False)
    written = yaml.safe_load((run_dir / "analysis_params.yaml").read_text())
    assert str(written["shelving"]["shelved_at"]).endswith("-04:00")
    assert isinstance(result["duration_days"], int) and result["duration_days"] >= 0
