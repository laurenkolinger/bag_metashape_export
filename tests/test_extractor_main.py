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
