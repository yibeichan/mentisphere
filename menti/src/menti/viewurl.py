# SPDX-License-Identifier: Apache-2.0
"""Encode a view state as the app URL query (schema v=1, docs/URL_STATE.md).

Mirrors `encodeViewState` in frontend/src/state/viewUrl.ts: same parameter names and
order, same validation, same opacity text. Both are checked against
docs/url-state-vectors.json.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from urllib.parse import quote_plus, urlsplit

from .data import MentiError

URL_STATE_VERSION = 1
SURFACES = ("midthickness", "inflated", "veryinflated")
VIEWS = ("lateral", "medial", "superior", "inferior", "anterior", "posterior")
HEMISPHERES = ("left", "right", "both")
MAX_IDS = 500
MAX_OVERLAY_LENGTH = 1024
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8765
DEFAULT_BASE_URL = f"http://{DEFAULT_HOST}:{DEFAULT_PORT}/"

_ATLAS_KEY = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*")
_REGION_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*:[A-Za-z0-9][A-Za-z0-9._-]*")
_OVERLAY_SEGMENT = re.compile(r"[A-Za-z0-9._ -]+")
_WINDOWS_DEVICE = re.compile(r"(con|prn|aux|nul|com[1-9]|lpt[1-9])", re.IGNORECASE | re.ASCII)
_DECIMAL = re.compile(r"[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?", re.ASCII)


@dataclass
class ViewState:
    atlas: str | None = None
    ids: list[str] = field(default_factory=list)
    surface: str = "inflated"
    view: str = "lateral"
    hemi: str = "both"
    overlay: str | None = None
    opacity: float = 1.0


def is_valid_atlas_key(atlas: str) -> bool:
    return _ATLAS_KEY.fullmatch(atlas) is not None


def is_valid_region_id(region_id: str) -> bool:
    return _REGION_ID.fullmatch(region_id) is not None


def overlay_path_error(path: str) -> str | None:
    """A message when the path is outside the overlay grammar, else None."""
    if len(path) == 0:
        return "empty path"
    if len(path) > MAX_OVERLAY_LENGTH:
        return "path too long"
    if "\0" in path:
        return "NUL byte"
    if "\\" in path:
        return "backslash"
    if re.match(r"[A-Za-z][A-Za-z0-9+.-]*:", path):
        return "URL scheme or drive letter"
    if path.startswith("/") or path.startswith("~"):
        return "absolute path"
    if "%" in path:
        return "percent escape"
    for segment in path.split("/"):
        if segment == "":
            return "empty segment"
        if re.fullmatch(r"\.+", segment):
            return "dot segment"
        if not _OVERLAY_SEGMENT.fullmatch(segment):
            return f'character outside A-Z a-z 0-9 . _ - and space in "{segment}"'
        if re.match(r"[. ]", segment) or re.search(r"[. ]\Z", segment):
            return "segment starts or ends with a dot or space"
        if segment.startswith("-"):
            return "segment starts with a dash"
        if _WINDOWS_DEVICE.fullmatch(segment.split(".")[0].rstrip(" ")):
            return "Windows device name"
    return None


def parse_opacity(text: str) -> float:
    """A decimal as the decoder reads it; the range is checked by `encode_view_state`."""
    if not _DECIMAL.fullmatch(text):
        raise MentiError(f"invalid opacity {text[:40]!r}")
    try:
        value = float(text)
    except (ValueError, OverflowError):
        raise MentiError(f"invalid opacity {text[:40]!r}") from None
    if value != value or value in (float("inf"), float("-inf")):
        raise MentiError(f"invalid opacity {text[:40]!r}")
    return value


def format_opacity(opacity: float) -> str:
    """Fixed point, 3 decimals, ties rounded up (as JavaScript toFixed), no trailing zeros."""
    fixed = str(Decimal(opacity + 0.0).quantize(Decimal("0.001"), rounding=ROUND_HALF_UP))
    return re.sub(r"\.?0+\Z", "", fixed) or "0"


def encode_view_state(state: ViewState) -> str:
    """The query string (without `?`). Raises MentiError on a value the viewer would reject."""
    pairs: list[tuple[str, str]] = [("v", str(URL_STATE_VERSION))]
    if state.atlas is not None:
        if not is_valid_atlas_key(state.atlas):
            raise MentiError(f'invalid atlas key "{state.atlas}"')
        pairs.append(("atlas", state.atlas))
    for region_id in state.ids:
        if not is_valid_region_id(region_id):
            raise MentiError(f'invalid region id "{region_id}"')
    if len(state.ids) > MAX_IDS:
        raise MentiError(f"more than {MAX_IDS} ids")
    if state.ids:
        pairs.append(("ids", ",".join(state.ids)))
    if state.surface not in SURFACES:
        raise MentiError(f'unknown surface "{state.surface}"')
    if state.view not in VIEWS:
        raise MentiError(f'unknown view "{state.view}"')
    if state.hemi not in HEMISPHERES:
        raise MentiError(f'unknown hemisphere "{state.hemi}"')
    if state.surface != "inflated":
        pairs.append(("surface", state.surface))
    if state.view != "lateral":
        pairs.append(("view", state.view))
    if state.hemi != "both":
        pairs.append(("hemi", state.hemi))
    if state.overlay is not None:
        problem = overlay_path_error(state.overlay)
        if problem:
            raise MentiError(f"invalid overlay path: {problem}")
        pairs.append(("overlay", state.overlay))
    opacity = state.opacity
    if not isinstance(opacity, (int, float)) or opacity != opacity or opacity in (float("inf"), float("-inf")) \
            or opacity < 0 or opacity > 1:
        raise MentiError(f"invalid opacity {opacity!r}")
    text = format_opacity(opacity)
    if float(text) != 1:
        pairs.append(("opacity", text))
    # Form encoding (space is "+"); commas, colons and slashes stay readable, as in viewUrl.ts.
    return "&".join(f"{k}={quote_plus(v, safe=',:/')}" for k, v in pairs)


def normalize_base_url(base: str) -> str:
    """A base URL for links: http or https, a host, no query or fragment, path ends in `/`."""
    if any(ch.isspace() or ord(ch) < 0x20 or ord(ch) == 0x7F or ch == "\\" for ch in base):
        raise MentiError(f"base URL must not contain whitespace, control characters or backslashes, got {base!r}")
    try:
        parts = urlsplit(base)
        _ = parts.port
    except ValueError:
        raise MentiError(f"invalid base URL {base!r}") from None
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise MentiError(f"base URL must be http or https with a host, got {base!r}")
    if parts.query or parts.fragment or parts.username or parts.password:
        raise MentiError(f"base URL must not carry a query, fragment or credentials, got {base!r}")
    return base if base.endswith("/") else base + "/"


def build_url(base_url: str, state: ViewState) -> str:
    return f"{normalize_base_url(base_url)}?{encode_view_state(state)}"
