"""Module: test_extractor_main

Purpose: the extractor's command line and its run bookkeeping, tested without
a bag. numpy, pandas, cv2, scipy, matplotlib and rosbags are replaced by
stand-ins before the script is loaded, so the quick check's interpreter, which
holds none of them, runs these tests, and the platform logger is kept out.

Inputs: extract_georeferenced_images.py in the module folder.
Outputs: pass or fail; nothing is written outside pytest's tmp_path.
"""
import importlib.util
import sys
from pathlib import Path
from unittest import mock

import pytest

REPO = Path(__file__).resolve().parent.parent
SCRIPT = REPO / "extract_georeferenced_images.py"
#: The extractor's third-party imports, each replaced by a stand-in.
HEAVY_MODULES = (
    "numpy", "pandas", "cv2", "scipy", "scipy.interpolate",
    "matplotlib", "matplotlib.pyplot", "matplotlib.dates",
    "rosbags", "rosbags.rosbag1", "rosbags.typesys",
)


@pytest.fixture
def extractor(monkeypatch, tmp_path):
    """Load the extractor with stand-in dependencies and the platform logger off."""
    for name in HEAVY_MODULES:
        monkeypatch.setitem(sys.modules, name, mock.MagicMock(name=name))
    monkeypatch.setitem(sys.modules, "vicarius_log", None)
    monkeypatch.setattr(sys, "path", list(sys.path))
    monkeypatch.setenv("VICARIUS_ROOT", str(tmp_path / "no_platform"))
    spec = importlib.util.spec_from_file_location("vector_extractor_under_test", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.VICARIUS_LOGGING is False
    return module


@pytest.fixture
def bag(tmp_path):
    """An empty file named like a bag; no test reads its contents."""
    path = tmp_path / "dive.bag"
    path.write_bytes(b"")
    return path


@pytest.fixture
def workdir(tmp_path, monkeypatch):
    """An empty current folder, standing in for the clone the runner starts in."""
    path = tmp_path / "cwd"
    path.mkdir()
    monkeypatch.chdir(path)
    return path


def test_missing_output_directory_stops_with_usage(extractor, bag, workdir, monkeypatch):
    monkeypatch.setattr(sys, "argv", ["extract_georeferenced_images.py", str(bag)])
    with pytest.raises(SystemExit) as stop:
        extractor.main()
    assert stop.value.code == 2
    assert list(workdir.iterdir()) == []


@pytest.mark.parametrize("blank", ["", "   "])
def test_blank_output_directory_stops_with_usage(extractor, bag, workdir, monkeypatch, blank):
    monkeypatch.setattr(sys, "argv", ["extract_georeferenced_images.py", str(bag), blank])
    with pytest.raises(SystemExit) as stop:
        extractor.main()
    assert stop.value.code == 2
    assert list(workdir.iterdir()) == []


def test_given_output_directory_is_kept(extractor, bag, tmp_path, monkeypatch):
    out = tmp_path / "out"
    monkeypatch.setattr(sys, "argv", ["extract_georeferenced_images.py", str(bag), str(out)])
    args = extractor.parse_args()
    assert args.bag_file == str(bag) and args.output_dir == str(out)


class RecordingLog:
    """Stands in for the platform event log and records each call."""

    START_ID = "evt-start-1"

    def __init__(self, end_error=None):
        self.calls = []
        self.end_error = end_error

    def process_start(self, **kwargs):
        self.calls.append(("start", kwargs))
        return self.START_ID

    def process_end(self, **kwargs):
        if self.end_error:
            raise self.end_error
        self.calls.append(("end", kwargs))
        return "evt-end-1"


@pytest.fixture
def run_main(extractor, bag, tmp_path, monkeypatch):
    """Return a caller that runs main() with logging on and the extraction replaced."""
    def _run(log, extraction):
        monkeypatch.setattr(extractor, "VICARIUS_LOGGING", True)
        monkeypatch.setattr(extractor, "get_log", lambda: log, raising=False)
        monkeypatch.setattr(extractor, "run_extraction", extraction)
        out = tmp_path / "out"
        monkeypatch.setattr(sys, "argv", ["extract_georeferenced_images.py", str(bag), str(out)])
        extractor.main()
    return _run


def _ends(log):
    """Return the keyword arguments of every process_end call."""
    return [kwargs for kind, kwargs in log.calls if kind == "end"]


def test_end_event_names_its_start_event(run_main):
    log = RecordingLog()
    run_main(log, lambda *a, **k: {"down_images": 3, "forward_images": 2})
    (end,) = _ends(log)
    assert end["status"] == "success"
    assert end["parent_event_id"] == RecordingLog.START_ID
    assert "5 images" in end["notes"]


@pytest.mark.parametrize("failure", [SystemExit(1), RuntimeError("bag is truncated")])
def test_failed_run_logs_a_failed_end_event(run_main, failure):
    log = RecordingLog()

    def broken(*a, **k):
        raise failure

    with pytest.raises(type(failure)):
        run_main(log, broken)
    (end,) = _ends(log)
    assert end["status"] == "failed"
    assert end["parent_event_id"] == RecordingLog.START_ID


def test_end_event_error_prints_a_warning(run_main, capsys):
    log = RecordingLog(end_error=RuntimeError("event database is locked"))
    run_main(log, lambda *a, **k: {"down_images": 1, "forward_images": 0})
    assert "event database is locked" in capsys.readouterr().out


@pytest.mark.parametrize("zone", ["UTC", "Asia/Tokyo", "America/Puerto_Rico"])
def test_mission_times_are_stamped_in_ast_whatever_the_machine_zone(extractor, zone):
    import os
    import time
    before = os.environ.get("TZ")
    os.environ["TZ"] = zone
    time.tzset()
    try:
        assert extractor.format_ast(0) == "1969-12-31 20:00:00 AST"
        assert extractor.format_ast(1767801806.5) == "2026-01-07 12:03:26 AST"
    finally:
        if before is None:
            os.environ.pop("TZ", None)
        else:
            os.environ["TZ"] = before
        time.tzset()


def test_no_timestamp_is_read_in_the_machine_zone():
    """Every datetime.fromtimestamp call in the extractor names a zone."""
    import ast
    tree = ast.parse(SCRIPT.read_text())
    calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call)
             and getattr(n.func, "attr", "") == "fromtimestamp"]
    assert calls, "the extractor reads at least one timestamp"
    for call in calls:
        assert len(call.args) == 2 or any(k.arg == "tz" for k in call.keywords), ast.unparse(call)
