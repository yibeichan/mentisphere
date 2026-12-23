# SPDX-License-Identifier: Apache-2.0
"""menti command line: resolve, at, show, snap and serve."""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import sys
from pathlib import Path
from typing import Any

from . import __version__
from .aliases import load_aliases
from .data import Data, MentiError, debug_enabled, resolve_data_dir
from .lookup import DEFAULT_MAX_DISTANCE, DEFAULT_MIDLINE_MARGIN, lookup
from .resolve import resolve
from .snap import (DEFAULT_HEIGHT, DEFAULT_TIMEOUT, DEFAULT_WIDTH, HEIGHT_RANGE, TIMEOUT_RANGE, WIDTH_RANGE)
from .viewurl import (DEFAULT_BASE_URL, DEFAULT_HOST, DEFAULT_PORT, HEMISPHERES, MAX_IDS, SURFACES, VIEWS, ViewState,
                      build_url, format_opacity, is_valid_atlas_key, is_valid_region_id, parse_opacity)


EXIT_OK, EXIT_NO_MATCH, EXIT_ERROR, EXIT_NO_LABEL_IN_RANGE = 0, 1, 2, 3

_NEG_XYZ = re.compile(r"-[\d.][^\s]*,[^\s]*")


def _common() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(add_help=False)
    p.add_argument("--data", metavar="DIR", default=argparse.SUPPRESS,
                   help="built data folder (default: $MENTI_DATA)")
    p.add_argument("--text", action="store_true", default=argparse.SUPPRESS,
                   help="human-readable output instead of JSON")
    return p


def _view_args() -> argparse.ArgumentParser:
    """The arguments that describe a view, shared by `show` and `snap`."""
    p = argparse.ArgumentParser(add_help=False)
    p.add_argument("ids", nargs="*", metavar="ID", help="region ids, <atlas>:<label>, from the catalog")
    p.add_argument("--atlas", metavar="K", help="atlas that colors the surface (default: the ids' atlas)")
    p.add_argument("--overlay", metavar="PATH", help="result file, relative path (see docs/URL_STATE.md)")
    p.add_argument("--surface", choices=SURFACES, default="inflated")
    p.add_argument("--view", choices=VIEWS, default="lateral")
    p.add_argument("--hemi", choices=HEMISPHERES, default="both")
    p.add_argument("--opacity", default="1", metavar="X", help="overlay opacity, 0 to 1 (default 1)")
    p.add_argument("--base-url", default=DEFAULT_BASE_URL, metavar="URL",
                   help=f"where the app is served (default {DEFAULT_BASE_URL}, the `menti serve` address)")
    return p


