# SPDX-License-Identifier: Apache-2.0
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_pipeline_license_files_match_repo_root() -> None:
    for name in ("LICENSE", "NOTICE"):
        copy = ROOT / "pipeline" / name
        assert copy.is_file() and not copy.is_symlink()
        assert copy.read_bytes() == (ROOT / name).read_bytes()
