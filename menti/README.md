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
  Near the midline (L and R vertices within `--midline-margin`, default 1 mm, an exact tie, or the
  point on the other side of the midplane from the nearest vertex) the status is `ambiguous` and
  both hemispheres are listed; no single label.
- Volume atlases: voxel under the point through the NIfTI affine. A point outside the grid is
  `outside_volume`. A point exactly on a voxel boundary (within 1e-6 voxel) is `ambiguous` with
  every neighboring voxel listed, unless they all carry the same label.
- An unlabeled vertex or voxel, or one beyond `--max-distance` (default 3 mm), gives status
  `nearest` with a `reason`. `nearest` holds the closest labeled vertex or voxel within
  `--max-distance` and its distance, or null when there is none. It is never a label.
- `--max-distance` and `--midline-margin` must be finite and at least 0.
- A `--space` that matches no atlas (exact, case-sensitive match) is an error listing the
  available spaces. Atlases in other spaces are `skipped` when at least one atlas matches.
- An atlas whose files are broken is reported with status `error` and a `reason`; the other
  atlases are still answered, and the exit code is 2.

`menti` refuses a data folder whose `build-manifest.json` is missing, has no `complete` field
or says `complete: false` (an unfinished build).

## Exit codes and errors

| code | meaning |
| --- | --- |
| 0 | `resolve`: at least one candidate. `at`: a label, or an ambiguous midline or voxel-boundary result |
| 1 | no match: `resolve` found nothing, or `at` found no label (for example only an unlabeled vertex) |
| 2 | error: bad input, unknown atlas or space, missing, malformed or unfinished data, a broken atlas, any unexpected failure |
| 3 | `at` only: no queried atlas has a label, surface vertex or voxel within `--max-distance` of the point |

Code 3 does not say the point is outside the brain; the tool does not know the brain's extent.

Where output goes:

- Success, JSON mode (default): the result document on stdout. `resolve` warnings are in its `warnings` field.
- Success, `--text`: the text on stdout; `resolve` warnings go to stderr as `warning: ...` lines.
- Error, JSON mode: `{"error": "..."}` on stdout and `menti: error: ...` on stderr.
- Error, `--text`: `menti: error: ...` on stderr only.
- `at` with a broken atlas: the full document on stdout (that atlas has `status: "error"`, and the
  top-level `errors` lists it) and exit code 2.
- Command-line usage errors (missing argument, a bad `--max-distance`): argparse prints usage and
  the message to stderr as plain text, exit code 2, nothing on stdout.

Tests build their own synthetic data folders; no atlas files are committed.

Debugging: set `MENTI_DEBUG` to `1`, `true` or `yes` (any case; other values are off) to re-raise an unexpected (non-data) exception with its traceback
instead of the `unexpected ...` error and exit code 2.