def build_parser() -> argparse.ArgumentParser:
    common = _common()
    ap = argparse.ArgumentParser(prog="menti", parents=[common],
                                 description="Look up brain atlas regions.")
    ap.add_argument("--version", action="version", version=f"menti {__version__}")
    sub = ap.add_subparsers(dest="command", required=True)
    r = sub.add_parser("resolve", parents=[common], help="resolve a term to candidate regions")
    r.add_argument("term")
    r.add_argument("--atlas", metavar="K", help="only this atlas key")
    r.add_argument("--aliases", metavar="FILE", help="alias table (default: shipped table)")
    a = sub.add_parser("at", parents=[common], help="label under a coordinate in every atlas")
    a.add_argument("xyz", help="X,Y,Z in mm")
    a.add_argument("--space", required=True, help="coordinate space of the point")
    a.add_argument("--atlas", metavar="K", help="only this atlas key")
    a.add_argument("--max-distance", type=nonneg_float, default=DEFAULT_MAX_DISTANCE, metavar="MM",
                   help=f"farthest vertex or voxel that counts as under the point (default {DEFAULT_MAX_DISTANCE:g})")
    a.add_argument("--midline-margin", type=nonneg_float, default=DEFAULT_MIDLINE_MARGIN, metavar="MM",
                   help="L and R vertices closer than this difference make the hemisphere "
                        f"ambiguous (default {DEFAULT_MIDLINE_MARGIN:g})")
    view = _view_args()
    sub.add_parser("show", parents=[common, view], help="print the app URL for a view of regions")
    n = sub.add_parser("snap", parents=[common, view], help="render the view of a `show` link to a PNG",
                       description="Render the view that `menti show` with the same arguments links to, headless, "
                                   "to a PNG. Nothing listens on the network. Needs menti[snap] and Chromium.")
    n.add_argument("-o", "--out", required=True, metavar="FILE.png", help="where to write the PNG")
    n.add_argument("--force", action="store_true", help="replace the output file if it exists")
    n.add_argument("--frontend", metavar="DIR", help="built frontend (default: frontend/dist of this checkout)")
    n.add_argument("--width", type=int_in(*WIDTH_RANGE), default=DEFAULT_WIDTH, metavar="PX",
                   help=f"image width, {WIDTH_RANGE[0]} to {WIDTH_RANGE[1]} (default {DEFAULT_WIDTH})")
    n.add_argument("--height", type=int_in(*HEIGHT_RANGE), default=DEFAULT_HEIGHT, metavar="PX",
                   help=f"image height, {HEIGHT_RANGE[0]} to {HEIGHT_RANGE[1]} (default {DEFAULT_HEIGHT})")
    n.add_argument("--timeout", type=int_in(*TIMEOUT_RANGE), default=int(DEFAULT_TIMEOUT), metavar="S",
                   help=f"seconds to wait for the drawn view (default {DEFAULT_TIMEOUT:g})")
    v = sub.add_parser("serve", parents=[common],
                       help="serve the data folder and the built app on a local port or socket",
                       description="Serve the data folder and the built app. There is no authentication: a TCP "
                                   "port, even on 127.0.0.1, is reachable by every user of this machine, and "
                                   "another user may bind the port first. On a shared machine such as an HPC "
                                   "node use --uds PATH (a Unix socket readable only by you).")
    v.add_argument("--frontend", metavar="DIR", help="built frontend (default: frontend/dist of this checkout)")
    v.add_argument("--host", default=DEFAULT_HOST, help=f"address to bind (default {DEFAULT_HOST})")
    v.add_argument("--port", type=port_number, default=DEFAULT_PORT, help=f"TCP port, 1 to 65535 (default {DEFAULT_PORT})")
    v.add_argument("--uds", metavar="PATH", help="listen on this Unix socket (mode 0600) instead of a TCP port; use it on shared machines")
    v.add_argument("--allow-remote", action="store_true",
                   help="allow a non-loopback --host (no authentication; anyone who can connect reads the data)")
    return ap


def port_number(text: str) -> int:
    try:
        v = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"not a port number: {text!r}") from None
    if not 1 <= v <= 65535:
        raise argparse.ArgumentTypeError(f"port must be 1 to 65535, got {text!r}")
    return v


def int_in(low: int, high: int):
    def parse(text: str) -> int:
        try:
            v = int(text)
        except ValueError:
            raise argparse.ArgumentTypeError(f"not a whole number: {text!r}") from None
        if not low <= v <= high:
            raise argparse.ArgumentTypeError(f"must be {low} to {high}, got {text!r}")
        return v
    return parse


def nonneg_float(text: str) -> float:
    try:
        v = float(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"not a number: {text!r}") from None
    if not math.isfinite(v) or v < 0:
        raise argparse.ArgumentTypeError(f"must be a finite number >= 0, got {text!r}")
    return v


def parse_xyz(text: str) -> tuple[float, float, float]:
    parts = text.strip().split(",")
    try:
        vals = tuple(float(p) for p in parts)
    except ValueError:
        vals = ()
    if len(vals) != 3 or not all(v == v and abs(v) != float("inf") for v in vals):
        raise MentiError(f"expected X,Y,Z as three finite numbers, got {text!r}")
    return vals  # type: ignore[return-value]


