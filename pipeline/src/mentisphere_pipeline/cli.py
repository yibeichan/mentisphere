# SPDX-License-Identifier: Apache-2.0
"""Command line entry point."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .demo import build_demo
from .fetch import FetchError, fetch_sources
from .fslr import build_fslr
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


def _fetch_sources(manifest: Path, sources_dir: Path, keys: list[str]) -> int:
    try:
        for line in fetch_sources(load_sources(manifest), sources_dir, keys):
            print(line)
    except (SourceError, FetchError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


def _build_fslr(outdir: Path, sources_dir: Path, manifest: Path, created: str | None) -> int:
    try:
        catalog = build_fslr(outdir, sources_dir, load_sources(manifest), created=created)
    except (ValueError, OSError) as exc:  # SourceError and FslrError are ValueErrors
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(f"wrote fsLR dataset with {len(catalog['regions'])} regions in "
          f"{len(catalog['atlases'])} atlases to {outdir}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="menti-pipeline")
    sub = parser.add_subparsers(dest="command", required=True)
    demo = sub.add_parser("build-demo", help="write the synthetic demo dataset")
    demo.add_argument("outdir", type=Path)
    demo.add_argument("--created", help="pin build-manifest 'created' (or set MENTI_DEMO_CREATED)")
    check = sub.add_parser("check-sources", help="validate the source manifest")
    check.add_argument("path", nargs="?", type=Path, default=DEFAULT_MANIFEST)
    fetch = sub.add_parser("fetch-sources", help="download the files of buildable fetch sources")
    fetch.add_argument("--sources-dir", type=Path, required=True)
    fetch.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    fetch.add_argument("keys", nargs="*", metavar="KEY", help="sources to fetch (default: all buildable)")
    fslr = sub.add_parser("build-fslr", help="build the fsLR 32k surfaces, cortical and subcortical atlases from source files")
    fslr.add_argument("outdir", type=Path)
    fslr.add_argument("--sources-dir", type=Path, required=True)
    fslr.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    fslr.add_argument("--created", help="pin build-manifest 'created' (ISO 8601 with a timezone)")
    args = parser.parse_args(argv)
    if args.command == "fetch-sources":
        return _fetch_sources(args.manifest, args.sources_dir, args.keys)
    if args.command == "build-fslr":
        return _build_fslr(args.outdir, args.sources_dir, args.manifest, args.created)
    if args.command == "check-sources":
        return _check_sources(args.path)
    if args.command == "build-demo":
        return _build_demo(args.outdir, args.created)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
