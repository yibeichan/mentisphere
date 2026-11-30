# SPDX-License-Identifier: Apache-2.0
"""Command line entry point."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .demo import build_demo
from .sources import NotBuildable, SourceError, assert_buildable, load_sources

DEFAULT_MANIFEST = Path("pipeline/sources.yaml")


def _check_sources(path: Path) -> int:
    try:
        sources = load_sources(path)
    except (SourceError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    for source in sources:
        try:
            assert_buildable(source)
        except NotBuildable as exc:
            print(f"{source.key}: not buildable: {exc}")
        else:
            print(f"{source.key}: buildable")
    return 0


def _build_demo(outdir: Path, created: str | None) -> int:
    try:
        catalog = build_demo(outdir, created=created)
    except (ValueError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(f"wrote demo dataset with {len(catalog['regions'])} regions to {outdir}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="menti-pipeline")
    sub = parser.add_subparsers(dest="command", required=True)
    demo = sub.add_parser("build-demo", help="write the synthetic demo dataset")
    demo.add_argument("outdir", type=Path)
    demo.add_argument("--created", help="pin build-manifest 'created' (or set MENTI_DEMO_CREATED)")
    check = sub.add_parser("check-sources", help="validate the source manifest")
    check.add_argument("path", nargs="?", type=Path, default=DEFAULT_MANIFEST)
    args = parser.parse_args(argv)
    if args.command == "check-sources":
        return _check_sources(args.path)
    if args.command == "build-demo":
        return _build_demo(args.outdir, args.created)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