def _text_resolve(doc: dict[str, Any]) -> str:
    if not doc["candidates"]:
        return f"no match for {doc['term']!r}"
    lines = []
    for c in doc["candidates"]:
        cite = f"  [{c['alias_citation']}]" if c["alias_citation"] else ""
        lines.append(f"{c['id']}\t{c['name']}\t{c['atlas']}\t{c['match_type']}{cite}")
    return "\n".join(lines)


def _desc(reg: dict[str, Any] | None) -> str:
    return f"{reg['id']} ({reg['name']})" if reg else "none"


def _text_at(doc: dict[str, Any]) -> str:
    q = doc["query"]
    lines = [f"point {q['xyz']} in space {q['space']}"]
    for r in doc["results"]:
        head = f"{r['atlas']} [{r['kind']}, space {r['space']}]: {r['status']}"
        if r["status"] == "label":
            head += f" {_desc(r['label'])}"
            if r["hemisphere"]:
                head += f" hemisphere {r['hemisphere']}"
            head += f", {r['distance_mm']:.2f} mm"
        elif r["status"] == "nearest":
            if r["nearest"]:
                head += f", closest labeled {_desc(r['nearest'])}, {r['distance_mm']:.2f} mm"
            else:
                head += ", no labeled vertex or voxel in range"
        lines.append(head)
        if r["reason"]:
            lines.append(f"    {r['reason']}")
        for c in r["candidates"]:
            if "voxel" in c:
                where = f"voxel {c['voxel']}" + (" (outside the grid)" if c.get("outside_volume") else "")
                lines.append(f"    candidate {where}: {_desc(c['label'])}")
            else:
                what = c["label"] or c["nearest"]
                lines.append(f"    candidate hemisphere {c['hemisphere']}: {c['status']} {_desc(what)}")
    lines += [f"warning: {w}" for w in doc["warnings"]]
    if doc["no_label_in_range"]:
        lines.append("no label in range: no queried atlas has a label, surface vertex or voxel within range")
    return "\n".join(lines)


def build_show(data: Data, args: argparse.Namespace) -> dict[str, Any]:
    ids = list(dict.fromkeys(args.ids))  # the viewer drops duplicates and keeps order
    for rid in ids:
        if not is_valid_region_id(rid):
            raise MentiError(f"invalid region id {rid!r}: expected <atlas>:<label> as in the catalog")
    by_id = {r["id"]: r for r in data.regions}
    unknown = [rid for rid in ids if rid not in by_id]
    if unknown:
        raise MentiError("unknown region id(s) not in the catalog: " + ", ".join(repr(u) for u in unknown))
    atlas = args.atlas
    if atlas is not None:
        if not is_valid_atlas_key(atlas):
            raise MentiError(f"invalid atlas key {atlas!r}")
        if atlas not in data.atlases:
            raise MentiError(f"unknown atlas {atlas!r}; available: {', '.join(sorted(data.atlases))}")
        wrong = [rid for rid in ids if by_id[rid]["atlas"] != atlas]
        if wrong:
            raise MentiError(f"region id(s) not in atlas {atlas!r}: " + ", ".join(wrong))
    else:
        found = sorted({by_id[rid]["atlas"] for rid in ids})
        if len(found) > 1:
            raise MentiError("ids come from several atlases (" + ", ".join(found) + "); pass --atlas "
                             "and ids from that atlas only")
        atlas = found[0] if found else None
    if len(ids) > MAX_IDS:
        raise MentiError(f"{len(ids)} ids; at most {MAX_IDS} fit in a link")
    state = ViewState(atlas=atlas, ids=ids, surface=args.surface, view=args.view, hemi=args.hemi,
                      overlay=args.overlay, opacity=parse_opacity(args.opacity))
    url = build_url(args.base_url, state)
    return {"url": url, "state": {"atlas": state.atlas, "ids": state.ids, "surface": state.surface,
                                  "view": state.view, "hemi": state.hemi, "overlay": state.overlay,
                                  "opacity": float(format_opacity(state.opacity))}}


