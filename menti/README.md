# menti

Agent-facing lookups over a built MentiSphere data folder. Two commands so far:
`resolve` (term to candidate regions) and `at` (label under a coordinate).

```bash
cd menti
uv run menti --data "$MENTI_DATA" resolve "L_46" [--atlas K]
uv run menti --data "$MENTI_DATA" at -42,18,30 --space fsLR
uv run menti at 10,-20,30 --space MNI152 --text
```

Global options: `--data <dir>` (default `$MENTI_DATA`; an error if neither is set) and
`--text` (human-readable output; JSON is the default). They work before or after the command.
A coordinate with a negative first value needs no `--`.

## resolve

Returns every candidate as JSON: `id`, `atlas`, `label`, `name`, `hemisphere`, `space`,
`match_type` (`exact`, `alias` or `fuzzy`), `matched_text`, `score`, `alias_citation`.
Candidates are ordered exact, alias, fuzzy; ties are all returned, never one picked for you.

- exact: casefolded equality with a region id, label or name.
- alias: equality with a term in an alias table (`--aliases FILE`, default
  `src/menti/aliases.yaml`, shipped empty). Every entry needs a citation; the loader rejects one without.
- fuzzy: the term as a whole token inside a label or name, or a difflib ratio of at least 0.85.
  A fuzzy match whose digits differ from the term's is dropped, so `parcel 1` does not return `parcel 10`.

## at

Looks up the point in every atlas of the data folder, in `--space`. An atlas in another
space is listed as `skipped` with the reason; no transform is applied. The `warnings` field
is reserved for transforms between template spaces.

- Surface atlases: nearest vertex of the template's midthickness surface, per hemisphere file.
  Near the midline (L and R vertices within `--midline-margin`, default 1 mm, or the point on the
  other side of the midplane from the nearest vertex) the status is `ambiguous` and both
  hemispheres are listed; no single label.
- Volume atlases: voxel under the point through the NIfTI affine; outside the volume is `outside`.
- An unlabeled vertex or voxel, or one beyond `--max-distance` (default 3 mm), gives status
  `nearest`: the closest labeled vertex or voxel and its distance, not a label.

Exit codes: 0 a label (or ambiguous midline result) found, 1 no match, 2 error (bad input, missing
or inconsistent data), 3 out of brain (no atlas has a label or surface within range).

Tests build their own synthetic data folders; no atlas files are committed.
