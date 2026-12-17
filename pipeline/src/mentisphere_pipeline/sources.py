# SPDX-License-Identifier: Apache-2.0
"""Source manifest model and license gate.

A source can be built only when its license was audited, local use is allowed
and the checksum of every acquired file is recorded.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, timedelta
from enum import Enum
from pathlib import Path
from typing import Annotated, Literal

import yaml
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    HttpUrl,
    Strict,
    StrictBool,
    StringConstraints,
    UrlConstraints,
    ValidationError,
    field_validator,
    model_validator,
)

HttpsUrl = Annotated[HttpUrl, UrlConstraints(allowed_schemes=["https"])]
# A string with at least one non-space character.
Text = Annotated[str, StringConstraints(pattern=r"\S")]
Doi = Annotated[str, StringConstraints(pattern=r"^10\.\d{4,9}/\S+$")]

_SHA256_RE = re.compile(r"[0-9a-f]{64}")


class SourceError(ValueError):
    """The manifest is malformed."""


class NotBuildable(SourceError):
    """A source fails the license or checksum gate."""


class Space(str, Enum):
    fsLR_32k = "fsLR-32k"
    fsaverage = "fsaverage"
    MNI152NLin6Asym = "MNI152NLin6Asym"
    MNI152NLin2009cAsym = "MNI152NLin2009cAsym"


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class License(_Model):
    name: Text
    url: HttpsUrl
    local_use: StrictBool | None
    copy_between_own_machines: StrictBool | None
    redistribute: StrictBool | None
    attribution: Text
    # Strict: only an unquoted YAML date (2026-11-16), not a string, number or datetime.
    audited: Annotated[date, Strict()] | None

    @field_validator("audited")
    @classmethod
    def _plausible_audit_date(cls, value: date | None) -> date | None:
        if value is not None and not date(2000, 1, 1) <= value <= date.today() + timedelta(days=1):
            raise ValueError("audited must be between 2000-01-01 and tomorrow (time zones)")
        return value


def _check_sha256(value: str | None) -> str | None:
    if value is not None and not _SHA256_RE.fullmatch(value):
        raise ValueError("sha256 must be 64 lowercase hex characters")
    return value


def _check_filename(value: str) -> str:
    if "\\" in value or any(part in ("", ".", "..") for part in value.split("/")):
        raise ValueError("filename must be a relative path with no empty, '.' or '..' parts")
    return value


class AcquisitionFile(_Model):
    filename: str
    sha256: str | None

    _sha = field_validator("sha256")(_check_sha256)
    _name = field_validator("filename")(_check_filename)


class FetchFile(AcquisitionFile):
    url: HttpsUrl


def _check_file_shape(acq: "FetchAcquisition | ManualAcquisition", single: tuple[str, ...]) -> None:
    """One file given as fields, or a `files` list, never both; names must not repeat."""
    if acq.files is None:
        if any(name not in acq.model_fields_set for name in single):
            raise ValueError(f"{acq.mode} acquisition needs {' and '.join(single)} fields, or a files list")
        return
    if not acq.files:
        raise ValueError("files must contain at least one file")
    if any(name in acq.model_fields_set for name in single):
        raise ValueError(f"use either {'/'.join(single)} or files, not both")
    names = [item.filename for item in acq.files]
    if len(names) != len(set(names)):
        raise ValueError("files must not repeat a filename")


class FetchAcquisition(_Model):
    mode: Literal["fetch"]
    url: HttpsUrl | None = None
    sha256: str | None = None
    files: list[FetchFile] | None = None

    _sha = field_validator("sha256")(_check_sha256)

    @model_validator(mode="after")
    def _one_file_shape(self) -> "FetchAcquisition":
        _check_file_shape(self, ("url", "sha256"))
        return self


class ManualAcquisition(_Model):
    mode: Literal["manual"]
    instructions_url: HttpsUrl
    filename: str | None = None
    sha256: str | None = None
    files: list[AcquisitionFile] | None = None

    _sha = field_validator("sha256")(_check_sha256)

    @field_validator("filename")
    @classmethod
    def _relative_filename(cls, value: str | None) -> str | None:
        return None if value is None else _check_filename(value)

    @model_validator(mode="after")
    def _one_file_shape(self) -> "ManualAcquisition":
        _check_file_shape(self, ("filename", "sha256"))
        return self


class Citation(_Model):
    text: Text
    doi: Doi | None


class Source(_Model):
    key: str = Field(pattern=r"^[a-z0-9][a-z0-9-]*$")
    kind: Literal["surface", "atlas", "template", "decoding"]
    name: Text
    version: Text
    space: Space | None
    license: License
    citation: Citation
    acquisition: Annotated[
        FetchAcquisition | ManualAcquisition, Field(discriminator="mode")
    ]


class _UniqueKeyLoader(yaml.SafeLoader):
    """SafeLoader that rejects a repeated key and reads only true/false as booleans."""


# YAML 1.1 also reads yes/no/on/off as booleans; keep those as strings so the
# strict boolean fields reject them.
_BOOL_TAG = "tag:yaml.org,2002:bool"
_UniqueKeyLoader.yaml_implicit_resolvers = {
    first: [(tag, regexp) for tag, regexp in resolvers if tag != _BOOL_TAG]
    for first, resolvers in yaml.SafeLoader.yaml_implicit_resolvers.items()
}
_UniqueKeyLoader.add_implicit_resolver(
    _BOOL_TAG, re.compile(r"^(?:true|false)$"), list("tf")
)


def _entry_key(node: yaml.MappingNode) -> str | None:
    """Return the value of a literal `key:` scalar in a mapping node, if any."""
    for key_node, value_node in node.value:
        if (
            isinstance(key_node, yaml.ScalarNode)
            and key_node.value == "key"
            and isinstance(value_node, yaml.ScalarNode)
        ):
            return value_node.value
    return None


def _construct_unique_mapping(loader: _UniqueKeyLoader, node: yaml.MappingNode):
    loader.flatten_mapping(node)
    seen: set = set()
    for key_node, _ in node.value:
        key = loader.construct_object(key_node, deep=True)
        line = key_node.start_mark.line + 1
        try:
            repeated = key in seen
        except TypeError:
            raise SourceError(f"unhashable mapping key (line {line})") from None
        if repeated:
            where = _entry_key(node)
            entry = f" in source {where}" if where else ""
            raise SourceError(f"duplicate mapping key {key!r}{entry} (line {line})")
        seen.add(key)
    return loader.construct_mapping(node, deep=True)


_UniqueKeyLoader.add_constructor(
    yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _construct_unique_mapping
)


def load_sources(path: Path) -> list[Source]:
    """Parse and validate a manifest; raise SourceError on any problem."""
    name = Path(path).name
    try:
        text = Path(path).read_text(encoding="utf-8")
    except UnicodeDecodeError:
        raise SourceError(f"{name}: not valid UTF-8") from None
    try:
        data = yaml.load(text, Loader=_UniqueKeyLoader)
    except SourceError as exc:
        raise SourceError(f"{name}: {exc}") from None
    except yaml.YAMLError as exc:
        raise SourceError(f"{name}: invalid YAML: {exc}") from exc
    if (
        not isinstance(data, dict)
        or set(data) != {"sources"}
        or not isinstance(data["sources"], list)
        or not data["sources"]
    ):
        raise SourceError(
            f"{name}: top level must be a mapping with only a non-empty 'sources' list"
        )

    sources: list[Source] = []
    seen: set[str] = set()
    for index, raw in enumerate(data["sources"]):
        label = raw.get("key", f"#{index}") if isinstance(raw, dict) else f"#{index}"
        try:
            source = Source.model_validate(raw)
        except ValidationError as exc:
            raise SourceError(f"source {label}: {exc}") from exc
        if source.key in seen:
            raise SourceError(f"duplicate source key: {source.key}")
        seen.add(source.key)
        sources.append(source)
    return sources


@dataclass(frozen=True)
class AcquiredFile:
    """One file of a source: its relative name, download URL (fetch only) and checksum."""

    filename: str
    url: str | None
    sha256: str | None


def source_files(source: Source) -> list[AcquiredFile]:
    """The files of a source, in manifest order."""
    acq = source.acquisition
    if acq.files is not None:
        return [AcquiredFile(f.filename, str(f.url) if isinstance(f, FetchFile) else None, f.sha256)
                for f in acq.files]
    if isinstance(acq, FetchAcquisition):
        url = str(acq.url)
        return [AcquiredFile(url.split("?")[0].rstrip("/").rsplit("/", 1)[-1], url, acq.sha256)]
    return [AcquiredFile(acq.filename, None, acq.sha256)]


def missing_conditions(source: Source) -> list[str]:
    """Return every unmet build condition; an empty list means buildable.

    Only `audited`, `local_use` and the checksum are checked. The
    `copy_between_own_machines` and `redistribute` flags are recorded for
    people and are not part of the gate.
    """
    missing = []
    if source.license.audited is None:
        missing.append("license not audited")
    if source.license.local_use is not True:
        missing.append("local use not allowed or unclear")
    # Checked again here because a Source can be built or copied without validation.
    bad = [f.filename for f in source_files(source)
           if f.sha256 is None or not _SHA256_RE.fullmatch(f.sha256)]
    if bad:
        if source.acquisition.files is None:
            missing.append("no sha256 checksum")
        else:
            missing.append("no sha256 checksum for " + ", ".join(bad))
    return missing


def assert_buildable(source: Source) -> None:
    """Raise NotBuildable unless the license gate and checksum are satisfied."""
    missing = missing_conditions(source)
    if missing:
        raise NotBuildable("; ".join(missing))