def run_snap(args: argparse.Namespace) -> dict[str, Any]:
    from .server import default_frontend_dir
    from .snap import snapshot
    if args.overlay is not None:
        raise MentiError("snap cannot show --overlay: the viewer does not draw overlays yet")
    root = resolve_data_dir(getattr(args, "data", None))
    doc = build_show(Data(root), args)
    out = Path(args.out).expanduser().absolute()
    sandboxed = snapshot(root, Path(args.frontend) if args.frontend else default_frontend_dir(), doc["url"], out,
                         width=args.width, height=args.height, timeout=args.timeout, force=args.force)
    return {**doc, "path": str(out), "width": args.width, "height": args.height, "sandboxed": sandboxed}


def run(args: argparse.Namespace) -> tuple[dict[str, Any], int]:
    if args.command == "serve":
        from .server import default_frontend_dir, serve
        serve(resolve_data_dir(getattr(args, "data", None)),
              Path(args.frontend) if args.frontend else default_frontend_dir(),
              host=args.host, port=args.port, uds=args.uds, allow_remote=args.allow_remote)
        return {}, EXIT_OK
    if args.command == "snap":
        return run_snap(args), EXIT_OK
    data = Data(resolve_data_dir(getattr(args, "data", None)))
    if args.command == "show":
        return build_show(data, args), EXIT_OK
    if args.command == "resolve":
        cands, warns = resolve(data, args.term, load_aliases(
            Path(args.aliases) if args.aliases else None), args.atlas)
        doc = {"term": args.term, "atlas": args.atlas, "candidates": cands, "warnings": warns}
        return doc, EXIT_OK if cands else EXIT_NO_MATCH
    doc = lookup(data, parse_xyz(args.xyz), args.space, args.max_distance,
                 args.midline_margin, args.atlas)
    if doc["errors"]:
        code = EXIT_ERROR
    elif doc["no_label_in_range"]:
        code = EXIT_NO_LABEL_IN_RANGE
    elif any(r["status"] in ("label", "ambiguous") for r in doc["results"]):
        code = EXIT_OK
    else:
        code = EXIT_NO_MATCH
    return doc, code


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    # argparse reads "-10,5,3" as an option; a leading space makes it a positional.
    argv = [f" {a}" if _NEG_XYZ.fullmatch(a) else a for a in argv]
    args = build_parser().parse_args(argv)
    try:
        doc, code = run(args)
        as_text = bool(getattr(args, "text", False))
        text = ""
        if as_text:
            text = {"resolve": _text_resolve, "show": lambda d: d["url"], "snap": lambda d: d["path"]}.get(args.command, _text_at)(doc)
    except (Exception, KeyboardInterrupt) as exc:  # any failure is exit 2, never 1 (no match)
        if isinstance(exc, KeyboardInterrupt):
            exc = MentiError("interrupted")
        elif not isinstance(exc, MentiError):
            if debug_enabled():
                raise
            exc = MentiError(f"unexpected {type(exc).__name__}: {exc}")
        if getattr(args, "text", False):
            print(f"menti: error: {exc}", file=sys.stderr)
        else:
            print(json.dumps({"error": str(exc)}))
            print(f"menti: error: {exc}", file=sys.stderr)
        return EXIT_ERROR
    if args.command == "serve":
        return code
    if args.command == "resolve" and getattr(args, "text", False):
        for w in doc["warnings"]:
            print(f"warning: {w}", file=sys.stderr)
    print(text if getattr(args, "text", False) else json.dumps(doc, indent=2))
    return code


if __name__ == "__main__":
    sys.exit(main())
