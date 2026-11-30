# SPDX-License-Identifier: Apache-2.0
"""The package ships the repository's license text, byte for byte."""
from pathlib import Path

import pytest

PKG = Path(__file__).resolve().parents[1]
ROOT = PKG.parent


@pytest.mark.parametrize("name", ["LICENSE", "NOTICE"])
def test_license_files_match_repo_root(name):
    root_file = ROOT / name
    if not root_file.is_file():
        pytest.skip(f"{root_file} is absent on this branch (root license files land separately)")
    if name == "LICENSE" and b"Apache License" not in root_file.read_bytes():
        pytest.skip("root LICENSE is not yet the Apache-2.0 text on this branch (still MIT)")
    copy = PKG / name
    assert copy.is_file(), f"menti/{name} is missing; copy it from the repo root"
    assert copy.read_bytes() == root_file.read_bytes(), f"menti/{name} differs from the root {name}"


def test_pyproject_lists_license_files_that_exist():
    import tomllib
    meta = tomllib.loads((PKG / "pyproject.toml").read_text())["project"]
    for name in meta.get("license-files", []):
        assert (PKG / name).is_file(), f"license-files names {name}, which is not in menti/"
    assert "LICENSE" in meta.get("license-files", [])
