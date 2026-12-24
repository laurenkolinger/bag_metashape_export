"""Module: test_cli_contract

Purpose: the command line the desktop builds from module.yaml matches the
extractor's real arguments, and the declared outputs are the ones it writes.
Reads the files as text and syntax trees: no bag is opened, no dependency of
the extractor is imported.

Inputs: module.yaml and extract_georeferenced_images.py in the module folder.
Outputs: pass or fail; nothing is written.
"""
import ast
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parent.parent
CONTRACT = yaml.safe_load((REPO / "module.yaml").read_text())
SCRIPT = REPO / CONTRACT["cli"]["main_script"]


def _parse_args_calls():
    """Return the add_argument calls inside parse_args() of the extractor."""
    tree = ast.parse(SCRIPT.read_text())
    func = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == "parse_args")
    return [n for n in ast.walk(func)
            if isinstance(n, ast.Call) and getattr(n.func, "attr", "") == "add_argument"]


def test_main_script_exists_and_parses():
    assert SCRIPT.is_file()
    ast.parse(SCRIPT.read_text())


def test_script_takes_two_positionals_and_no_flags():
    names = [c.args[0].value for c in _parse_args_calls()]
    assert names == ["bag_file", "output_dir"]


def test_contract_declares_no_parameters_that_would_become_flags():
    assert CONTRACT["parameters"] == []


def test_one_required_bag_input():
    inputs = CONTRACT["inputs"]
    assert [i["name"] for i in inputs] == ["bag_file"]
    assert inputs[0]["required"] is True and inputs[0]["formats"] == [".bag"]


def test_outputs_bind_descriptors_under_the_bag_folder():
    for out in CONTRACT["outputs"]:
        assert out["eml"] is True
        assert out["path_template"].startswith("${output_dir}/{bag_name}/")
        assert out["dataset"].startswith("bag_metashape_export_")


def test_contract_two_and_version_are_declared():
    assert CONTRACT.get("contract") == 2
    assert CONTRACT["version"]
