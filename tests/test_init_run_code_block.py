"""Module: test_init_run_code_block

Purpose: a new run folder made by src/init_run.py stores a ``code`` block with
the six flat keys, and still stores one when the platform reader is missing.

Inputs: a throwaway module layout built under pytest's tmp_path.
Outputs: pass or fail; nothing is written outside tmp_path.
"""
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "src"))
import init_run  # noqa: E402

TEMPLATE = {"run": {}, "version": {}, "temporal": {}, "context": {}}


def _module(tmp_path: Path) -> Path:
    """Make a module layout whose github_repo is a one-commit git repository."""
    module = tmp_path / "bag_metashape_export"
    repo = module / "github_repo"
    (module / "inprocess").mkdir(parents=True)
    repo.mkdir()
    (repo / "module.yaml").write_text('name: "x"\nversion: "9.9.9"\n')
    (module / "inprocess" / "_analysis_params_template.yaml").write_text(yaml.dump(TEMPLATE))
    env = ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t"]
    subprocess.run(["git", "-C", str(repo), "init", "-q"], check=True)
    subprocess.run(["git", "-C", str(repo), "add", "module.yaml"], check=True)
    subprocess.run(env + ["commit", "-q", "-m", "m"], check=True)
    return module


def _params(run_dir: Path) -> dict:
    return yaml.safe_load((run_dir / "analysis_params.yaml").read_text())


def test_run_record_has_the_six_code_keys(tmp_path):
    run = init_run.init_run("r1", _module(tmp_path))
    code = _params(run)["code"]
    for key in init_run.CODE_KEYS:
        assert key in code
    assert len(code["commit"]) == 40
    assert code["module_version"] == "9.9.9"
    assert code["dirty"] is False
    assert code["desktop_commit"] is None
    assert code["error"]


def test_missing_reader_still_writes_six_null_keys(tmp_path, monkeypatch):
    monkeypatch.setenv(init_run.CODE_STATE_ENV, str(tmp_path / "absent.py"))
    run = init_run.init_run("r2", _module(tmp_path))
    code = _params(run)["code"]
    assert all(code[k] is None for k in init_run.CODE_KEYS)
    assert "absent.py" in code["error"]


def test_broken_reader_does_not_stop_the_run(tmp_path, monkeypatch):
    bad = tmp_path / "bad.py"
    bad.write_text("raise RuntimeError('boom')\n")
    monkeypatch.setenv(init_run.CODE_STATE_ENV, str(bad))
    run = init_run.init_run("r3", _module(tmp_path))
    assert "boom" in _params(run)["code"]["error"]


def test_existing_run_folder_is_refused(tmp_path):
    module = _module(tmp_path)
    init_run.init_run("r4", module)
    with pytest.raises(FileExistsError):
        init_run.init_run("r4", module)
